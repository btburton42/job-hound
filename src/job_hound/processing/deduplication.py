"""Deduplication engine for job leads."""

import structlog
import xxhash

from job_hound.core.models import JobLead
from job_hound.config.settings import Settings, get_settings

logger = structlog.get_logger()


class DeduplicationEngine:
    """Engine for detecting and removing duplicate job leads."""

    def __init__(self, settings: Settings | None = None):
        self.settings = settings or get_settings()
        self.logger = structlog.get_logger()
        self._seen_hashes: set[str] = set()

    def compute_hash(self, lead: JobLead) -> str:
        """Compute a normalized hash for a job lead.

        Uses company name, normalized title, and key description words.
        """
        # Normalize fields
        company = lead.company.lower().strip()
        title = lead.title.lower().strip()

        # Remove common fluff words from title
        fluff_words = {"senior", "junior", "lead", "principal", "staff", "remote"}
        title_words = [w for w in title.split() if w not in fluff_words]
        normalized_title = " ".join(title_words[:3])  # First 3 significant words

        # Use key description words (first 50 chars normalized)
        desc_words = lead.description.lower()[:100].split()
        key_desc = " ".join(sorted(set(desc_words))[:10])

        content = f"{company}|{normalized_title}|{key_desc}"
        return xxhash.xxh64(content.encode()).hexdigest()

    def is_duplicate(self, lead: JobLead) -> bool:
        """Check if a lead is a duplicate of one already seen."""
        lead_hash = self.compute_hash(lead)

        if lead_hash in self._seen_hashes:
            return True

        # Also check by URL if available
        if lead.source_url:
            url_hash = xxhash.xxh64(lead.source_url.encode()).hexdigest()
            if url_hash in self._seen_hashes:
                return True
            self._seen_hashes.add(url_hash)

        self._seen_hashes.add(lead_hash)
        return False

    def deduplicate(self, leads: list[JobLead]) -> tuple[list[JobLead], int]:
        """Remove duplicates from a list of leads.

        Returns:
            Tuple of (unique_leads, duplicate_count)
        """
        unique: list[JobLead] = []
        duplicates = 0

        for lead in leads:
            if self.is_duplicate(lead):
                duplicates += 1
                self.logger.debug(
                    "duplicate_found",
                    title=lead.title,
                    company=lead.company,
                    source=lead.source.value,
                )
            else:
                # Store hash on lead for reference
                lead.hash_id = self.compute_hash(lead)
                unique.append(lead)

        self.logger.info(
            "deduplication_complete",
            total=len(leads),
            unique=len(unique),
            duplicates=duplicates,
        )

        return unique, duplicates

    def find_similar(
        self, lead: JobLead, candidates: list[JobLead], threshold: float = 0.85
    ) -> list[JobLead]:
        """Find similar leads using fuzzy matching.

        This is useful for finding near-duplicates across different sources.
        """
        similar: list[JobLead] = []
        lead_hash = self.compute_hash(lead)

        for candidate in candidates:
            if candidate.id == lead.id:
                continue

            candidate_hash = self.compute_hash(candidate)

            # Simple similarity based on hash comparison
            # For more sophisticated matching, consider using fuzzywuzzy or rapidfuzz
            similarity = self._hash_similarity(lead_hash, candidate_hash)

            if similarity >= threshold:
                similar.append(candidate)

        return similar

    def _hash_similarity(self, hash1: str, hash2: str) -> float:
        """Compute similarity between two hashes."""
        if hash1 == hash2:
            return 1.0

        # Simple character-level similarity
        matches = sum(c1 == c2 for c1, c2 in zip(hash1, hash2))
        return matches / max(len(hash1), len(hash2))


class CrossSourceDeduplicator:
    """Deduplicate leads across multiple sources."""

    def __init__(self):
        self.engine = DeduplicationEngine()
        self.logger = structlog.get_logger()

    def process(self, leads_by_source: dict[str, list[JobLead]]) -> list[JobLead]:
        """Deduplicate leads from multiple sources, preserving best version."""
        all_leads: list[JobLead] = []

        # Collect all leads
        for source, leads in leads_by_source.items():
            all_leads.extend(leads)

        # Sort by quality (more info = better)
        def quality_score(lead: JobLead) -> int:
            score = 0
            if lead.salary_min or lead.salary_max:
                score += 10
            if lead.description and len(lead.description) > 500:
                score += 5
            if lead.technologies:
                score += len(lead.technologies)
            if lead.application_url:
                score += 3
            return score

        all_leads.sort(key=quality_score, reverse=True)

        # Deduplicate keeping highest quality
        unique: list[JobLead] = []
        seen_hashes: set[str] = set()

        for lead in all_leads:
            lead_hash = self.engine.compute_hash(lead)

            if lead_hash not in seen_hashes:
                lead.hash_id = lead_hash
                unique.append(lead)
                seen_hashes.add(lead_hash)

                # Also add URL hash
                if lead.source_url:
                    seen_hashes.add(xxhash.xxh64(lead.source_url.encode()).hexdigest())

        self.logger.info(
            "cross_source_dedup_complete",
            total=len(all_leads),
            unique=len(unique),
            sources=list(leads_by_source.keys()),
        )

        return unique
