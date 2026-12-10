"""Overall project grade across the role periods (REQ-8.2, REQ-8.3, REQ-8.6 to REQ-8.9).

Each period is graded on its own, with its own dates and role column: a quantitative
grade as in REQ-3, a qualitative grade from the card items (REQ-8.3) and, for roles with
team metrics, an outcome grade (REQ-8.13). The policy weighs them into a period grade
and combines the period grades into the project grade. Adjustments apply to the project
grade only.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field

from contribution_tool.adjustments import Adjustment
from contribution_tool.matching import normalize_name
from contribution_tool.outcome import PeriodOutcome
from contribution_tool.periods import RolePeriod
from contribution_tool.policy import DEFAULT_POLICY, POLICIES, Policy
from contribution_tool.report import Report, StudentResult, collect_adjustments
from contribution_tool.review.quality import QualityResult


@dataclass(frozen=True)
class PeriodResult:
    period: RolePeriod
    report: Report  # quantitative
    quality: Mapping[str, QualityResult]  # student name -> qualitative
    outcome: PeriodOutcome = field(default_factory=PeriodOutcome)  # REQ-8.13
    signals: Mapping[str, tuple[str, ...]] = field(default_factory=dict)  # REQ-8.5


@dataclass(frozen=True)
class OverallRow:
    name: str
    roles: tuple[str, ...]  # one per period, in period order
    grades: tuple[int | None, ...]  # period grades; None: not matched to any account
    calculated: int | None  # the period grades combined, before the adjustment
    adjustment: int = 0
    reasons: tuple[str, ...] = ()
    warned: bool = False  # the student has a warning in at least one period

    @property
    def unmatched(self) -> bool:
        return self.calculated is None

    @property
    def final(self) -> int | None:
        """Project grade after the adjustment, kept between 0 and 100 (REQ-8.7)."""
        if self.calculated is None:
            return None
        return max(0, min(100, self.calculated + self.adjustment))


@dataclass(frozen=True)
class Overall:
    periods: list[PeriodResult]
    rows: list[OverallRow]
    policy: Policy
    method: str  # which model(s) gave the qualitative answers (REQ-8.8)
    data: list[tuple[str, str]] = field(default_factory=list)  # team data notes (REQ-8.16)


def period_grade(
    result: StudentResult | None,
    quality: QualityResult | None,
    policy: Policy,
    outcome: int | None = None,
) -> int | None:
    """Quantitative, qualitative and outcome grade of one period, weighted by the policy."""
    if result is None or result.grade is None:
        return None
    quality_grade = quality.grade if quality and quality.grade is not None else 0
    return policy.period_grade(result.grade, quality_grade, outcome)


def combine(
    periods: Sequence[PeriodResult],
    adjustments: Iterable[Adjustment] = (),
    policy: Policy = POLICIES[DEFAULT_POLICY],
    method: str = "",
    data: Sequence[tuple[str, str]] = (),
) -> Overall:
    """One row per student, in the order of the student list."""
    if not periods:
        raise ValueError("At least one role period is needed")
    names = [student.name for student in periods[0].report.students]
    by_period = [{normalize_name(s.name): s for s in p.report.students} for p in periods]
    points, reasons = collect_adjustments(adjustments, names)

    rows = []
    for name in names:
        key = normalize_name(name)
        results = [index.get(key) for index in by_period]
        grades = tuple(
            period_grade(result, p.quality.get(name), policy, p.outcome.students.get(name))
            for result, p in zip(results, periods, strict=True)
        )
        calculated = None if any(g is None for g in grades) else policy.project_grade(grades)
        rows.append(
            OverallRow(
                name=name,
                roles=tuple(result.role if result else "" for result in results),
                grades=grades,
                calculated=calculated,
                adjustment=points.get(key, 0),
                reasons=tuple(reasons.get(key, [])),
                warned=any(
                    warning.startswith(f"{name}:") for p in periods for warning in p.report.warnings
                )
                or any(name in p.signals for p in periods),
            )
        )
    return Overall(list(periods), rows, policy, method, list(data))


def format_overall(overall: Overall) -> str:
    """Plain text summary for the terminal."""
    names = [result.period.name for result in overall.periods]
    width = max([len("Student")] + [len(row.name) for row in overall.rows])
    header = f"{'Student':<{width}}" + "".join(f"  {name:>5}" for name in names)
    lines = [header + f"  {'Calc':>5}  {'Adj':>4}  {'Final':>9}"]
    for row in overall.rows:
        grades = "".join(f"  {'-' if g is None else g:>5}" for g in row.grades)
        calculated = "-" if row.calculated is None else row.calculated
        adjustment = f"{row.adjustment:+d}" if row.adjustment else ""
        final = "UNMATCHED" if row.unmatched else row.final
        lines.append(f"{row.name:<{width}}{grades}  {calculated:>5}  {adjustment:>4}  {final:>9}")
    lines += ["", f"Policy: {overall.policy.name}. {overall.policy.describe()}"]
    if overall.method:
        lines.append(f"Qualitative answers: {overall.method}")
    warned = [row.name for row in overall.rows if row.warned]
    if warned:
        lines += ["", f"Students with warnings (see the Excel file): {', '.join(warned)}"]
    return "\n".join(lines)
