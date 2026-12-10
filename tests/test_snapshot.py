"""Tests for measuring the EventHub repository at the end of a period (REQ-8.15).

The repository is a tiny made-up git repository in a temporary folder; its tests run
with this Python, so no network and no EventHub clone are needed.
"""

import os
import subprocess
import sys
from datetime import date

import pytest

from contribution_tool import snapshot as snap
from contribution_tool.periods import RolePeriod
from contribution_tool.snapshot import (
    Snapshot,
    default_python,
    file_coverage,
    last_commit,
    matches,
    mentioned_rules,
    owner_team,
    parse_codeowners,
    parse_rules,
    snapshot,
    snapshots,
)

CODEOWNERS = """\
# Module ownership
/app/accounts/            @iu-dev-hub/team-accounts
/app/events/              @iu-dev-hub/team-events   # inline comment
/tests/                   @iu-dev-hub/scrum-masters
/tests/unit/test_accounts*.py   @iu-dev-hub/team-accounts
/app/templates/*.html     @iu-dev-hub/scrum-masters
/docs/business-rules.md   @hoca
"""

RULES = """\
# İhtiyaç Dokümanı

> Kural kodları (ör. `BR-3.2`) testlerde kullanılır.

## BR-1. Hesaplar (team-accounts)

- **BR-1.1** Herkes kayıt olur.
- **BR-1.2** Şifre 8–20 karakter olmalı (BR-2.1 ile ilgili değil).
- **BR-1.1** Tekrar yazılmış kural.

## BR-2. Etkinlikler (team-events)

- **BR-2.1** Salonları yöneticiler tanımlar.

## Durumlar

- **BR-9.9** Bir ekibe ait olmayan bölüm.
"""


# CODEOWNERS


def test_codeowners_rules_keep_only_team_owners():
    rules = parse_codeowners(CODEOWNERS)
    assert rules[0] == ("/app/accounts/", "accounts")
    assert rules[1] == ("/app/events/", "events")
    assert rules[2] == ("/tests/", "")  # scrum-masters is not a team
    assert rules[-1] == ("/docs/business-rules.md", "")


@pytest.mark.parametrize(
    ("pattern", "path", "expected"),
    [
        ("/app/accounts/", "app/accounts/services.py", True),
        ("/app/accounts/", "app/accountsx/services.py", False),
        ("/app/templates/*.html", "app/templates/base.html", True),
        ("/app/templates/*.html", "app/templates/accounts/login.html", False),  # * stops at /
        ("/tests/unit/test_accounts*.py", "tests/unit/test_accounts_cli.py", True),
        ("tests/conftest.py", "tests/conftest.py", True),
        ("*.md", "docs/guides/communication.md", True),  # no slash: any depth
        ("/docs/**", "docs/a/b.md", True),
        ("/ROLES.md", "docs/ROLES.md", False),
    ],
)
def test_codeowners_patterns(pattern, path, expected):
    assert matches(pattern, path) is expected


def test_last_matching_rule_wins():
    rules = parse_codeowners(CODEOWNERS)
    assert owner_team("tests/unit/test_accounts_cli.py", rules) == "accounts"
    assert owner_team("tests/unit/test_events.py", rules) == ""
    assert owner_team("app/core/db.py", rules) == ""


# Business rules


def test_rules_of_each_team_section():
    assert parse_rules(RULES) == {"accounts": ["BR-1.1", "BR-1.2"], "events": ["BR-2.1"]}


def test_rule_codes_are_found_in_test_files(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_a.py").write_text('"""BR-1.1 ve BR-2.1."""\n', encoding="utf-8")
    (tmp_path / "tests" / "helper.py").write_text("# BR-1.2\n", encoding="utf-8")  # not a test
    assert mentioned_rules(tmp_path) == ["BR-1.1", "BR-2.1"]


def test_team_coverage_and_rule_coverage():
    result = Snapshot(
        commit="abc",
        files={
            "app/accounts/a.py": (8, 10),
            "app/accounts/b.py": (2, 10),
            "app/core/db.py": (0, 50),
            "app/events/empty.py": (0, 0),
        },
        failed=0,
        owners=parse_codeowners(CODEOWNERS),
        rules=parse_rules(RULES),
        mentioned=["BR-1.1"],
    )
    assert result.coverage("accounts") == 0.5
    assert result.coverage("events") is None  # no lines to cover
    assert result.rule_coverage("accounts") == 0.5
    assert result.rule_coverage("events") == 0.0
    assert result.rule_coverage("mobile") is None  # no rule section


def test_flet_screens_are_left_out_of_the_coverage(tmp_path):
    (tmp_path / "mobile_client").mkdir()
    (tmp_path / "mobile_client" / "view.py").write_text("import flet as ft\n", encoding="utf-8")
    (tmp_path / "mobile_client" / "api.py").write_text("import json\n", encoding="utf-8")
    summary = {"covered_lines": 3, "num_statements": 4, "covered_branches": 1, "num_branches": 2}
    report = {
        "files": {
            "mobile_client/view.py": {"summary": summary},
            "mobile_client/api.py": {"summary": summary},
        }
    }
    assert file_coverage(report, tmp_path) == {"mobile_client/api.py": (4, 6)}


# The repository at the end of a period


def git(repo, *args, day="2026-10-10"):
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.org",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.org",
        "GIT_AUTHOR_DATE": f"{day}T12:00:00+03:00",
        "GIT_COMMITTER_DATE": f"{day}T12:00:00+03:00",
    }
    subprocess.run(["git", "-C", str(repo), *args], check=True, env=env, capture_output=True)


def write(repo, path, text):
    target = repo / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


@pytest.fixture
def repo(tmp_path):
    repo = tmp_path / "eventhub"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    write(repo, ".github/CODEOWNERS", "/app/accounts/ @iu-dev-hub/team-accounts\n")
    write(repo, "docs/business-rules.md", RULES)
    write(repo, "app/__init__.py", "")
    write(repo, "app/accounts/__init__.py", "")
    write(
        repo,
        "app/accounts/rules.py",
        "def valid(password):\n    if len(password) < 8:\n        return False\n    return True\n",
    )
    write(repo, "tests/__init__.py", "")
    write(repo, "tests/unit/__init__.py", "")
    write(
        repo,
        "tests/unit/test_accounts.py",
        '"""BR-1.2"""\nfrom app.accounts.rules import valid\n\n\n'
        "def test_short():\n    assert not valid('abc')\n",
    )
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "first", day="2026-10-10")
    write(repo, "tests/unit/test_more.py", "def test_fails():\n    assert False\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "second", day="2026-11-20")
    return repo


def test_last_commit_up_to_the_end_of_the_day(repo):
    first = last_commit(repo, date(2026, 10, 10))
    second = last_commit(repo, date(2026, 11, 30))
    assert first and second and first != second
    assert last_commit(repo, date(2026, 10, 9)) is None


def test_tests_run_at_the_commit_and_the_result_is_saved(repo, tmp_path, monkeypatch):
    saved = tmp_path / "saved"
    result = snapshot(repo, date(2026, 10, 31), sys.executable, saved)
    assert result.commit == last_commit(repo, date(2026, 10, 31))
    assert result.failed == 0
    covered, total = result.files["app/accounts/rules.py"]
    assert (covered, total) == (4, 6)  # the 'return True' line and one branch are not run
    assert result.coverage("accounts") == pytest.approx(4 / 6)
    assert result.rule_coverage("accounts") == 0.5  # BR-1.2 of BR-1.1 and BR-1.2

    def must_not_run(*args):
        raise AssertionError("a measured commit is read back")

    monkeypatch.setattr(snap, "measure", must_not_run)
    assert snapshot(repo, date(2026, 10, 31), sys.executable, saved) == result


def test_failing_tests_are_counted_and_do_not_stop_the_measure(repo, tmp_path):
    result = snapshot(repo, date(2026, 11, 30), sys.executable, tmp_path / "saved")
    assert result.failed == 1
    assert result.coverage("accounts") == pytest.approx(4 / 6)


def test_clone_is_not_changed(repo, tmp_path):
    before = sorted(p.name for p in repo.iterdir())
    snapshot(repo, date(2026, 10, 31), sys.executable, tmp_path / "saved")
    assert sorted(p.name for p in repo.iterdir()) == before


def test_no_commit_before_the_period_ends(repo, tmp_path):
    assert snapshot(repo, date(2026, 9, 1), sys.executable, tmp_path / "saved") is None


def test_python_without_pytest_stops_with_a_message(repo, tmp_path):
    with pytest.raises(RuntimeError, match="EventHub tests did not run"):
        snapshot(repo, date(2026, 10, 31), "false", tmp_path / "saved")


def test_folder_that_is_not_a_repository_stops_with_a_message(tmp_path):
    with pytest.raises(RuntimeError, match="git"):
        last_commit(tmp_path, date(2026, 10, 31))


def test_clone_virtual_environment_is_preferred(tmp_path):
    assert default_python(tmp_path) == sys.executable
    python = tmp_path / ".venv" / "bin" / "python"
    python.parent.mkdir(parents=True)
    python.write_text("", encoding="utf-8")
    assert default_python(tmp_path) == str(python)


def test_one_snapshot_per_period_and_none_without_a_clone(repo, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # saved under data/cache/eventhub of this folder
    periods = [
        RolePeriod("D1", date(2026, 9, 29), date(2026, 11, 2), "rol_d1"),
        RolePeriod("D2", date(2026, 11, 3), date(2026, 11, 30), "rol_d2"),
    ]
    assert snapshots(None, periods) == {}
    found = snapshots(repo, periods, sys.executable)
    assert found["D1"].failed == 0
    assert found["D2"].failed == 1
