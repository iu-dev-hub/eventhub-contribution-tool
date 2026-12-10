"""Tests for the instructor warnings that do not change the grade (REQ-8.5)."""

from datetime import date

import pytest

from contribution_tool.evidence import Evidence
from contribution_tool.matching import MatchResult
from contribution_tool.periods import RolePeriod
from contribution_tool.report import Report, StudentResult
from contribution_tool.review.quality import QualityResult
from contribution_tool.review.signals import (
    CARELESS,
    LATE,
    late_share,
    period_signals,
    warning_lines,
)
from contribution_tool.students import Student

D1 = RolePeriod("D1", date(2026, 10, 1), date(2026, 10, 31), "rol_d1")


@pytest.mark.parametrize(
    ("days", "share"),
    [
        ([date(2026, 10, 30), date(2026, 10, 31)], 1.0),  # the last two days
        ([date(2026, 10, 29), date(2026, 10, 31)], 0.5),
        ([date(2026, 9, 30), date(2026, 11, 1), date(2026, 10, 31)], 1.0),  # outside: left out
        ([None], None),
        ([], None),
    ],
)
def test_share_of_the_last_two_days(days, share):
    assert late_share(days, D1) == share


def result(name, score, role="Back", grade=50):
    return StudentResult(name, role, ("x",), (), {}, score, grade)


def match(name, account, role="Back"):
    return MatchResult(Student(name, role), frozenset({account}), frozenset(), ())


def evidence(author, day):
    return Evidence(
        "pull_request", author, day, "PR", "metin", "https://example.org", f"{author}{day}"
    )


def quality(rate_met, answered=10):
    return QualityResult(1, rate_met, answered, 0, 50)


STUDENTS = ["Test Öğrenci Bir", "Test Öğrenci İki", "Test Öğrenci Üç"]
REPORT = Report(
    students=[
        result("Test Öğrenci Bir", 20.0),  # many contributions
        result("Test Öğrenci İki", 10.0),
        result("Test Öğrenci Üç", 5.0),
        StudentResult("Test Öğrenci Dört", "Back", (), (), {}, 0.0, None),  # not matched
    ],
    targets={},
    unlinked=[],
    warnings=[],
)
MATCHES = [
    match("Test Öğrenci Bir", "bir"),
    match("Test Öğrenci İki", "iki"),
    match("Test Öğrenci Üç", "uc"),
    MatchResult(Student("Test Öğrenci Dört", "Back"), frozenset(), frozenset(), ()),
]
QUALITY = {
    "Test Öğrenci Bir": quality(3),  # 0.3: below the median 0.6
    "Test Öğrenci İki": quality(6),
    "Test Öğrenci Üç": quality(9),
}
EVIDENCE = [
    evidence("bir", date(2026, 10, 5)),
    evidence("bir", date(2026, 10, 20)),
    evidence("iki", date(2026, 10, 30)),
    evidence("iki", date(2026, 10, 31)),
    evidence("iki", date(2026, 10, 2)),
    evidence("uc", date(2026, 10, 31)),
    evidence("uc", date(2026, 10, 1)),  # half: not more than half
]


def test_late_and_careless_students_are_found():
    found = period_signals(D1, REPORT, QUALITY, MATCHES, EVIDENCE)
    assert found == {"Test Öğrenci Bir": (CARELESS,), "Test Öğrenci İki": (LATE,)}


def test_careless_needs_someone_to_compare_with():
    alone = Report([result("Test Öğrenci Bir", 20.0)], {}, [], [])
    assert period_signals(D1, alone, QUALITY, MATCHES[:1], EVIDENCE[:2]) == {}


def test_student_without_a_rate_is_not_careless():
    found = period_signals(D1, REPORT, {**QUALITY, "Test Öğrenci Bir": quality(0, 0)}, MATCHES, [])
    assert found == {}


def test_warning_lines_name_the_student_and_the_period():
    lines = warning_lines("D1", {"Test Öğrenci Bir": (LATE, CARELESS)})
    assert lines == [
        "Test Öğrenci Bir: D1: katkıların yarısından fazlası dönemin son iki gününde",
        "Test Öğrenci Bir: D1: nicel puanı rol medyanının üstünde, "
        "nitel oranı rol medyanının altında",
    ]
