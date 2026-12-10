"""Tests for the project grade section of a student's report (REQ-8.10).

Made-up students only. The section must hold the student's own values and nothing about
any other student.
"""

from datetime import date

import pytest

from contribution_tool.adjustments import Adjustment
from contribution_tool.outcome import PeriodOutcome
from contribution_tool.overall import PeriodResult, combine
from contribution_tool.periods import RolePeriod
from contribution_tool.policy import POLICIES
from contribution_tool.report import Report, StudentResult
from contribution_tool.review.grade_section import grade_section, turkish_date
from contribution_tool.review.quality import QualityResult
from contribution_tool.review.report import student_report
from contribution_tool.review.signals import LATE

D1 = RolePeriod("D1", date(2026, 9, 29), date(2026, 11, 2), "rol_d1")
D2 = RolePeriod("D2", date(2026, 11, 3), date(2026, 11, 30), "rol_d2")
NAMES = ["Test Öğrenci Bir", "Test Öğrenci İki", "Test Öğrenci Üç", "Test Öğrenci Dört"]


def period(role_period, roles, grades, qualities, outcomes=None, signals=None):
    students = [
        StudentResult(name, role, () if grade is None else ("x",), (), {}, 1.0, grade)
        for name, role, grade in zip(NAMES, roles, grades, strict=True)
    ]
    quality = {
        name: QualityResult(1, 1, 2, 0, grade) for name, grade in zip(NAMES, qualities, strict=True)
    }
    outcome = PeriodOutcome(students=dict(outcomes or {}))
    return PeriodResult(role_period, Report(students, {}, [], []), quality, outcome, signals or {})


PERIODS = [
    period(
        D1,
        ["Product Owner", "Back", "Back", "Back"],
        [80, 90, 70, None],
        [70, 60, 50, None],
        outcomes={"Test Öğrenci Bir": 60},
        signals={"Test Öğrenci Bir": (LATE,)},
    ),
    period(D2, ["Back", "Back", "Back", "Back"], [100, 40, 60, None], [80, 90, 70, None]),
]


@pytest.fixture
def overall():
    return combine(PERIODS, [Adjustment("Test Öğrenci Bir", 3, "Sunumu yönetti")], POLICIES["fair"])


def section(overall, name, appeal=date(2026, 12, 17)):
    row = next(r for r in overall.rows if r.name == name)
    return grade_section(row, overall, appeal)


def test_turkish_date():
    assert turkish_date(date(2026, 12, 17)) == "17 Aralık 2026"
    assert turkish_date(date(2027, 1, 5)) == "5 Ocak 2027"


def test_section_shows_the_students_own_grades_per_period(overall):
    text = section(overall, "Test Öğrenci Bir")
    # D1: 0.45 x 80 + 0.30 x 70 + 0.25 x 60 = 72; D2: 0.6 x 100 + 0.4 x 80 = 92; mean 82; +3
    assert text.startswith("## Proje notu: 85 (ön değerlendirme)")
    assert "| D1 | Product Owner | 80 | 70 | 60 | 72 |" in text
    assert "| D2 | Back | 100 | 80 | - | 92 |" in text
    assert "nicel %60 + nitel %40" in text
    assert "Hesaplanan not 82; öğretim üyesi düzeltmesi +3; proje notu 85." in text
    assert "17 Aralık 2026" in text


def test_section_holds_no_other_student_and_no_reason_or_policy_name(overall):
    text = section(overall, "Test Öğrenci Bir")
    for other in NAMES[1:]:
        assert other not in text
    assert "Sunumu yönetti" not in text  # the adjustment's reason stays with the instructor
    assert "fair" not in text


def test_warnings_become_tips(overall):
    text = section(overall, "Test Öğrenci Bir")
    assert "**Gelişim önerileri:**" in text
    assert "- **D1:** Bu dönemdeki katkılarının çoğu dönemin son günlerinde." in text
    assert "yarısından fazlası" not in text  # the instructor's wording is not used
    assert "Gelişim önerileri" not in section(overall, "Test Öğrenci İki")


def test_median_sentence_is_left_out_when_a_role_has_fewer_than_three(overall):
    # D1: one Product Owner and two Back students
    assert "karşılaştırma ayrıntısı yazılmamıştır" in section(overall, "Test Öğrenci İki")
    only_d2 = combine([PERIODS[1]])  # three Back students
    text = section(only_d2, "Test Öğrenci İki")
    assert "ortadaki değer 100 sayılır" in text
    assert "karşılaştırma ayrıntısı" not in text
    assert "Hesaplanan not" not in text  # no adjustment


def test_unmatched_student_gets_no_section(overall):
    assert section(overall, "Test Öğrenci Dört") == ""


def test_appeal_without_a_date(overall):
    text = section(overall, "Test Öğrenci İki", appeal=None)
    assert "Bu not bir ön değerlendirmedir. Hatalı bulduğun bir değer varsa bağlantısıyla" in text


def test_report_with_a_grade_puts_it_before_the_feedback(overall):
    grade = section(overall, "Test Öğrenci Bir")
    text = student_report("Test Öğrenci Bir", [], {}, [], "m", 0.85, date(2026, 12, 11), grade)
    assert "Bu bir not değil" not in text
    assert text.index("## Proje notu") < text.index("# Katkılarına dair geri bildirim")
    plain = student_report("Test Öğrenci Bir", [], {}, [], "m", 0.85, date(2026, 12, 11))
    assert "Bu bir not değil" in plain
    assert "Proje notu" not in plain
