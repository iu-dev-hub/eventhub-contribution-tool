"""The EventHub repository at the end of a role period (REQ-8.15).

For each period the last main commit up to the period's last day is exported from the
instructor's local clone into a temporary folder. There the unit and integration tests
run with coverage, CODEOWNERS says which team owns each file, and the business rules
are compared with the test files. The result is saved by commit, so a commit is
measured only once. Nothing is changed in the clone.

Flet screens (files that import flet) are tested by hand (mobile_client/README.md) and
are left out of the coverage, as HTML templates are for the web teams.
"""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

DEFAULT_SNAPSHOT_DIR = Path("data") / "cache" / "eventhub"
TEST_FOLDERS = ("tests/unit", "tests/integration")
COVERED_PACKAGES = ("app", "mobile_client")
RULES_FILE = "docs/business-rules.md"
CODEOWNERS_FILE = ".github/CODEOWNERS"
TEAM_OWNER = re.compile(r"@[\w.-]+/team-([\w-]+)", re.IGNORECASE)
SECTION = re.compile(r"^##\s+BR-(\d+)\..*\(team-([\w-]+)\)", re.IGNORECASE)
RULE = re.compile(r"^\s*-\s*\*\*(BR-\d+\.\d+)\*\*")
MENTION = re.compile(r"\bBR-\d+\.\d+\b")
FLET = re.compile(r"^\s*(import flet|from flet\b)", re.MULTILINE)
FAILED = re.compile(r"(\d+) failed")
TIMEOUT_SECONDS = 900


@dataclass(frozen=True)
class Snapshot:
    commit: str
    files: dict[str, tuple[int, int]]  # path -> (covered lines + branches, all of them)
    failed: int  # failing tests; the coverage is still measured
    owners: list[tuple[str, str]]  # CODEOWNERS pattern -> team ("" when not a team)
    rules: dict[str, list[str]]  # team -> its business rule codes
    mentioned: list[str]  # rule codes that appear in at least one test file

    def coverage(self, team: str) -> float | None:
        """Line and branch coverage of the team's files (REQ-8.13)."""
        covered = total = 0
        for path, (hit, count) in self.files.items():
            if owner_team(path, self.owners) == team:
                covered += hit
                total += count
        return covered / total if total else None

    def rule_coverage(self, team: str) -> float | None:
        """Share of the team's business rules that a test mentions (REQ-8.13)."""
        codes = self.rules.get(team, [])
        if not codes:
            return None
        mentioned = set(self.mentioned)
        return sum(1 for code in codes if code in mentioned) / len(codes)


# --- CODEOWNERS ---


def parse_codeowners(text: str) -> list[tuple[str, str]]:
    """(pattern, team) for each rule; the team is "" for owners that are not a team."""
    rules = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        pattern, *owners = line.split()
        team = next((m.group(1).lower() for o in owners if (m := TEAM_OWNER.fullmatch(o))), "")
        rules.append((pattern, team))
    return rules


def matches(pattern: str, path: str) -> bool:
    """A CODEOWNERS pattern against a path from the repository root (gitignore style).

    '*' does not cross a '/'; a pattern ending in '/' is a folder; a pattern with a '/'
    other than at its end is anchored to the root, otherwise it matches at any depth.
    """
    anchored = "/" in pattern.rstrip("/")
    body = pattern.strip("/")
    regex = re.escape(body).replace(r"\*\*", ".*").replace(r"\*", "[^/]*").replace(r"\?", "[^/]")
    prefix = "" if anchored else "(?:.*/)?"
    return re.fullmatch(f"{prefix}{regex}(?:/.*)?", path) is not None


def owner_team(path: str, rules: Sequence[tuple[str, str]]) -> str:
    """The team of the last matching rule, as in GitHub; "" when no team owns the file."""
    team = ""
    for pattern, owner in rules:
        if matches(pattern, path):
            team = owner
    return team


# --- Business rules ---


def parse_rules(text: str) -> dict[str, list[str]]:
    """Rule codes of each team section, e.g. '## BR-1. Hesaplar (team-accounts)'."""
    rules: dict[str, list[str]] = {}
    team = ""
    for line in text.splitlines():
        if line.startswith("## "):
            section = SECTION.match(line)
            team = section.group(2).lower() if section else ""
            continue
        rule = RULE.match(line)
        if team and rule and rule.group(1) not in rules.setdefault(team, []):
            rules[team].append(rule.group(1))
    return rules


def mentioned_rules(folder: Path) -> list[str]:
    """Rule codes found in test files: names, docstrings or comments."""
    found: set[str] = set()
    for path in sorted(folder.rglob("test*.py")):
        found |= set(MENTION.findall(path.read_text(encoding="utf-8", errors="replace")))
    return sorted(found)


# --- Git and the test run ---


def git(repo: Path, *args: str) -> bytes:
    result = subprocess.run(
        ["git", "-C", str(repo), *args], capture_output=True, check=False, timeout=120
    )
    if result.returncode != 0:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"git {' '.join(args)}: {message}")
    return result.stdout


def last_commit(repo: Path, day: date) -> str | None:
    """The last commit on main up to the end of the day (Turkey time); None if none."""
    branch = "origin/main"
    try:
        git(repo, "rev-parse", "--verify", "--quiet", branch)
    except RuntimeError:
        branch = "main"
    until = f"{(day + timedelta(days=1)).isoformat()}T00:00:00+03:00"
    commit = git(repo, "rev-list", "-1", "--first-parent", f"--before={until}", branch)
    return commit.decode().strip() or None


def export(repo: Path, commit: str, folder: Path) -> None:
    """The files of the commit, without touching the clone's working tree."""
    data = git(repo, "archive", "--format=tar", commit)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        archive.extractall(folder, filter="data")


def run_tests(folder: Path, python: str) -> tuple[dict, int]:
    """Coverage JSON and the number of failing tests; a failing test does not stop it."""
    report = folder / ".coverage-report.json"
    command = [python, "-m", "pytest", *[t for t in TEST_FOLDERS if (folder / t).exists()]]
    command += ["-q", "-p", "no:cacheprovider", "--cov-branch", "--cov-fail-under=0"]
    command += [f"--cov={package}" for package in COVERED_PACKAGES]
    command += [f"--cov-report=json:{report}"]
    result = subprocess.run(
        command, cwd=folder, capture_output=True, text=True, timeout=TIMEOUT_SECONDS, check=False
    )
    if not report.exists():
        tail = "\n".join((result.stdout + result.stderr).strip().splitlines()[-5:])
        raise RuntimeError(f"EventHub tests did not run with {python}:\n{tail}")
    failed = FAILED.findall(result.stdout)
    return json.loads(report.read_text(encoding="utf-8")), int(failed[-1]) if failed else 0


def file_coverage(report: Mapping, folder: Path) -> dict[str, tuple[int, int]]:
    """(covered, all) lines and branches per file; flet screens are left out."""
    files = {}
    for path, data in report.get("files", {}).items():
        source = folder / path
        if source.exists() and FLET.search(source.read_text(encoding="utf-8", errors="replace")):
            continue
        summary = data["summary"]
        covered = summary["covered_lines"] + summary.get("covered_branches", 0)
        total = summary["num_statements"] + summary.get("num_branches", 0)
        files[path.replace("\\", "/")] = (covered, total)
    return files


def measure(repo: Path, commit: str, python: str) -> Snapshot:
    with tempfile.TemporaryDirectory(prefix="eventhub-") as temporary:
        folder = Path(temporary)
        export(repo, commit, folder)
        report, failed = run_tests(folder, python)
        owners = folder / CODEOWNERS_FILE
        rules = folder / RULES_FILE
        return Snapshot(
            commit=commit,
            files=file_coverage(report, folder),
            failed=failed,
            owners=parse_codeowners(owners.read_text(encoding="utf-8")) if owners.exists() else [],
            rules=parse_rules(rules.read_text(encoding="utf-8")) if rules.exists() else {},
            mentioned=mentioned_rules(folder),
        )


def snapshot(
    repo: Path, day: date, python: str | None = None, folder: Path = DEFAULT_SNAPSHOT_DIR
) -> Snapshot | None:
    """The repository at the end of the day, measured once per commit; None if no commit."""
    commit = last_commit(repo, day)
    if commit is None:
        return None
    saved = folder / f"{commit}.json"
    if saved.exists():
        return _load(saved)
    print(f"EventHub {commit[:8]} ({day}): running the tests...", file=sys.stderr)
    result = measure(repo, commit, python or default_python(repo))
    folder.mkdir(parents=True, exist_ok=True)
    saved.write_text(json.dumps(result.__dict__, ensure_ascii=False), encoding="utf-8")
    return result


def default_python(repo: Path) -> str:
    """The clone's own virtual environment if it has one, else this Python."""
    for candidate in (repo / ".venv" / "bin" / "python", repo / ".venv" / "Scripts" / "python.exe"):
        if candidate.exists():
            return str(candidate)
    return sys.executable


def _load(path: Path) -> Snapshot:
    data = json.loads(path.read_text(encoding="utf-8"))
    return Snapshot(
        commit=data["commit"],
        files={p: (c, t) for p, (c, t) in data["files"].items()},
        failed=data["failed"],
        owners=[(p, t) for p, t in data["owners"]],
        rules=data["rules"],
        mentioned=data["mentioned"],
    )


def snapshots(
    repo: Path | None, periods: Iterable, python: str | None = None
) -> dict[str, Snapshot | None]:
    """One snapshot per period name; empty when no clone was given."""
    if repo is None:
        return {}
    return {period.name: snapshot(repo, period.end, python) for period in periods}
