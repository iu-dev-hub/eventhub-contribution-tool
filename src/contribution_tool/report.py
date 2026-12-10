"""Combining matching, collection and scoring into one report (REQ-2.4, REQ-2.5, REQ-3)."""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from contribution_tool.adjustments import Adjustment
from contribution_tool.github import GitHubData
from contribution_tool.matching import match_students, normalize_name, unlinked_accounts
from contribution_tool.scoring import (
    DEFAULT_TARGET_FACTOR,
    canonical_role,
    grade,
    role_target,
    score,
    scoring_warnings,
)
from contribution_tool.students import Student
from contribution_tool.taiga import TaigaData


@dataclass(frozen=True)
class StudentResult:
    name: str
    role: str
    accounts: tuple[str, ...]
    methods: tuple[str, ...]
    counts: dict[str, int]
    score: float
    grade: int | None  # None when the student is not matched to any account (REQ-2.4)
    adjustment: int = 0
    reasons: tuple[str, ...] = ()

    @property
    def unmatched(self) -> bool:
        return self.grade is None

    @property
    def final(self) -> int | None:
        """Grade after the instructor's adjustment, kept between 0 and 100 (REQ-3.11)."""
        if self.grade is None:
            return None
        return max(0, min(100, self.grade + self.adjustment))


@dataclass(frozen=True)
class Report:
    students: list[StudentResult]
    targets: dict[str, float]
    unlinked: list[str]
    warnings: list[str]


def build_report(
    students: Iterable[Student],
    github: GitHubData,
    taiga: TaigaData,
    factor: float = DEFAULT_TARGET_FACTOR,
    adjustments: Iterable[Adjustment] = (),
    match_with: tuple[GitHubData, TaigaData] | None = None,
) -> Report:
    """Match students, add up their counts, and grade them within their role.

    match_with: data used only to link students to accounts, e.g. the whole term, so a
    student without work in one role period gets 0 instead of "not matched" (REQ-8.2).
    """
    link_github, link_taiga = match_with or (github, taiga)
    matches = match_students(students, link_github.users, link_github.emails, link_taiga.users)

    rows = []
    for match in matches:
        counts: Counter = Counter()
        for account in match.github:
            counts.update(github.counts.get(account, {}))
        for account in match.taiga:
            counts.update(taiga.counts.get(account, {}))
        role = canonical_role(match.student.role)
        rows.append((match, role, dict(counts), score(counts, role)))

    # Unmatched students do not take part in the role median (REQ-3.3)
    scores_by_role = defaultdict(list)
    for match, role, _, student_score in rows:
        if not match.unmatched:
            scores_by_role[role].append(student_score)
    targets = {role: role_target(scores, factor) for role, scores in scores_by_role.items()}

    points, reasons = collect_adjustments(adjustments, [m.student.name for m in matches])

    results = [
        StudentResult(
            name=match.student.name,
            role=role,
            accounts=tuple(sorted(match.github | match.taiga)),
            methods=match.methods,
            counts=counts,
            score=student_score,
            grade=None if match.unmatched else grade(student_score, targets[role]),
            adjustment=points.get(normalize_name(match.student.name), 0),
            reasons=tuple(reasons.get(normalize_name(match.student.name), [])),
        )
        for match, role, counts, student_score in rows
    ]

    active_taiga = {user for user, c in taiga.counts.items() if sum(c.values()) > 0}
    warnings = scoring_warnings((r.name, r.role) for r in results if not r.unmatched)
    warnings += [
        f"{r.name}: not matched to any GitHub or Taiga account" for r in results if r.unmatched
    ]
    # A student linked to only one source gets an incomplete score (REQ-2.4).
    # Taiga is only checked when Taiga data was given.
    checked = {"GitHub"} | ({"Taiga"} if link_taiga.users else set())
    for match in matches:
        missing = [source for source in match.missing if source in checked]
        if not match.unmatched and missing:
            warnings.append(
                f"{match.student.name}: no {' or '.join(missing)} account found, "
                "the grade may be incomplete"
            )
    # Unused values are only reported for partially matched students, where they may
    # explain the missing source; for fully matched students they change nothing
    warnings += [
        f"{match.student.name}: '{value}' in the student list matched no account"
        for match in matches
        if not match.unmatched and any(source in checked for source in match.missing)
        for value in match.unused
    ]
    warnings += [
        f"{r.name}: adjustment not applied because the student is not matched"
        for r in results
        if r.unmatched and r.reasons
    ]

    return Report(
        students=results,
        targets=targets,
        unlinked=unlinked_accounts(matches, github.users | active_taiga),
        warnings=warnings,
    )


def collect_adjustments(
    adjustments: Iterable[Adjustment], names: list[str]
) -> tuple[dict[str, int], dict[str, list[str]]]:
    """Add up adjustments per student; an unknown name stops the tool (REQ-3.11)."""
    known = {normalize_name(name) for name in names}
    points: dict[str, int] = defaultdict(int)
    reasons: dict[str, list[str]] = defaultdict(list)
    for adjustment in adjustments:
        key = normalize_name(adjustment.name)
        if key not in known:
            raise ValueError(f"Adjustment for a student not in the list: {adjustment.name}")
        points[key] += adjustment.points
        reasons[key].append(f"{adjustment.points:+d}: {adjustment.reason}")
    return points, reasons
