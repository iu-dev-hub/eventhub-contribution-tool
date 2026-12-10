"""Tests for the grading policies (REQ-8.6, REQ-8.7)."""

from decimal import Decimal

import pytest

from contribution_tool.policy import DEFAULT_POLICY, POLICIES


def test_three_policies_and_fair_is_the_default():
    assert sorted(POLICIES) == ["fair", "lenient", "strict"]
    assert DEFAULT_POLICY == "fair"


@pytest.mark.parametrize(
    ("name", "factor", "quantity", "uncertain", "best"),
    [
        ("strict", 1.2, "0.5", True, None),
        ("fair", 1.0, "0.6", False, None),
        ("lenient", 0.8, "0.7", False, "0.6"),
    ],
)
def test_policy_table(name, factor, quantity, uncertain, best):
    policy = POLICIES[name]
    assert policy.factor == factor
    assert policy.quantity_weight == Decimal(quantity)
    assert policy.quality_weight == 1 - Decimal(quantity)
    assert policy.uncertain_as_not_met is uncertain
    assert policy.best_period_weight == (Decimal(best) if best else None)


@pytest.mark.parametrize(
    ("quantity", "quality", "expected"),
    [(100, 100, 100), (0, 0, 0), (50, 75, 60), (1, 2, 1), (3, 2, 3)],  # 1.4 -> 1, 2.6 -> 3
)
def test_period_grade_is_rounded_half_up(quantity, quality, expected):
    assert POLICIES["fair"].period_grade(quantity, quality) == expected


def test_half_is_rounded_up():
    assert POLICIES["strict"].period_grade(56, 67) == 62  # 61.5


@pytest.mark.parametrize(
    ("name", "grades", "expected"),
    [
        ("fair", (72, 0), 36),
        ("fair", (90, 81), 86),  # 85.5
        ("fair", (70,), 70),
        ("strict", (60, 61, 62), 61),
        ("lenient", (88, 0), 53),  # 52.8
        ("lenient", (40, 100, 70), 82),  # 60 + 0.4 x 55
        ("lenient", (80, 80), 80),  # two best periods: one is the best, the other the rest
        ("lenient", (45,), 45),
    ],
)
def test_project_grade_combines_the_periods(name, grades, expected):
    assert POLICIES[name].project_grade(grades) == expected


@pytest.mark.parametrize(
    ("name", "weights"),
    [
        ("strict", ("0.35", "0.35", "0.30")),
        ("fair", ("0.45", "0.30", "0.25")),
        ("lenient", ("0.56", "0.24", "0.20")),
    ],
)
def test_outcome_weights_add_up_to_one(name, weights):
    assert POLICIES[name].outcome_weights == tuple(Decimal(w) for w in weights)
    assert sum(POLICIES[name].outcome_weights) == 1


@pytest.mark.parametrize(
    ("name", "expected"),
    [("strict", 68), ("fair", 70), ("lenient", 72)],  # 67.5, 69.5 and 71.6
)
def test_period_grade_with_an_outcome_grade(name, expected):
    # 80 quantitative, 70 qualitative, 50 outcome
    assert POLICIES[name].period_grade(80, 70, 50) == expected


def test_project_grade_needs_a_period():
    with pytest.raises(ValueError, match="At least one"):
        POLICIES["fair"].project_grade([])


def test_formula_is_written_in_words():
    assert POLICIES["fair"].describe() == (
        "Dönem notu = nicel %60 + nitel %40; rol sonuç notu olanlarda nicel %45 + nitel %30 "
        "+ sonuç %25. Proje notu = dönem notlarının ortalaması."
    )
    assert (
        POLICIES["lenient"]
        .describe()
        .endswith("en yüksek dönem notu %60, diğer dönemlerin ortalaması %40.")
    )
