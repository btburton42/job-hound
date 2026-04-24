"""Learning engine that extracts patterns from user reviews."""

import re
import structlog
from collections import Counter, defaultdict
from typing import Any

from job_hound.core.models import JobLead
from job_hound.feedback.models import (
    JobReview,
    LearnedPattern,
    ReviewCriteria,
    ReviewVerdict,
    UserPreferences,
)

logger = structlog.get_logger()


class FeatureExtractor:
    """Extract features from job leads for pattern learning."""

    def __init__(self):
        self.logger = structlog.get_logger()

    def extract_all_features(self, lead: JobLead) -> dict[str, Any]:
        """Extract all relevant features from a job lead."""
        features = {
            "technologies": [t.lower() for t in lead.technologies],
            "company": lead.company.lower(),
            "title_keywords": self._extract_title_keywords(lead.title),
            "salary_bucket": self._bucket_salary(lead.salary_min, lead.salary_max),
            "experience_level": lead.experience_level.value if lead.experience_level else None,
            "description_keywords": self._extract_keywords(lead.description),
            "has_clearance": lead.security_clearance_required,
            "is_remote": lead.work_location.value == "remote",
            "job_type": lead.job_type.value,
        }
        return features

    def _extract_title_keywords(self, title: str) -> list[str]:
        """Extract significant words from job title."""
        # Remove common fluff words
        fluff = {
            "senior",
            "junior",
            "lead",
            "principal",
            "staff",
            "remote",
            "hybrid",
            "onsite",
            "full-time",
            "part-time",
            "contract",
            "freelance",
            "intern",
            "entry",
            "level",
        }
        words = re.findall(r"\b\w+\b", title.lower())
        return [w for w in words if w not in fluff and len(w) > 2]

    def _bucket_salary(self, min_sal: int | None, max_sal: int | None) -> str | None:
        """Bucket salary into ranges."""
        salary = max_sal or min_sal
        if not salary:
            return None

        if salary >= 200000:
            return "200k+"
        elif salary >= 150000:
            return "150k-200k"
        elif salary >= 120000:
            return "120k-150k"
        elif salary >= 100000:
            return "100k-120k"
        elif salary >= 80000:
            return "80k-100k"
        else:
            return "<80k"

    def _extract_keywords(self, text: str) -> list[str]:
        """Extract domain keywords from text."""
        # Important domain keywords
        important = {
            # Government/defense
            "clearance",
            "federal",
            "government",
            "defense",
            "intelligence",
            "contractor",
            "dod",
            "agency",
            "public sector",
            "ts/sci",
            # Work culture
            "flexible",
            "work-life",
            "balance",
            "fast-paced",
            "startup",
            "enterprise",
            "scale",
            "agile",
            "remote-first",
            # Benefits
            "401k",
            "health",
            "dental",
            "vision",
            "pto",
            "unlimited",
            "equity",
            "rsu",
            "bonus",
            # Domain
            "fintech",
            "healthcare",
            "e-commerce",
            "saas",
            "b2b",
            "b2c",
            "ai",
            "ml",
            "data",
            "security",
            "infrastructure",
            "cloud",
        }

        text_lower = text.lower()
        found = []
        for keyword in important:
            if keyword in text_lower:
                found.append(keyword)
        return found


class PatternLearner:
    """Learn patterns from user reviews."""

    def __init__(self):
        self.logger = structlog.get_logger()
        self.extractor = FeatureExtractor()

    def learn_from_reviews(self, reviews: list[JobReview]) -> list[LearnedPattern]:
        """Extract patterns from a batch of reviews."""
        patterns: list[LearnedPattern] = []

        # Group reviews by verdict
        passes = [r for r in reviews if r.verdict == ReviewVerdict.PASS]
        fails = [r for r in reviews if r.verdict == ReviewVerdict.FAIL]

        # Learn positive patterns from passes
        positive_patterns = self._extract_patterns(passes, "positive")
        patterns.extend(positive_patterns)

        # Learn negative patterns from fails
        negative_patterns = self._extract_patterns(fails, "negative")
        patterns.extend(negative_patterns)

        self.logger.info(
            "pattern_learning_complete",
            total_reviews=len(reviews),
            positive_patterns=len(positive_patterns),
            negative_patterns=len(negative_patterns),
        )

        return patterns

    def _extract_patterns(
        self, reviews: list[JobReview], pattern_type: str
    ) -> list[LearnedPattern]:
        """Extract patterns from a set of reviews."""
        patterns: list[LearnedPattern] = []

        # Count technology occurrences
        tech_counter: Counter = Counter()
        for review in reviews:
            techs = review.extracted_features.get("technologies", [])
            tech_counter.update(techs)

        # Create patterns for technologies with sufficient support
        for tech, count in tech_counter.most_common(10):
            if count >= 2:  # At least 2 reviews
                confidence = min(count / len(reviews), 1.0) if reviews else 0
                pattern = LearnedPattern(
                    pattern_type=pattern_type,
                    feature_type="technology",
                    feature_value=tech,
                    confidence=round(confidence, 2),
                    support=count,
                    example_review_ids=[
                        r.id
                        for r in reviews
                        if tech in r.extracted_features.get("technologies", [])
                    ],
                )
                patterns.append(pattern)

        # Count company occurrences
        company_counter: Counter = Counter()
        for review in reviews:
            company = review.extracted_features.get("company", "")
            if company:
                company_counter[company] += 1

        for company, count in company_counter.most_common(5):
            if count >= 2:
                confidence = min(count / len(reviews), 1.0) if reviews else 0
                pattern = LearnedPattern(
                    pattern_type=pattern_type,
                    feature_type="company",
                    feature_value=company,
                    confidence=round(confidence, 2),
                    support=count,
                    example_review_ids=[
                        r.id for r in reviews if r.extracted_features.get("company") == company
                    ],
                )
                patterns.append(pattern)

        # Count title keywords
        title_counter: Counter = Counter()
        for review in reviews:
            keywords = review.extracted_features.get("title_keywords", [])
            title_counter.update(keywords)

        for keyword, count in title_counter.most_common(10):
            if count >= 2:
                confidence = min(count / len(reviews), 1.0) if reviews else 0
                pattern = LearnedPattern(
                    pattern_type=pattern_type,
                    feature_type="title_keyword",
                    feature_value=keyword,
                    confidence=round(confidence, 2),
                    support=count,
                    example_review_ids=[
                        r.id
                        for r in reviews
                        if keyword in r.extracted_features.get("title_keywords", [])
                    ],
                )
                patterns.append(pattern)

        # Learn from criteria tags
        criteria_counter: Counter = Counter()
        for review in reviews:
            for criteria in review.criteria:
                criteria_counter[criteria.value] += 1

        for criteria_value, count in criteria_counter.most_common():
            confidence = min(count / len(reviews), 1.0) if reviews else 0
            pattern = LearnedPattern(
                pattern_type=pattern_type,
                feature_type="criteria",
                feature_value=criteria_value,
                confidence=round(confidence, 2),
                support=count,
                example_review_ids=[
                    r.id for r in reviews if criteria_value in [c.value for c in r.criteria]
                ],
            )
            patterns.append(pattern)

        return patterns

    def update_preferences(
        self, preferences: UserPreferences, reviews: list[JobReview]
    ) -> UserPreferences:
        """Update user preferences based on reviews."""
        extractor = FeatureExtractor()

        for review in reviews:
            features = review.extracted_features
            verdict = review.verdict

            # Technologies
            for tech in features.get("technologies", []):
                if verdict == ReviewVerdict.PASS and tech not in preferences.liked_technologies:
                    preferences.liked_technologies.append(tech)
                elif (
                    verdict == ReviewVerdict.FAIL and tech not in preferences.disliked_technologies
                ):
                    preferences.disliked_technologies.append(tech)

            # Companies
            company = features.get("company", "")
            if company:
                if verdict == ReviewVerdict.PASS and company not in preferences.liked_companies:
                    preferences.liked_companies.append(company)
                elif (
                    verdict == ReviewVerdict.FAIL and company not in preferences.disliked_companies
                ):
                    preferences.disliked_companies.append(company)

            # Title keywords
            for keyword in features.get("title_keywords", []):
                if verdict == ReviewVerdict.PASS and keyword not in preferences.liked_titles:
                    preferences.liked_titles.append(keyword)
                elif verdict == ReviewVerdict.FAIL and keyword not in preferences.disliked_titles:
                    preferences.disliked_titles.append(keyword)

            # Description keywords
            for keyword in features.get("description_keywords", []):
                if verdict == ReviewVerdict.PASS and keyword not in preferences.liked_keywords:
                    preferences.liked_keywords.append(keyword)
                elif verdict == ReviewVerdict.FAIL and keyword not in preferences.disliked_keywords:
                    preferences.disliked_keywords.append(keyword)

            # Criteria-based deal breakers
            for criteria in review.criteria:
                if criteria in [
                    ReviewCriteria.LOW_SALARY,
                    ReviewCriteria.BAD_TECH_STACK,
                    ReviewCriteria.NOT_REMOTE,
                    ReviewCriteria.REQUIRE_ON_CALL,
                ]:
                    if criteria.value not in preferences.deal_breakers:
                        preferences.deal_breakers.append(criteria.value)

            # Salary learning
            salary_bucket = features.get("salary_bucket")
            if salary_bucket and verdict == ReviewVerdict.PASS:
                # Extract numeric value from bucket
                if "k" in salary_bucket:
                    min_val = int(salary_bucket.replace("k", "").split("-")[0])
                    if (
                        not preferences.preferred_salary_min
                        or min_val > preferences.preferred_salary_min
                    ):
                        preferences.preferred_salary_min = min_val * 1000

        # Deduplicate
        preferences.liked_technologies = list(set(preferences.liked_technologies))
        preferences.disliked_technologies = list(set(preferences.disliked_technologies))
        preferences.liked_companies = list(set(preferences.liked_companies))
        preferences.disliked_companies = list(set(preferences.disliked_companies))

        return preferences


class PatternMatcher:
    """Match job leads against learned patterns."""

    def __init__(self, patterns: list[LearnedPattern]):
        self.patterns = patterns
        self.logger = structlog.get_logger()
        self.extractor = FeatureExtractor()

    def score_lead(self, lead: JobLead) -> dict[str, Any]:
        """Score a job lead based on learned patterns."""
        features = self.extractor.extract_all_features(lead)

        positive_score = 0.0
        negative_score = 0.0
        matched_patterns: list[dict] = []

        for pattern in self.patterns:
            match = self._match_pattern(pattern, features)
            if match:
                if pattern.pattern_type == "positive":
                    positive_score += pattern.confidence * pattern.support
                else:
                    negative_score += pattern.confidence * pattern.support

                matched_patterns.append(
                    {
                        "type": pattern.pattern_type,
                        "feature": pattern.feature_value,
                        "confidence": pattern.confidence,
                    }
                )

        # Calculate final score (0-100)
        total = positive_score + negative_score
        if total > 0:
            normalized_score = (positive_score / total) * 100
        else:
            normalized_score = 50.0  # Neutral if no patterns match

        return {
            "score": round(normalized_score, 1),
            "positive_score": round(positive_score, 2),
            "negative_score": round(negative_score, 2),
            "matched_patterns": matched_patterns,
            "recommendation": self._get_recommendation(normalized_score),
        }

    def _match_pattern(self, pattern: LearnedPattern, features: dict) -> bool:
        """Check if a pattern matches the features."""
        if pattern.feature_type == "technology":
            return pattern.feature_value in features.get("technologies", [])
        elif pattern.feature_type == "company":
            return pattern.feature_value == features.get("company")
        elif pattern.feature_type == "title_keyword":
            return pattern.feature_value in features.get("title_keywords", [])
        elif pattern.feature_type == "criteria":
            # Criteria patterns are handled differently
            return False
        return False

    def _get_recommendation(self, score: float) -> str:
        """Get a recommendation based on score."""
        if score >= 80:
            return "strong_match"
        elif score >= 60:
            return "good_match"
        elif score >= 40:
            return "neutral"
        elif score >= 20:
            return "poor_match"
        else:
            return "avoid"
