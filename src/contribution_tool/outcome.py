"""Role outcome grade: what the team achieved in the areas a role is accountable for.

Every record is linked to a team (REQ-8.12), each metric of a role is measured per team
and period, compared with the median of the teams, and the mean of the metrics becomes
the outcome grade of the student in that role and team (REQ-8.13, REQ-8.14). Code
coverage and business rule coverage come from the EventHub repository at the end of
each period (REQ-8.15, snapshot.py).
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from statistics import median
from typing import Any

from contribution_tool.dates import parse_date
from contribution_tool.matching import MatchResult, normalize_name
from contribution_tool.periods import RolePeriod
from contribution_tool.scoring import canonical_role
from contribution_tool.snapshot import Snapshot
from contribution_tool.taiga_history import DONE_STATUSES

Row = Mapping[str, str]
History = list[dict[str, Any]]

TEAM_TAG = "team-"
DAILY_CATEGORY = "günlük"
MAX_SCORE = 1.5  # one metric can count at most 150% (REQ-8.14)
BUG_WAIT_DAYS = 7
POSTS_PER_WEEK = 2  # CONTRIBUTING §8
# Status names as Taiga shows them, after normalize_name; the guide's Turkish names and
# the English names of the project's Taiga template
NEW = frozenset({"yeni", "new"})
READY = frozenset({"hazir", "ready"})
IN_PROGRESS = frozenset({"yapiliyor", "in progress"})
TESTING = frozenset({"testte", "ready for test", "in test", "test"})
DONE = DONE_STATUSES
TG_REF = re.compile(r"\bTG[-_ ]?(\d+)", re.IGNORECASE)
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
TEST_SECTION = re.compile(r"^#+.*(tested|test edildi)", re.IGNORECASE | re.MULTILINE)
MANUAL = re.compile(
    r"manuel|manual|elle|keşif|kesif|exploratory|cihaz|telefon|emülatör|emulator|apk|flet run",
    re.IGNORECASE,
)
RESULT = re.compile(
    r"geçti|gecti|başarılı|basarili|passed|çalıştı|calisti|doğrulandı|dogrulandi|✅|✔",
    re.IGNORECASE,
)
ARCHIVED = frozenset({"archived", "arsiv", "arsivlendi"})  # taken out of scope by the PO


@dataclass(frozen=True)
class Change:
    day: date
    user: str  # lowercased Taiga username, "" when unknown
    old: str  # normalized status names
    new: str


@dataclass(frozen=True)
class Item:
    """A Taiga story or issue with its team and status changes, oldest first."""

    ref: str
    team: str  # "" when no team could be found
    tagged: bool  # the team comes from a team-<name> tag
    row: Row
    changes: tuple[Change, ...]

    @property
    def created(self) -> date | None:
        return parse_date(self.row.get("created_date"))

    def first(self, statuses: frozenset[str], start: date | None = None) -> Change | None:
        """The first change into one of the statuses, on or after start."""
        return next(
            (c for c in self.changes if c.new in statuses and (start is None or c.day >= start)),
            None,
        )


@dataclass(frozen=True)
class Pull:
    """A pull request with the team and stories it belongs to (REQ-8.12)."""

    number: int
    team: str
    refs: tuple[str, ...]  # Taiga refs from TG-<n> in the title or branch
    created: date | None
    merged: date | None
    tests_changed: bool
    manual_test: bool  # "How was it tested?" describes a manual test with its result

    @property
    def tested(self) -> bool:
        return self.tests_changed or self.manual_test


@dataclass(frozen=True)
class Context:
    """Whole-term data the metrics read; built once per run."""

    teams: tuple[str, ...]
    stories: tuple[Item, ...]
    issues: tuple[Item, ...]
    daily: Mapping[str, list[tuple[date, str]]]  # team -> (day, GitHub login) of each post
    members: Mapping[str, frozenset[str]]  # team -> GitHub logins of its students
    statuses: Counter  # every status name seen, for the data sheet
    pulls: tuple[Pull, ...] = ()
    snapshots: Mapping[str, Snapshot | None] = field(default_factory=dict)  # period name ->


@dataclass(frozen=True)
class Metric:
    id: str
    label: str
    higher_is_better: bool
    measure: Callable[[Context, str, RolePeriod, frozenset[str]], float | None]


@dataclass(frozen=True)
class TeamOutcome:
    team: str
    role: str
    values: dict[str, float | None]  # metric id -> value
    scores: dict[str, float]  # metric id -> score against the median (REQ-8.14)
    grade: int | None


@dataclass(frozen=True)
class PeriodOutcome:
    teams: list[TeamOutcome] = field(default_factory=list)
    students: dict[str, int] = field(default_factory=dict)  # name -> outcome grade


# --- Linking records to teams (REQ-8.12) ---


def tag_team(row: Row, teams: Iterable[str]) -> str:
    """The team of a team-<name> tag, if the name is one of the teams."""
    known = set(teams)
    for tag in (row.get("tags") or "").split(","):
        tag = tag.strip().lower()
        if tag.startswith(TEAM_TAG) and tag[len(TEAM_TAG) :] in known:
            return tag[len(TEAM_TAG) :]
    return ""


def changes_of(history: Iterable[Mapping[str, Any]]) -> tuple[Change, ...]:
    """Status changes of one item, oldest first."""
    found = []
    for entry in history:
        status = (entry.get("values_diff") or {}).get("status")
        day = parse_date(entry.get("created_at"))
        if not status or len(status) != 2 or day is None:
            continue
        user = ((entry.get("user") or {}).get("username") or "").lower()
        old, new = (normalize_name(str(value or "")) for value in status)
        found.append(Change(day, user, old, new))
    return tuple(sorted(found, key=lambda change: change.day))


def link_items(
    rows: Sequence[Row],
    histories: Sequence[History] | None,
    teams: Sequence[str],
    team_of_taiga: Mapping[str, str],
) -> tuple[Item, ...]:
    """Stories or issues with their team: the tag, else the team of the writer."""
    with_id = [row for row in rows if row.get("id")]  # the rows that have a history
    history_of = dict(zip((row["id"] for row in with_id), histories or [], strict=False))
    items = []
    for row in rows:
        team = tag_team(row, teams)
        tagged = bool(team)
        if not team:
            team = team_of_taiga.get((row.get("owner") or "").lower(), "")
        changes = changes_of(history_of.get(row.get("id"), []))
        items.append(Item(str(row.get("ref", "")), team, tagged, row, changes))
    return tuple(items)


def daily_posts(discussions: Iterable[Mapping[str, Any]], teams: Sequence[str]) -> dict:
    """Posts in each team's daily thread: the 'Günlük' category, team-<name> in the title."""
    posts: dict[str, list[tuple[date, str]]] = {}
    for discussion in discussions:
        category = ((discussion.get("category") or {}).get("name") or "").strip().lower()
        if category != DAILY_CATEGORY:
            continue
        title = (discussion.get("title") or "").lower()
        team = next((t for t in teams if f"{TEAM_TAG}{t}" in title), "")
        if not team:
            continue
        found = posts.setdefault(team, [])
        for comment in (discussion.get("comments") or {}).get("nodes", []):
            replies = (comment.get("replies") or {}).get("nodes", [])
            for node in [comment, *replies]:
                login = ((node.get("author") or {}).get("login") or "").lower()
                day = parse_date(node.get("createdAt"))
                if login and day:
                    found.append((day, login))
    return posts


def manual_test(body: str) -> bool:
    """True when the PR's test section describes a manual test together with its result."""
    text = HTML_COMMENT.sub("", body or "")
    heading = TEST_SECTION.search(text)
    if heading is None:
        return False
    section = text[heading.end() :]
    following = re.search(r"^#+ ", section, re.MULTILINE)
    section = section[: following.start()] if following else section
    return bool(MANUAL.search(section) and RESULT.search(section))


def is_test_file(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return path.startswith("tests/") or "/tests/" in path or name.startswith("test_")


def link_pulls(
    pulls: Iterable[Mapping[str, Any]],
    stories: Sequence[Item],
    team_of_github: Mapping[str, str],
) -> tuple[Pull, ...]:
    """Pull requests with their team: the story of a TG number, else the author's team."""
    team_of_ref = {story.ref: story.team for story in stories if story.team}
    found = []
    for pr in pulls:
        text = f"{pr.get('title', '')} {pr.get('headRefName', '')}"
        refs = tuple(dict.fromkeys(TG_REF.findall(text)))
        team = next((team_of_ref[r] for r in refs if r in team_of_ref), "")
        if not team:
            author = ((pr.get("author") or {}).get("login") or "").lower()
            team = team_of_github.get(author, "")
        paths = [f.get("path", "") for f in (pr.get("files") or {}).get("nodes", [])]
        found.append(
            Pull(
                number=pr.get("number", 0),
                team=team,
                refs=refs,
                created=parse_date(pr.get("createdAt")),
                merged=parse_date(pr.get("mergedAt")),
                tests_changed=any(is_test_file(path) for path in paths),
                manual_test=manual_test(pr.get("body") or ""),
            )
        )
    return tuple(found)


def build_context(
    matches: Sequence[MatchResult],
    stories: Sequence[Row],
    story_histories: Sequence[History] | None,
    issues: Sequence[Row],
    issue_histories: Sequence[History] | None,
    discussions: Iterable[Mapping[str, Any]],
    pulls: Iterable[Mapping[str, Any]] = (),
    snapshots: Mapping[str, Snapshot | None] | None = None,
) -> Context:
    """matches: students linked with the whole term; their team comes from the list."""
    teams = tuple(sorted({m.student.team for m in matches if m.student.team}))
    team_of_taiga = {a: m.student.team for m in matches if m.student.team for a in m.taiga}
    team_of_github = {a: m.student.team for m in matches if m.student.team for a in m.github}
    members: dict[str, set[str]] = defaultdict(set)
    for match in matches:
        if match.student.team:
            members[match.student.team] |= match.github
    story_items = link_items(stories, story_histories, teams, team_of_taiga)
    issue_items = link_items(issues, issue_histories, teams, team_of_taiga)
    statuses = Counter(
        status
        for item in story_items
        for change in item.changes
        for status in (change.old, change.new)
    )
    return Context(
        teams=teams,
        stories=story_items,
        issues=issue_items,
        daily=daily_posts(discussions, teams),
        members={team: frozenset(logins) for team, logins in members.items()},
        statuses=statuses,
        pulls=link_pulls(pulls, story_items, team_of_github),
        snapshots=dict(snapshots or {}),
    )


# --- Metrics (REQ-8.13) ---


def _in(day: date | None, period: RolePeriod) -> bool:
    return day is not None and period.start <= day <= period.end


def _share(hits: int, total: int) -> float | None:
    return hits / total if total else None


def _median(values: list[int]) -> float | None:
    return float(median(values)) if values else None


def _done_in(item: Item, period: RolePeriod) -> Change | None:
    """The first move into a done status inside the period, from a status that is not done."""
    return next(
        (c for c in item.changes if c.new in DONE and c.old not in DONE and _in(c.day, period)),
        None,
    )


def _team_stories(context: Context, team: str) -> list[Item]:
    return [item for item in context.stories if item.team == team]


def accepted(context: Context, team: str, period: RolePeriod, owners: frozenset[str]) -> float:
    return float(sum(1 for s in _team_stories(context, team) if _done_in(s, period)))


def accepted_by_po(
    context: Context, team: str, period: RolePeriod, owners: frozenset[str]
) -> float | None:
    done = [c for s in _team_stories(context, team) if (c := _done_in(s, period))]
    return _share(sum(1 for c in done if c.user in owners), len(done))


def acceptance_wait(
    context: Context, team: str, period: RolePeriod, owners: frozenset[str]
) -> float | None:
    waits = []
    for story in _team_stories(context, team):
        done = _done_in(story, period)
        if done is None:
            continue
        testing = [c for c in story.changes if c.new in TESTING and c.day <= done.day]
        if testing:
            waits.append((done.day - testing[-1].day).days)
    return _median(waits)


def ready_first(
    context: Context, team: str, period: RolePeriod, owners: frozenset[str]
) -> float | None:
    started = []
    for story in _team_stories(context, team):
        first = story.first(IN_PROGRESS)
        if first and _in(first.day, period):
            was_ready = any(c.new in READY and c.day <= first.day for c in story.changes)
            started.append(was_ready)
    return _share(sum(started), len(started))


def transparency(
    context: Context, team: str, period: RolePeriod, owners: frozenset[str]
) -> float | None:
    written = [s for s in _team_stories(context, team) if _in(s.created, period)]
    clear = sum(1 for s in written if s.tagged and (s.row.get("epics") or "").strip())
    return _share(clear, len(written))


def bug_aging(
    context: Context, team: str, period: RolePeriod, owners: frozenset[str]
) -> float | None:
    """Share of the team's issues written in the period that stayed 'new' over 7 days."""
    last_day = period.end - timedelta(days=BUG_WAIT_DAYS)
    issues = [
        i
        for i in context.issues
        if i.team == team and i.created and period.start <= i.created <= last_day
    ]
    waited = 0
    for issue in issues:
        moved = next((c for c in issue.changes if c.old in NEW), None)
        limit = issue.created + timedelta(days=BUG_WAIT_DAYS)
        if moved is None or moved.day > limit:
            waited += 1
    return _share(waited, len(issues))


def _sprint_stories(context: Context, team: str, period: RolePeriod) -> list[tuple[Item, date]]:
    """Stories of sprints that end in the period; archived stories left the sprint's scope."""
    found = []
    for story in _team_stories(context, team):
        if normalize_name(story.row.get("status") or "") in ARCHIVED:
            continue
        finish = parse_date(story.row.get("sprint_estimated_finish"))
        if _in(finish, period):
            found.append((story, finish))
    return found


def sprint_reliability(
    context: Context, team: str, period: RolePeriod, owners: frozenset[str]
) -> float | None:
    planned = _sprint_stories(context, team, period)
    finished = 0
    for story, finish in planned:
        done = next((c for c in story.changes if c.new in DONE and c.old not in DONE), None)
        finished += done is not None and done.day <= finish
    return _share(finished, len(planned))


def cycle_time(
    context: Context, team: str, period: RolePeriod, owners: frozenset[str]
) -> float | None:
    days = []
    for story in _team_stories(context, team):
        done = _done_in(story, period)
        started = story.first(IN_PROGRESS)
        if done and started and started.day <= done.day:
            days.append((done.day - started.day).days)
    return _median(days)


def points_entered(
    context: Context, team: str, period: RolePeriod, owners: frozenset[str]
) -> float | None:
    planned = _sprint_stories(context, team, period)
    return _share(sum(1 for s, _ in planned if _points(s.row) > 0), len(planned))


def daily_meeting(
    context: Context, team: str, period: RolePeriod, owners: frozenset[str]
) -> float | None:
    """Share of (member, week) pairs with at least two posts in the team's daily thread."""
    if team not in context.daily:
        return None  # no thread for the team: not the team's fault (REQ-8.14)
    members = context.members.get(team, frozenset())
    weeks = _weeks(period)
    if not members or not weeks:
        return None
    posts = Counter(
        (login, _monday(day))
        for day, login in context.daily[team]
        if login in members and _in(day, period)
    )
    met = sum(1 for login in members for week in weeks if posts[(login, week)] >= POSTS_PER_WEEK)
    return met / (len(members) * len(weeks))


def _pulls_of(context: Context, ref: str) -> list[Pull]:
    return [pull for pull in context.pulls if ref in pull.refs]


def tested_stories(
    context: Context, team: str, period: RolePeriod, owners: frozenset[str]
) -> float | None:
    """Share of stories done in the period with a PR that changed tests or tested by hand."""
    done = [s for s in _team_stories(context, team) if _done_in(s, period)]
    tested = sum(1 for s in done if any(p.tested for p in _pulls_of(context, s.ref)))
    return _share(tested, len(done))


def rules_tested(
    context: Context, team: str, period: RolePeriod, owners: frozenset[str]
) -> float | None:
    snapshot = context.snapshots.get(period.name)
    return snapshot.rule_coverage(team) if snapshot else None


def code_coverage(
    context: Context, team: str, period: RolePeriod, owners: frozenset[str]
) -> float | None:
    snapshot = context.snapshots.get(period.name)
    return snapshot.coverage(team) if snapshot else None


def done_with_pull(
    context: Context, team: str, period: RolePeriod, owners: frozenset[str]
) -> float | None:
    done = [s for s in _team_stories(context, team) if _done_in(s, period)]
    merged = sum(1 for s in done if any(p.merged for p in _pulls_of(context, s.ref)))
    return _share(merged, len(done))


def rework(context: Context, team: str, period: RolePeriod, owners: frozenset[str]) -> float | None:
    """Share of stories sent to testing in the period that came back to work."""
    tested = returned = 0
    for story in _team_stories(context, team):
        if not any(c.new in TESTING and _in(c.day, period) for c in story.changes):
            continue
        tested += 1
        returned += any(
            c.old in TESTING and c.new in IN_PROGRESS and _in(c.day, period) for c in story.changes
        )
    return _share(returned, tested)


def pull_days(
    context: Context, team: str, period: RolePeriod, owners: frozenset[str]
) -> float | None:
    days = [
        (p.merged - p.created).days
        for p in context.pulls
        if p.team == team and p.created and _in(p.merged, period)
    ]
    return _median(days)


def _points(row: Row) -> float:
    try:
        return float((row.get("total-points") or "0").replace(",", "."))
    except ValueError:
        return 0.0


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _weeks(period: RolePeriod) -> list[date]:
    """Mondays of the weeks that lie fully inside the period."""
    week = _monday(period.start)
    if week < period.start:
        week += timedelta(days=7)
    found = []
    while week + timedelta(days=6) <= period.end:
        found.append(week)
        week += timedelta(days=7)
    return found


METRICS: dict[str, tuple[Metric, ...]] = {
    "Product Owner": (
        Metric("po.accepted", "Kabul edilen hikâye", True, accepted),
        Metric("po.accepted_by_po", "Bitti'yi PO yaptı", True, accepted_by_po),
        Metric("po.acceptance_wait", "Kabul bekleme (gün)", False, acceptance_wait),
        Metric("po.ready_first", "Önce Hazır", True, ready_first),
        Metric("po.transparency", "Etiket ve epic", True, transparency),
        Metric("po.bug_aging", "7 günden uzun Yeni hata", False, bug_aging),
    ),
    "Scrum Master": (
        Metric("sm.sprint_reliability", "Sprintte biten", True, sprint_reliability),
        Metric("sm.cycle_time", "Döngü süresi (gün)", False, cycle_time),
        Metric("sm.points_entered", "Puanı girilen", True, points_entered),
        Metric("sm.daily_meeting", "Günlüğe haftada 2 yazı", True, daily_meeting),
    ),
    "Testçi": (
        Metric("test.stories", "Testi olan hikâye", True, tested_stories),
        Metric("test.rules", "Testte geçen iş kuralı", True, rules_tested),
    ),
}
DEVELOPER_METRICS = (
    Metric("dev.coverage", "Kod kapsaması", True, code_coverage),
    Metric("dev.with_pull", "Birleşmiş PR'ı olan", True, done_with_pull),
    Metric("dev.rework", "Testten geri dönen", False, rework),
    Metric("dev.pull_days", "PR süresi (gün)", False, pull_days),
)
METRICS["Back"] = DEVELOPER_METRICS
METRICS["Front"] = DEVELOPER_METRICS


# --- Scores and grades (REQ-8.14) ---


def score(value: float, middle: float, higher_is_better: bool, factor: float) -> float:
    """One team's value against the median of the teams, at most MAX_SCORE."""
    if higher_is_better:
        result = value / (middle * factor)
    elif value == 0:
        result = MAX_SCORE
    else:
        result = middle / (value * factor)
    return min(MAX_SCORE, result)


def team_outcomes(
    metrics: Sequence[Metric],
    values: Mapping[str, Mapping[str, float | None]],
    role: str,
    factor: float,
) -> list[TeamOutcome]:
    """values: team -> metric id -> value. Missing values are left out, not 0."""
    scores: dict[str, dict[str, float]] = {team: {} for team in values}
    for metric in metrics:
        found = {t: v[metric.id] for t, v in values.items() if v.get(metric.id) is not None}
        if not found:
            continue
        middle = median(found.values())
        if middle == 0:
            continue  # nothing to compare with (REQ-8.14)
        for team, value in found.items():
            scores[team][metric.id] = score(value, middle, metric.higher_is_better, factor)
    results = []
    for team in values:
        team_scores = scores[team]
        grade = None
        if team_scores:
            mean = Decimal(str(sum(team_scores.values()) / len(team_scores))) * 100
            grade = min(100, int(mean.quantize(Decimal("1"), rounding=ROUND_HALF_UP)))
        results.append(TeamOutcome(team, role, dict(values[team]), team_scores, grade))
    return results


def period_outcome(
    context: Context, period: RolePeriod, matches: Sequence[MatchResult], factor: float
) -> PeriodOutcome:
    """Outcome grades of one period for every role that has metrics."""
    if not context.teams:
        return PeriodOutcome()
    outcome = PeriodOutcome()
    for role, metrics in METRICS.items():
        holders = [m for m in matches if canonical_role(m.student.role) == role and m.student.team]
        values = {}
        for team in context.teams:
            owners = frozenset(a for m in holders if m.student.team == team for a in m.taiga)
            values[team] = {
                metric.id: metric.measure(context, team, period, owners) for metric in metrics
            }
        teams = team_outcomes(metrics, values, role, factor)
        outcome.teams.extend(teams)
        grade_of = {result.team: result.grade for result in teams}
        for match in holders:
            if not match.unmatched and grade_of.get(match.student.team) is not None:
                outcome.students[match.student.name] = grade_of[match.student.team]
    return outcome


def data_notes(context: Context, matches: Sequence[MatchResult]) -> list[tuple[str, str]]:
    """What the instructor should check in the team data (REQ-8.16)."""
    if not context.teams:
        return [("Ekip", "öğrenci listesinde 'takim' sütunu yok: rol sonuç notu hesaplanmadı")]
    notes = [("Ekipler", ", ".join(context.teams))]
    no_team = [m.student.name for m in matches if not m.student.team]
    if no_team:
        notes.append(("Ekibi olmayan öğrenci", ", ".join(no_team)))
    for team in context.teams:
        stories = _team_stories(context, team)
        untagged = sum(1 for s in stories if not s.tagged)
        notes.append(
            (f"{team}: hikâye", f"{len(stories)}, etiketsiz {untagged} (yazanın ekibinden)")
        )
    orphans = [s.ref for s in context.stories if not s.team]
    if orphans:
        notes.append(("Ekipsiz hikâye", ", ".join(f"#{ref}" for ref in orphans)))
    orphan_issues = [i.ref for i in context.issues if not i.team]
    if orphan_issues:
        notes.append(("Ekipsiz hata kaydı", ", ".join(f"#{ref}" for ref in orphan_issues)))
    orphan_pulls = [p.number for p in context.pulls if not p.team]
    if orphan_pulls:
        notes.append(("Ekipsiz PR", ", ".join(f"#{n}" for n in orphan_pulls)))
    if not context.snapshots:
        notes.append(("EventHub kopyası", "verilmedi (--eventhub): kapsama ölçütleri dışarıda"))
    for name, snapshot in context.snapshots.items():
        if snapshot is None:
            notes.append((f"EventHub {name}", "dönem sonuna kadar main'de commit yok"))
        else:
            failed = f", başarısız test {snapshot.failed}" if snapshot.failed else ""
            notes.append((f"EventHub {name}", f"commit {snapshot.commit[:8]}{failed}"))
    missing = [t for t in context.teams if t not in context.daily]
    if missing:
        notes.append(("Günlük başlığı olmayan ekip", ", ".join(missing) + " (ölçüt dışarıda)"))
    groups = {"yeni": NEW, "hazır": READY, "yapılıyor": IN_PROGRESS, "testte": TESTING}
    groups["bitti"] = DONE
    groups["arşiv (sprint ölçütlerine girmez)"] = ARCHIVED
    for status, count in sorted(context.statuses.items()):
        group = next((name for name, names in groups.items() if status in names), "tanınmadı")
        notes.append((f"Durum '{status}'", f"{count} geçiş, grup: {group}"))
    return notes
