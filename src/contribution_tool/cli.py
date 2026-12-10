"""Command line interface (REQ-5.3)."""

from __future__ import annotations

import argparse
import functools
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from contribution_tool.adjustments import load_adjustments
from contribution_tool.excel import write_excel
from contribution_tool.github import GitHubData, collect_github
from contribution_tool.github_api import (
    default_token_file,
    fetch_discussions,
    fetch_pull_requests,
    get_token,
    graphql_request,
)
from contribution_tool.report import Report, build_report
from contribution_tool.scoring import DEFAULT_TARGET_FACTOR
from contribution_tool.students import load_students
from contribution_tool.taiga import (
    TaigaData,
    collect_taiga,
    load_csv,
    load_exports_from_config,
    merge_taiga,
)
from contribution_tool.taiga_api import get_credentials, login, taiga_request
from contribution_tool.taiga_cache import DEFAULT_HISTORY_DIR, HistoryCache, cached_histories
from contribution_tool.taiga_history import collect_history

DEFAULT_REPO = "iu-dev-hub/eventhub"
TAIGA_FILES = ("userstories.csv", "tasks.csv", "issues.csv")
TAIGA_HISTORY_DIR = DEFAULT_HISTORY_DIR


def taiga_links_file() -> Path:
    """The Taiga export links live next to the GitHub token, outside the repository."""
    return default_token_file().parent / "taiga-links.toml"


def add_source_arguments(parser: argparse.ArgumentParser, dates: bool = True) -> None:
    """Where the contributions come from; shared with contribution-review.

    dates=False leaves out --start and --end, for commands that take the role periods.
    """
    taiga = parser.add_mutually_exclusive_group()
    taiga.add_argument("--taiga", type=Path, help=f"folder with {', '.join(TAIGA_FILES)}")
    taiga.add_argument(
        "--taiga-online",
        action="store_true",
        help="download the Taiga exports from the links in the config folder",
    )
    parser.add_argument("--repo", default=DEFAULT_REPO, help=f"default: {DEFAULT_REPO}")
    if dates:
        parser.add_argument("--start", type=date.fromisoformat, help="first day, YYYY-MM-DD")
        parser.add_argument("--end", type=date.fromisoformat, help="last day, YYYY-MM-DD")
    parser.add_argument(
        "--no-taiga-history",
        action="store_true",
        help="use only the Taiga CSV exports, without logging in to Taiga",
    )


def check_dates(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    if args.start and args.end and args.start > args.end:
        parser.error("--start must not be after --end")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="contribution-tool",
        description="Grade student contributions to EventHub from GitHub and Taiga.",
    )
    parser.add_argument("--students", required=True, type=Path, help="student list CSV")
    add_source_arguments(parser)
    parser.add_argument("--role", help="role column in the student list, e.g. rol_d1")
    parser.add_argument(
        "--factor", type=float, default=DEFAULT_TARGET_FACTOR, help="role target factor"
    )
    parser.add_argument("--adjustments", type=Path, help="instructor adjustments CSV")
    parser.add_argument("--excel", type=Path, help="also save the report to this Excel file")
    args = parser.parse_args(argv)
    check_dates(parser, args)
    return args


def run(args: argparse.Namespace) -> Report:
    """Read all inputs, download GitHub data and build the report."""
    students = load_students(args.students, role_column=args.role)
    adjustments = load_adjustments(args.adjustments) if args.adjustments else []
    github, taiga = collect(args)
    return build_report(students, github, taiga, args.factor, adjustments)


@dataclass(frozen=True)
class Sources:
    """Everything downloaded once; count_sources counts it for one date range."""

    pull_requests: list
    discussions: list
    exports: list[list[dict[str, str]]] | None = None
    story_histories: list | None = None  # one per story row with an id, in row order
    task_histories: list | None = None
    issue_histories: list | None = None


def collect(args: argparse.Namespace) -> tuple[GitHubData, TaigaData]:
    """Download the contributions from Taiga and GitHub and count them."""
    return count_sources(download(args), args.start, args.end)


def download(args: argparse.Namespace) -> Sources:
    """Download from Taiga (when asked) and GitHub, without counting anything yet."""
    exports = None
    if args.taiga:
        exports = _load_taiga_exports(args.taiga)
    elif args.taiga_online:
        exports = load_exports_from_config(taiga_links_file())
    histories = (None, None, None)
    if exports and not args.no_taiga_history:
        histories = _taiga_histories(*exports)

    send = graphql_request(get_token())
    pull_requests = fetch_pull_requests(args.repo, send)
    discussions = fetch_discussions(args.repo, send)
    return Sources(pull_requests, discussions, exports, *histories)


def count_sources(
    sources: Sources, start: date | None, end: date | None
) -> tuple[GitHubData, TaigaData]:
    """Count the downloaded contributions inside one date range."""
    taiga = TaigaData()
    if sources.exports:
        stories, tasks, issues = sources.exports
        taiga = collect_taiga(stories, tasks, issues, start, end)
        if sources.story_histories is not None:
            others = (sources.task_histories or []) + (sources.issue_histories or [])
            history = collect_history(sources.story_histories, others, start, end)
            taiga = merge_taiga(taiga, history)
    github = collect_github(sources.pull_requests, sources.discussions, start, end)
    return github, taiga


def _load_taiga_exports(folder: Path) -> list[list[dict[str, str]]]:
    paths = [folder / name for name in TAIGA_FILES]
    missing = [str(path) for path in paths if not path.exists()]
    if missing:
        raise FileNotFoundError(f"Taiga export not found: {', '.join(missing)}")
    return [load_csv(path) for path in paths]


def _taiga_histories(
    stories: list[dict[str, str]],
    tasks: list[dict[str, str]],
    issues: list[dict[str, str]],
) -> tuple[list, list, list]:
    """Change histories of stories, tasks and issues (REQ-1.7 to REQ-1.10).

    Histories of unchanged items are read from the saved copy; Taiga is logged in to only
    when something must be downloaded.
    """
    cache = HistoryCache(TAIGA_HISTORY_DIR)
    connect = functools.cache(lambda: taiga_request(login(*get_credentials())))
    total = len(stories) + len(tasks) + len(issues)
    print(f"Downloading Taiga history for {total} items...", file=sys.stderr)
    story_histories = cached_histories("userstory", stories, cache, connect)
    task_histories = cached_histories("task", tasks, cache, connect)
    issue_histories = cached_histories("issue", issues, cache, connect)
    print(
        f"Taiga history: {cache.downloaded} downloaded, {cache.reused} from the saved copy",
        file=sys.stderr,
    )
    return story_histories, task_histories, issue_histories


def format_report(report: Report) -> str:
    """Plain text summary for the terminal."""
    width = max([len("Student")] + [len(r.name) for r in report.students])
    lines = [
        f"{'Student':<{width}}  {'Role':<13}  {'Grade':>9}  {'Adj':>4}  {'Final':>5}"
        f"  {'Score':>6}  Accounts"
    ]
    for r in report.students:
        grade = "UNMATCHED" if r.unmatched else str(r.grade)
        adjustment = f"{r.adjustment:+d}" if r.adjustment else ""
        final = "-" if r.final is None else str(r.final)
        accounts = ", ".join(r.accounts) or "-"
        lines.append(
            f"{r.name:<{width}}  {r.role:<13}  {grade:>9}  {adjustment:>4}  {final:>5}"
            f"  {r.score:>6.1f}  {accounts}"
        )

    adjusted = [r for r in report.students if r.reasons]
    if adjusted:
        lines += ["", "Adjustments:"]
        lines += [f"  - {r.name} {reason}" for r in adjusted for reason in r.reasons]
    if report.targets:
        lines += ["", "Role targets:"]
        lines += [f"  {role}: {target:.1f}" for role, target in sorted(report.targets.items())]
    if report.warnings:
        lines += ["", "Warnings:"]
        lines += [f"  - {warning}" for warning in report.warnings]
    if report.unlinked:
        lines += ["", "Active accounts not linked to any student:"]
        lines += [f"  - {account}" for account in report.unlinked]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        report = run(args)
    except (ValueError, RuntimeError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(format_report(report))
    if args.excel:
        period = f"{args.start or 'start'} – {args.end or 'today'}"
        title = f"{args.repo} · {period} · {args.role or 'role'}"
        print(f"Saved: {write_excel(report, args.excel, title)}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
