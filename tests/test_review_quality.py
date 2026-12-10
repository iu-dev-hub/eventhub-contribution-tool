"""Tests for the qualitative grade of a role period (REQ-8.3).

Made-up students and contributions only.
"""

from datetime import date

from contribution_tool.evidence import Evidence
from contribution_tool.matching import MatchResult
from contribution_tool.policy import POLICIES
from contribution_tool.review.assess import MET, NOT_APPLICABLE, NOT_MET, Assessment, ItemResult
from contribution_tool.review.quality import QualityResult, count_items, quality_grades
from contribution_tool.review.vote import UNCERTAIN
from contribution_tool.students import Student


def assessment(item_id, *answers, kind="pull_request", author="ogrencibir"):
    results = tuple(ItemResult(f"item{i}", answer, "") for i, answer in enumerate(answers))
    return Assessment(item_id, kind, author, results, False, False, "hash", "card", "m")


def evidence(item_id, author, kind="pull_request"):
    return Evidence(kind, author, date(2026, 10, 1), "PR", "metin", "https://example.org", item_id)


def match(name, role="Back", github=(), taiga=()):
    return MatchResult(Student(name, role), frozenset(github), frozenset(taiga), ())


def test_not_applicable_is_left_out_and_uncertain_follows_the_policy():
    found = [assessment("a", MET, NOT_MET, NOT_APPLICABLE, UNCERTAIN)]
    assert count_items(found, uncertain_as_not_met=False) == (1, 2, 1)
    assert count_items(found, uncertain_as_not_met=True) == (1, 3, 1)


def test_rate_is_met_over_answered():
    assert QualityResult(2, 3, 4, 0, 100).rate == 0.75
    assert QualityResult(0, 0, 0, 0, 0).rate is None


STUDENTS = [
    match("Test Öğrenci Bir", github={"ogrencibir"}),
    match("Test Öğrenci İki", github={"ogrenciiki"}),
    match("Test Öğrenci Üç", github={"ogrenciuc"}),  # no contribution in the period
    match("Test Öğrenci Dört"),  # not matched
    match("Test Öğrenci Beş", role="PO", taiga={"ogrencibes"}),
]
EVIDENCE = [
    evidence("pr1", "ogrencibir"),
    evidence("pr2", "ogrenciiki"),
    evidence("pr3", "ogrenciiki"),
    evidence("story1", "ogrencibes", kind="user_story"),
    evidence("pr4", "ogrencibes"),  # a GitHub kind by a Taiga account: not hers
    evidence("pr5", "ogrencibir"),  # not assessed (no model could answer): left out
]
ASSESSMENTS = {
    "pr1": assessment("pr1", MET, MET, MET, NOT_MET),  # 0.75
    "pr2": assessment("pr2", MET, NOT_MET),
    "pr3": assessment("pr3", NOT_MET, NOT_MET, UNCERTAIN),  # İki: 1/4 = 0.25
    "story1": assessment("story1", MET, NOT_APPLICABLE, kind="user_story", author="ogrencibes"),
    "pr4": assessment("pr4", NOT_MET),
}


def test_rate_is_compared_with_the_role_median():
    grades = quality_grades(STUDENTS, EVIDENCE, ASSESSMENTS, POLICIES["fair"])
    # Back median of 0.75 and 0.25 is 0.5: Bir 150% -> 100, İki 50%
    assert grades["Test Öğrenci Bir"] == QualityResult(1, 3, 4, 0, 100)
    assert grades["Test Öğrenci İki"] == QualityResult(2, 1, 4, 1, 50)
    assert grades["Test Öğrenci Beş"] == QualityResult(1, 1, 1, 0, 100)


def test_student_without_assessed_items_gets_0_and_stays_out_of_the_median():
    grades = quality_grades(STUDENTS, EVIDENCE, ASSESSMENTS, POLICIES["fair"])
    assert grades["Test Öğrenci Üç"].grade == 0
    assert grades["Test Öğrenci İki"].grade == 50  # the median is not pulled down by Üç


def test_unmatched_student_has_no_qualitative_grade():
    grades = quality_grades(STUDENTS, EVIDENCE, ASSESSMENTS, POLICIES["fair"])
    assert grades["Test Öğrenci Dört"].grade is None


def test_strict_policy_counts_uncertain_as_not_met_and_raises_the_target():
    grades = quality_grades(STUDENTS, EVIDENCE, ASSESSMENTS, POLICIES["strict"])
    # İki: 1/5 = 0.2; Back median (0.75 + 0.2) / 2 = 0.475, target x 1.2 = 0.57
    assert grades["Test Öğrenci İki"] == QualityResult(2, 1, 5, 1, 35)
    assert grades["Test Öğrenci Bir"].grade == 100
