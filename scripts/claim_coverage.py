"""Conservative audit for explicit claim qualifiers."""
import re


def normalize(text):
    return re.sub(r"\s+", " ", text.lower()).strip()


def audit_claim_coverage(claim_text, criteria):
    claim = normalize(claim_text)
    items = [normalize(item) for item in criteria]
    missing = []

    # Narrow intervention recognition for the initial stretching tests.
    # Other interventions are not yet supported.
    if re.search(r"\bstretch(?:ing|es)?\b", claim):
        related = [
            item for item in items
            if re.search(r"\bstretch(?:ing|es)?\b", item)
        ]
    else:
        return {
            "missing": ["manual_coverage_review"],
        }

    if not related:
        return {
            "missing": ["intervention", "manual_coverage_review"],
        }

    if "after waking up" in claim:
        timing_phrases = (
            "after waking up",
            "upon waking",
            "on waking",
            "after awakening",
        )
        if not any(
            phrase in item
            for item in related
            for phrase in timing_phrases
        ):
            missing.append("timing")

    if re.search(r"\balways\b", claim):
        if not any(
            re.search(
                r"\b(always|universally|without exception)\b",
                item,
            )
            for item in related
        ):
            missing.append("recommendation_strength")

    if re.search(r"\bnever\b", claim):
        if not any(
            re.search(
                r"\bnever\b|under no circumstances",
                item,
            )
            for item in related
        ):
            missing.append("recommendation_strength")

    return {"missing": missing}
