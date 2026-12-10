"""Overall project grade across the role periods (REQ-8.2, REQ-8.7, REQ-8.9).

Each period is graded on its own, with its own dates and role column, as in REQ-3. The
project grade is the mean of the period grades; adjustments apply to the project grade
only. This version uses the quantitative grades; the qualitative grade and the policies
(REQ-8.3 to REQ-8.6) come next.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from contribution_tool.adjustments import Adjustment
from contribution_tool.matching import normalize_name
from contribution_tool.periods import RolePeriod
from contribution_tool.report import Report, collect_adjustments


@dataclass(frozen=True)
class PeriodResult:
    period: RolePeriod
    report: Report


@dataclass(frozen=True)
class OverallRow:
    name: str
    roles: tuple[str, ...]  # one per period, in period order
    grades: tuple[int | None, ...]  # None: not matched to any account
    mean: int | None
    adjustment: int = 0
    reasons: tuple[str, ...] = ()
    warned: bool = False  # the student has a warning in at least one period

    @property
    def unmatched(self) -> bool:
        return self.mean is None

    @property
    def final(self) -> int | None:
        """Project grade after the adjustment, kept between 0 and 100 (REQ-8.7)."""
        if self.mean is None:
            return None
        return max(0, min(100, self.mean + self.adjustment))


@dataclass(frozen=True)
class Overall:
    periods: list[PeriodResult]
    rows: list[OverallRow]
    factor: float


def mean_grade(grades: Sequence[int]) -> int:
    """Mean of the period grades, rounded half up like the grades themselves."""
    total = Decimal(sum(grades)) / Decimal(len(grades))
    return int(total.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def combine(
    periods: Sequence[PeriodResult], adjustments: Iterable[Adjustment] = (), factor: float = 1.0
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
        grades = tuple(result.grade if result else None for result in results)
        mean = None if any(g is None for g in grades) else mean_grade(grades)
        rows.append(
            OverallRow(
                name=name,
                roles=tuple(result.role if result else "" for result in results),
                grades=grades,
                mean=mean,
                adjustment=points.get(key, 0),
                reasons=tuple(reasons.get(key, [])),
                warned=any(
                    warning.startswith(f"{name}:") for p in periods for warning in p.report.warnings
                ),
            )
        )
    return Overall(list(periods), rows, factor)


def format_overall(overall: Overall) -> str:
    """Plain text summary for the terminal."""
    names = [result.period.name for result in overall.periods]
    width = max([len("Student")] + [len(row.name) for row in overall.rows])
    header = f"{'Student':<{width}}" + "".join(f"  {name:>5}" for name in names)
    lines = [header + f"  {'Mean':>5}  {'Adj':>4}  {'Final':>9}"]
    for row in overall.rows:
        grades = "".join(f"  {'-' if g is None else g:>5}" for g in row.grades)
        mean = "-" if row.mean is None else row.mean
        adjustment = f"{row.adjustment:+d}" if row.adjustment else ""
        final = "UNMATCHED" if row.unmatched else row.final
        lines.append(f"{row.name:<{width}}{grades}  {mean:>5}  {adjustment:>4}  {final:>9}")
    warned = [row.name for row in overall.rows if row.warned]
    if warned:
        lines += ["", f"Students with warnings (see the Excel file): {', '.join(warned)}"]
    return "\n".join(lines)
