"""Qualitative grade of one role period (REQ-8.3).

The rate is how often the card items were met in a student's contributions of the
period. Like the quantitative score, it is compared with the median of the same role:
the student at the median gets 100. Items marked "not applicable" are left out; items
the models did not agree on are left out or counted as not met, as the policy says.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

from contribution_tool.evidence import Evidence
from contribution_tool.matching import MatchResult
from contribution_tool.policy import Policy
from contribution_tool.review.assess import MET, NOT_MET, Assessment
from contribution_tool.review.report import contributions_of
from contribution_tool.review.vote import UNCERTAIN
from contribution_tool.scoring import canonical_role, grade, role_target


@dataclass(frozen=True)
class QualityResult:
    contributions: int  # assessed contributions of the period
    met: int
    answered: int  # met + not met (+ uncertain when the policy counts them as not met)
    uncertain: int
    grade: int | None  # None when the student is not matched to any account

    @property
    def rate(self) -> float | None:
        return self.met / self.answered if self.answered else None


def count_items(
    assessments: Iterable[Assessment], uncertain_as_not_met: bool
) -> tuple[int, int, int]:
    """(met, answered, uncertain) over every card item of the assessments."""
    met = answered = uncertain = 0
    for assessment in assessments:
        for result in assessment.results:
            if result.answer == MET:
                met += 1
                answered += 1
            elif result.answer == NOT_MET:
                answered += 1
            elif result.answer == UNCERTAIN:
                uncertain += 1
                answered += uncertain_as_not_met
    return met, answered, uncertain


def quality_grades(
    matches: Sequence[MatchResult],
    evidence: Sequence[Evidence],
    assessments: Mapping[str, Assessment],
    policy: Policy,
) -> dict[str, QualityResult]:
    """Qualitative grade of each student for the contributions of one period.

    A student without assessed items gets 0 and does not take part in the role median.
    """
    rows = []
    for match in matches:
        own = [
            assessments[e.item_id]
            for e in contributions_of(match, evidence)
            if e.item_id in assessments
        ]
        met, answered, uncertain = count_items(own, policy.uncertain_as_not_met)
        rows.append((match, canonical_role(match.student.role), len(own), met, answered, uncertain))

    rates = defaultdict(list)
    for match, role, _, met, answered, _ in rows:
        if not match.unmatched and answered:
            rates[role].append(met / answered)
    targets = {role: role_target(values, policy.factor) for role, values in rates.items()}

    results = {}
    for match, role, count, met, answered, uncertain in rows:
        if match.unmatched:
            student_grade = None
        elif answered:
            student_grade = grade(met / answered, targets[role])
        else:
            student_grade = 0
        results[match.student.name] = QualityResult(count, met, answered, uncertain, student_grade)
    return results
