"""Warnings for the instructor that do not change the grade (REQ-8.5).

Two patterns are looked for in each period: most contributions made in the last two days
of the period, and many contributions but a qualitative rate below the role median. The
instructor sees them as warnings; the student sees them as tips for the next period,
never as an accusation (REQ-8.10).
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from datetime import date, timedelta
from statistics import median

from contribution_tool.evidence import Evidence
from contribution_tool.matching import MatchResult
from contribution_tool.periods import RolePeriod
from contribution_tool.report import Report
from contribution_tool.review.quality import QualityResult
from contribution_tool.review.report import contributions_of

LAST_DAYS = 2
LATE = "late"
CARELESS = "careless"

WARNINGS = {
    LATE: "katkıların yarısından fazlası dönemin son iki gününde",
    CARELESS: "nicel puanı rol medyanının üstünde, nitel oranı rol medyanının altında",
}
TIPS = {
    LATE: (
        "Bu dönemdeki katkılarının çoğu dönemin son günlerinde. Dönem boyunca düzenli "
        "katkı, ekibinin işini planlamasını ve incelemeleri zamanında yapmasını kolaylaştırır."
    ),
    CARELESS: (
        "Bu dönemde katkı sayın yüksek, ama beklenti kartlarındaki maddeler daha az "
        "karşılanmış. Daha az ama daha özenli katkı (gerekçe, test, kabul kriteri) "
        "hem ekibine hem notuna daha çok katar."
    ),
}


def late_share(days: Iterable[date | None], period: RolePeriod) -> float | None:
    """Share of the contributions of the period made in its last two days."""
    inside = [d for d in days if d is not None and period.start <= d <= period.end]
    if not inside:
        return None
    first_late_day = period.end - timedelta(days=LAST_DAYS - 1)
    return sum(1 for d in inside if d >= first_late_day) / len(inside)


def period_signals(
    period: RolePeriod,
    report: Report,
    quality: Mapping[str, QualityResult],
    matches: Sequence[MatchResult],
    evidence: Sequence[Evidence],
) -> dict[str, tuple[str, ...]]:
    """Signal codes per student name for one period."""
    results = {r.name: r for r in report.students if not r.unmatched}
    scores = defaultdict(list)
    rates = defaultdict(list)
    for result in results.values():
        scores[result.role].append(result.score)
        rate = quality.get(result.name).rate if quality.get(result.name) else None
        if rate is not None:
            rates[result.role].append(rate)

    found: dict[str, tuple[str, ...]] = {}
    for match in matches:
        result = results.get(match.student.name)
        if result is None:
            continue
        codes = []
        days = [e.created for e in contributions_of(match, evidence)]
        share = late_share(days, period)
        if share is not None and share > 0.5:
            codes.append(LATE)
        own = quality.get(result.name)
        rate = own.rate if own else None
        if (
            rate is not None
            and len(scores[result.role]) > 1
            and rates[result.role]
            and result.score > median(scores[result.role])
            and rate < median(rates[result.role])
        ):
            codes.append(CARELESS)
        if codes:
            found[result.name] = tuple(codes)
    return found


def warning_lines(period_name: str, signals: Mapping[str, Sequence[str]]) -> list[str]:
    """Lines for the instructor's warning sheet."""
    return [
        f"{name}: {period_name}: {WARNINGS[code]}"
        for name, codes in signals.items()
        for code in codes
    ]
