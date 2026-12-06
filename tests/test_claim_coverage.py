from scripts.claim_coverage import audit_claim_coverage

CLAIM = "Always stretch your body after waking up to boost circulation."


def test_complete_claim_coverage():
    criteria = [
        "Stretching improves circulation",
        "Stretching after waking up improves circulation",
        "Stretching should always be recommended",
    ]
    result = audit_claim_coverage(CLAIM, criteria)
    assert result["missing"] == []


def test_missing_timing():
    criteria = [
        "Stretching improves circulation",
        "Stretching should always be recommended",
    ]
    result = audit_claim_coverage(CLAIM, criteria)
    assert "timing" in result["missing"]


def test_missing_absolute_qualifier():
    criteria = [
        "Stretching improves circulation",
        "Stretching after waking up improves circulation",
    ]
    result = audit_claim_coverage(CLAIM, criteria)
    assert "recommendation_strength" in result["missing"]


def test_opposite_absolute_qualifier():
    result = audit_claim_coverage(
        "Always stretch to improve circulation.",
        ["Never stretch to improve circulation."],
    )
    assert "recommendation_strength" in result["missing"]


def test_opposite_timing():
    result = audit_claim_coverage(
        "Stretch after waking up to improve circulation.",
        ["Stretch before sleeping to improve circulation."],
    )
    assert "timing" in result["missing"]


def test_never_not_covered_by_always():
    result = audit_claim_coverage(
        "Never stretch after exercise.",
        ["Always stretch after exercise."],
    )
    assert "recommendation_strength" in result["missing"]


def test_qualifiers_must_apply_to_claim_intervention():
    result = audit_claim_coverage(
        "Always stretch after waking up to improve circulation.",
        [
            "Stretching improves circulation.",
            "Always drink water.",
            "Exercise after waking up improves sleep.",
        ],
    )
    assert "timing" in result["missing"]
    assert "recommendation_strength" in result["missing"]


def test_unsupported_intervention_requires_manual_review():
    result = audit_claim_coverage(
        "Drinking coffee before breakfast prevents acidity.",
        ["Drinking coffee prevents acidity."],
    )
    assert "manual_coverage_review" in result["missing"]
