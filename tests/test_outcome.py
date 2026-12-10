"""Tests for the role outcome grade of the Product Owner and the Scrum Master.

REQ-8.11 to REQ-8.14 and REQ-8.16. Made-up teams, students and Taiga records only.
"""

from datetime import date

import pytest

from contribution_tool.matching import MatchResult
from contribution_tool.outcome import (
    METRICS,
    Metric,
    build_context,
    changes_of,
    daily_posts,
    data_notes,
    is_test_file,
    link_items,
    manual_test,
    period_outcome,
    score,
    tag_team,
    team_outcomes,
)
from contribution_tool.periods import RolePeriod
from contribution_tool.snapshot import Snapshot
from contribution_tool.students import Student

D1 = RolePeriod("D1", date(2026, 10, 5), date(2026, 10, 18), "rol_d1")  # Monday to Sunday


def match(name, role, team, account):
    student = Student(name, role, team=team)
    return MatchResult(student, frozenset({account}), frozenset({account}), ("username",))


MATCHES = [
    match("Test Öğrenci Bir", "PO", "events", "poa"),
    match("Test Öğrenci İki", "SM", "events", "sma"),
    match("Test Öğrenci Üç", "PO", "tickets", "pob"),
    match("Test Öğrenci Dört", "SM", "tickets", "smb"),
    match("Test Öğrenci Beş", "Back", "mobile", "dev"),
]


def story(id_, ref, tags="", owner="", epics="", created="2026-10-06", finish="", points=""):
    return {
        "id": id_,
        "ref": ref,
        "tags": tags,
        "owner": owner,
        "epics": epics,
        "created_date": f"{created}T09:00:00Z",
        "sprint_estimated_finish": finish,
        "total-points": points,
    }


def change(old, new, day, user="poa"):
    return {
        "user": {"username": user},
        "created_at": f"{day}T10:00:00Z",
        "values_diff": {"status": [old, new]},
        "comment": "",
    }


STORIES = [
    story("1", "1", "team-events", "poa", "Epic 1", finish="2026-10-11", points="3"),
    story("2", "2", "", "poa", "", created="2026-10-07", finish="2026-10-11"),  # writer's team
    story("3", "3", "team-tickets,ui", "pob", "Epic 2", finish="2026-10-11", points="5"),
    story("", "4", "team-tickets", "pob", "", created="2026-09-01"),  # no id: no history
    story("5", "5", "", "yabanci"),  # no team at all
]
STORY_HISTORIES = [
    [  # Taiga gives the newest entry first
        change("Ready for test", "Done", "2026-10-10"),
        change("In progress", "Ready for test", "2026-10-08", "dev"),
        change("Ready", "In progress", "2026-10-07", "dev"),
        change("New", "Ready", "2026-10-06"),
    ],
    [
        change("In progress", "Ready for test", "2026-10-12", "dev"),
        change("New", "In progress", "2026-10-08", "dev"),
        change("Ready for test", "Done", "2026-10-16", "sma"),
    ],
    [
        change("New", "Ready", "2026-10-06", "pob"),
        change("Ready", "In progress", "2026-10-07", "dev"),
        change("In progress", "Ready for test", "2026-10-08", "dev"),
        change("Ready for test", "Done", "2026-10-09", "pob"),
    ],
    [],
]
ISSUES = [
    story("11", "11", "team-events", "sma", created="2026-10-05"),
    story("12", "12", "", "pob", created="2026-10-06"),
    story("13", "13", "team-events", "sma", created="2026-10-15"),  # too late to wait 7 days
]
ISSUE_HISTORIES = [[change("New", "In progress", "2026-10-06", "dev")], [], []]


def post(login, day):
    return {"author": {"login": login}, "createdAt": f"{day}T12:00:00Z", "body": "1. ... 2. ..."}


DISCUSSIONS = [
    {
        "title": "Günlük — team-events",
        "category": {"name": "Günlük"},
        "comments": {
            "nodes": [
                {**post("poa", "2026-10-05"), "replies": {"nodes": [post("poa", "2026-10-06")]}},
                post("poa", "2026-10-12"),
                post("poa", "2026-10-13"),
                post("sma", "2026-10-06"),
                post("sma", "2026-10-07"),
                post("dev", "2026-10-07"),  # not a member of team-events
            ]
        },
    },
    {
        "title": "Günlük - team-tickets",
        "category": {"name": "Günlük"},
        "comments": {
            "nodes": [
                {**post("pob", "2026-10-06"), "replies": {"nodes": [post("pob", "2026-10-07")]}},
                post("smb", "2026-10-20"),  # after the period
            ]
        },
    },
    {"title": "team-events planı", "category": {"name": "Scrum of Scrums"}, "comments": {}},
]


@pytest.fixture
def context():
    return build_context(MATCHES, STORIES, STORY_HISTORIES, ISSUES, ISSUE_HISTORIES, DISCUSSIONS)


def values(context, role, team):
    owners = frozenset(
        a for m in MATCHES if m.student.team == team and m.student.role == "PO" for a in m.taiga
    )
    return {m.id: m.measure(context, team, D1, owners) for m in METRICS[role]}


# REQ-8.12 — Records are linked to teams


def test_team_comes_from_a_known_team_tag():
    teams = ["events", "tickets"]
    assert tag_team({"tags": "ui, team-Events"}, teams) == "events"
    assert tag_team({"tags": "team-marketing"}, teams) == ""
    assert tag_team({"tags": ""}, teams) == ""


def test_story_without_tag_belongs_to_the_writers_team(context):
    teams = {item.ref: (item.team, item.tagged) for item in context.stories}
    assert teams["1"] == ("events", True)
    assert teams["2"] == ("events", False)
    assert teams["5"] == ("", False)


def test_histories_are_matched_to_rows_with_an_id():
    rows = [{"id": "", "ref": "1"}, {"id": "7", "ref": "2"}]
    items = link_items(rows, [[change("New", "Done", "2026-10-06")]], [], {})
    assert items[0].changes == ()
    assert items[1].changes[0].new == "done"


def test_status_changes_are_sorted_and_other_entries_skipped():
    history = [
        change("Yapılıyor", "Testte", "2026-10-08"),
        {"user": None, "created_at": "2026-10-07T10:00:00Z", "values_diff": {}, "comment": "x"},
        change("Hazır", "Yapılıyor", "2026-10-07"),
        {"created_at": "", "values_diff": {"status": ["Yeni", "Hazır"]}},
    ]
    found = changes_of(history)
    assert [(c.old, c.new) for c in found] == [("hazir", "yapiliyor"), ("yapiliyor", "testte")]
    assert found[0].user == "poa"


def test_daily_posts_come_from_each_teams_thread():
    posts = daily_posts(DISCUSSIONS, ["events", "tickets", "mobile"])
    assert sorted(posts) == ["events", "tickets"]
    assert len(posts["events"]) == 7  # six comments and one reply
    assert (date(2026, 10, 7), "pob") in posts["tickets"]


# REQ-8.13 — Product Owner metrics


def test_product_owner_metrics(context):
    assert values(context, "Product Owner", "events") == {
        "po.accepted": 2.0,
        "po.accepted_by_po": 0.5,  # story 2 was moved to done by the Scrum Master
        "po.acceptance_wait": 3.0,  # 2 and 4 days
        "po.ready_first": 0.5,  # story 2 skipped Ready
        "po.transparency": 0.5,  # story 2 has no tag and no epic
        "po.bug_aging": 0.0,
    }
    assert values(context, "Product Owner", "tickets") == {
        "po.accepted": 1.0,
        "po.accepted_by_po": 1.0,
        "po.acceptance_wait": 1.0,
        "po.ready_first": 1.0,
        "po.transparency": 1.0,  # story 4 was written before the period
        "po.bug_aging": 1.0,  # issue 12 is still new
    }


def test_team_without_work_has_no_values_except_accepted(context):
    result = values(context, "Product Owner", "mobile")
    assert result["po.accepted"] == 0.0
    assert [v for k, v in result.items() if k != "po.accepted"] == [None] * 5


# REQ-8.13 — Scrum Master metrics


def test_scrum_master_metrics(context):
    assert values(context, "Scrum Master", "events") == {
        "sm.sprint_reliability": 0.5,  # story 2 was done after the sprint
        "sm.cycle_time": 5.5,  # 3 and 8 days
        "sm.points_entered": 0.5,
        "sm.daily_meeting": 0.75,  # 3 of 4 member-weeks with two posts
    }
    assert values(context, "Scrum Master", "tickets") == {
        "sm.sprint_reliability": 1.0,
        "sm.cycle_time": 2.0,
        "sm.points_entered": 1.0,
        "sm.daily_meeting": 0.25,
    }


def test_team_without_a_daily_thread_is_left_out_not_zero(context):
    assert values(context, "Scrum Master", "mobile")["sm.daily_meeting"] is None


def test_only_full_weeks_inside_the_period_count(context):
    short = RolePeriod("D1", date(2026, 10, 7), date(2026, 10, 18), "rol_d1")
    daily = next(m for m in METRICS["Scrum Master"] if m.id == "sm.daily_meeting")
    assert daily.measure(context, "events", short, frozenset()) == 0.5  # week of 12 Oct only
    one_day = RolePeriod("D1", date(2026, 10, 7), date(2026, 10, 7), "rol_d1")
    assert daily.measure(context, "events", one_day, frozenset()) is None


# REQ-8.14 — Scores against the median of the teams


@pytest.mark.parametrize(
    ("value", "middle", "higher", "factor", "expected"),
    [
        (2, 1, True, 1.0, 1.5),  # capped
        (0.5, 1, True, 1.0, 0.5),
        (1.2, 1, True, 1.2, 1.0),  # strict asks for more
        (2, 4, False, 1.0, 1.5),  # half the median time: capped
        (4, 2, False, 1.0, 0.5),
        (0, 2, False, 1.0, 1.5),  # nothing waited
        (2, 2, False, 1.25, 0.8),  # strict asks for less time
    ],
)
def test_score_against_the_median(value, middle, higher, factor, expected):
    assert score(value, middle, higher, factor) == pytest.approx(expected)


def test_missing_metrics_are_left_out_and_zero_medians_skipped():
    metrics = [
        Metric("a", "A", True, None),
        Metric("b", "B", False, None),
        Metric("c", "C", True, None),
    ]
    values = {
        "x": {"a": 1.0, "b": 2.0, "c": 0.0},
        "y": {"a": 3.0, "b": None, "c": 0.0},
        "z": {"a": None, "b": None, "c": 0.0},
    }
    results = {r.team: r for r in team_outcomes(metrics, values, "Product Owner", 1.0)}
    assert results["x"].scores == {"a": 0.5, "b": 1.0}  # c: median 0, skipped
    assert results["x"].grade == 75
    assert results["y"].grade == 100  # 1.5 capped to 100
    assert results["z"].grade is None


def test_outcome_grades_go_to_the_role_holders(context):
    outcome = period_outcome(context, D1, MATCHES, 1.0)
    # events PO: 1.5, 0.67, 0.67, 0.67, 0.67, 1.5 -> 94; tickets PO above the median -> 100
    assert outcome.students["Test Öğrenci Bir"] == 94
    assert outcome.students["Test Öğrenci Üç"] == 100
    # events SM: 0.67, 0.68, 0.67, 1.5 -> 88; tickets SM -> 100
    assert outcome.students["Test Öğrenci İki"] == 88
    assert outcome.students["Test Öğrenci Dört"] == 100
    assert "Test Öğrenci Beş" not in outcome.students  # mobile's Back: nothing measurable
    mobile = {t.role: t.grade for t in outcome.teams if t.team == "mobile"}
    assert mobile == {
        "Product Owner": 0,
        "Scrum Master": None,
        "Testçi": None,
        "Back": None,
        "Front": None,
    }


def test_unmatched_student_gets_no_outcome_grade(context):
    unmatched = MatchResult(
        Student("Test Öğrenci Altı", "PO", team="events"), frozenset(), frozenset(), ()
    )
    outcome = period_outcome(context, D1, [unmatched, *MATCHES[1:]], 1.0)
    assert "Test Öğrenci Altı" not in outcome.students


def test_without_a_team_column_there_is_no_outcome():
    plain = [MatchResult(Student("Test Öğrenci Bir", "PO"), frozenset({"a"}), frozenset(), ())]
    context = build_context(plain, STORIES, STORY_HISTORIES, ISSUES, ISSUE_HISTORIES, [])
    assert period_outcome(context, D1, plain, 1.0).students == {}
    assert data_notes(context, plain) == [
        ("Ekip", "öğrenci listesinde 'takim' sütunu yok: rol sonuç notu hesaplanmadı")
    ]


# REQ-8.16 — Data notes for the instructor


def test_data_notes_show_what_to_check(context):
    notes = dict(data_notes(context, [*MATCHES, match("Test Öğrenci Yedi", "Front", "", "x")]))
    assert notes["Ekipler"] == "events, mobile, tickets"
    assert notes["Ekibi olmayan öğrenci"] == "Test Öğrenci Yedi"
    assert notes["events: hikâye"] == "2, etiketsiz 1 (yazanın ekibinden)"
    assert notes["Ekipsiz hikâye"] == "#5"
    assert notes["Günlük başlığı olmayan ekip"] == "mobile (ölçüt dışarıda)"
    assert notes["Durum 'ready for test'"].endswith("grup: testte")
    assert "Ekipsiz hata kaydı" not in notes


def test_unknown_status_names_are_shown():
    history = [[change("Backlog", "Doing", "2026-10-06")]]
    context = build_context(MATCHES, STORIES[:1], history, [], [], [])
    notes = dict(data_notes(context, MATCHES))
    assert notes["Durum 'doing'"] == "1 geçiş, grup: tanınmadı"


def test_archived_status_is_recognised_and_left_out_of_sprint_metrics(context):
    archived = story("6", "6", "team-events", "poa", finish="2026-10-11", points="8")
    archived["status"] = "Archived"
    history = [[change("New", "Archived", "2026-10-09")]]
    with_archived = build_context(
        MATCHES, [*STORIES, archived], [*STORY_HISTORIES, *history], ISSUES, ISSUE_HISTORIES, []
    )
    for metric in ("sm.sprint_reliability", "sm.points_entered"):
        assert values(with_archived, "Scrum Master", "events")[metric] == 0.5  # as without it
    notes = dict(data_notes(with_archived, MATCHES))
    assert notes["Durum 'archived'"] == "1 geçiş, grup: arşiv (sprint ölçütlerine girmez)"


# REQ-8.12, REQ-8.13 — Pull requests, testers and developers


def pull(
    number, title, author="dev", body="", files=(), created="2026-10-07", merged=None, branch=""
):
    return {
        "number": number,
        "title": title,
        "headRefName": branch,
        "body": body,
        "author": {"login": author},
        "createdAt": f"{created}T10:00:00Z",
        "mergedAt": f"{merged}T10:00:00Z" if merged else None,
        "files": {"nodes": [{"path": path} for path in files]},
    }


MANUAL_BODY = """## Related work item (Taiga)
TG-2

## How was it tested?
<!-- Hangi testleri eklediniz? Elle test, cihaz, geçti gibi kelimeler burada sayılmaz -->
- Manuel test: Android telefonda giriş ekranı denendi, beklenen mesaj göründü, geçti.

## AI usage
Başarılı bir şekilde kullanıldı.
"""

PULLS = [
    pull(
        1,
        "feat(events): add form (TG-1)",
        files=["app/events/routes.py", "tests/unit/test_events.py"],
        merged="2026-10-09",
    ),
    pull(
        2,
        "feat(events): add list",
        branch="feature/tg-2-list",
        body=MANUAL_BODY,
        merged="2026-10-15",
    ),
    pull(
        3,
        "feat(tickets): seats (TG-3)",
        files=["app/tickets/services.py"],
        created="2026-10-05",
        merged="2026-10-08",
    ),
    pull(4, "docs: readme", author="pob", files=["README.md"]),  # no TG number: the author's team
    pull(5, "chore: ci", author="hoca"),  # no team at all
]


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (MANUAL_BODY, True),
        ("## How was it tested?\n- Unit tests: test_events.py geçti\n", False),  # not manual
        ("## How was it tested?\n- Elle denendi\n", False),  # no result
        ("Elle test edildi, geçti.\n", False),  # no test section
        ("<!-- ## How was it tested? manuel geçti -->", False),  # template comment only
        ("### Nasıl test edildi / How was it tested\nKeşif testi yapıldı ✅", True),
    ],
)
def test_manual_test_needs_the_test_section_and_a_result(body, expected):
    assert manual_test(body) is expected


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("tests/unit/test_a.py", True),
        ("mobile_client/models/test_models.py", True),
        ("app/api/tests/helpers.py", True),
        ("app/events/routes.py", False),
        ("docs/testing.md", False),
    ],
)
def test_test_files(path, expected):
    assert is_test_file(path) is expected


@pytest.fixture
def full_context():
    snapshot = Snapshot(
        commit="abc12345",
        files={"app/events/a.py": (9, 10), "app/tickets/b.py": (3, 10)},
        failed=2,
        owners=[("/app/events/", "events"), ("/app/tickets/", "tickets")],
        rules={"events": ["BR-2.1", "BR-2.2"], "tickets": ["BR-3.1"]},
        mentioned=["BR-2.1", "BR-3.1"],
    )
    histories = [list(h) for h in STORY_HISTORIES]
    histories[0].append(change("Ready for test", "In progress", "2026-10-09", "dev"))  # back
    return build_context(
        MATCHES, STORIES, histories, ISSUES, ISSUE_HISTORIES, DISCUSSIONS, PULLS, {"D1": snapshot}
    )


def test_pull_requests_are_linked_by_tg_number_else_by_author(full_context):
    teams = {p.number: (p.team, p.refs) for p in full_context.pulls}
    assert teams == {
        1: ("events", ("1",)),
        2: ("events", ("2",)),  # from the branch name
        3: ("tickets", ("3",)),
        4: ("tickets", ()),
        5: ("", ()),
    }


def test_tester_metrics(full_context):
    assert values(full_context, "Testçi", "events") == {
        "test.stories": 1.0,  # story 1 with test files, story 2 tested by hand
        "test.rules": 0.5,
    }
    assert values(full_context, "Testçi", "tickets") == {"test.stories": 0.0, "test.rules": 1.0}
    assert values(full_context, "Testçi", "mobile") == {"test.stories": None, "test.rules": None}


def test_developer_metrics(full_context):
    assert values(full_context, "Back", "events") == {
        "dev.coverage": 0.9,
        "dev.with_pull": 1.0,
        "dev.rework": 0.5,  # story 1 came back from testing
        "dev.pull_days": 5.0,  # 2 and 8 days
    }
    assert values(full_context, "Front", "tickets") == {
        "dev.coverage": 0.3,
        "dev.with_pull": 1.0,
        "dev.rework": 0.0,
        "dev.pull_days": 3.0,
    }


def test_coverage_metrics_are_left_out_without_a_clone(context):
    assert values(context, "Back", "events")["dev.coverage"] is None
    assert values(context, "Testçi", "events")["test.rules"] is None


def test_data_notes_name_the_commit_and_the_pulls_without_a_team(context, full_context):
    notes = dict(data_notes(full_context, MATCHES))
    assert notes["EventHub D1"] == "commit abc12345, başarısız test 2"
    assert notes["Ekipsiz PR"] == "#5"
    assert "EventHub kopyası" not in notes
    without = dict(data_notes(context, MATCHES))
    assert without["EventHub kopyası"].startswith("verilmedi")


def test_period_without_a_commit_is_noted():
    context = build_context(MATCHES, [], [], [], [], [], [], {"D1": None})
    assert (
        dict(data_notes(context, MATCHES))["EventHub D1"] == "dönem sonuna kadar main'de commit yok"
    )
