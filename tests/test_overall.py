"""Tests for the overall project grade across role periods (REQ-8.2, REQ-8.6 to REQ-8.9).

GitHub and the local models are replaced by fake functions; no test connects anywhere.
"""

import json
from collections import Counter
from datetime import date

import pytest
from openpyxl import load_workbook

from contribution_tool import cli, review_cli
from contribution_tool.adjustments import Adjustment
from contribution_tool.cards import Card, CardItem
from contribution_tool.excel import write_overall_excel
from contribution_tool.github import GitHubData
from contribution_tool.outcome import METRICS
from contribution_tool.overall import PeriodResult, combine, format_overall, period_grade
from contribution_tool.periods import RolePeriod
from contribution_tool.policy import POLICIES
from contribution_tool.report import Report, StudentResult, build_report
from contribution_tool.review.assess import MET, NOT_APPLICABLE, NOT_MET
from contribution_tool.review.quality import QualityResult
from contribution_tool.students import Student
from contribution_tool.taiga import TaigaData

D1 = RolePeriod("D1", date(2026, 9, 29), date(2026, 11, 2), "rol_d1")
D2 = RolePeriod("D2", date(2026, 11, 3), date(2026, 11, 30), "rol_d2")


def result(name, role, grade):
    return StudentResult(
        name=name,
        role=role,
        accounts=() if grade is None else ("hesap",),
        methods=(),
        counts={},
        score=0.0,
        grade=grade,
    )


def quality(grade):
    """A qualitative result with the given grade; the counts do not matter here."""
    return QualityResult(contributions=2, met=3, answered=4, uncertain=0, grade=grade)


def period(role_period, students, warnings=(), unlinked=()):
    """students: (name, role, quantitative grade, qualitative grade)"""
    report = Report(
        students=[result(name, role, grade) for name, role, grade, _ in students],
        targets={},
        unlinked=list(unlinked),
        warnings=list(warnings),
    )
    qualities = {name: quality(q) for name, _, _, q in students}
    return PeriodResult(role_period, report, qualities)


PERIODS = [
    period(
        D1,
        [
            ("Test Öğrenci Bir", "Front", 90, 90),
            ("Test Öğrenci İki", "Back", 45, 45),
            ("Test Öğrenci Üç", "Diğer", None, None),
        ],
        warnings=["Test Öğrenci İki: no Taiga account found, the grade may be incomplete"],
        unlinked=["yabanci"],
    ),
    period(
        D2,
        [
            ("Test Öğrenci Bir", "Testçi", 81, 81),
            ("Test Öğrenci İki", "Product Owner", 100, 100),
            ("Test Öğrenci Üç", "Diğer", None, None),
        ],
    ),
]


def rows_by_name(overall):
    return {row.name: row for row in overall.rows}


# REQ-8.7 — The period grade weighs both grades; the project grade combines the periods


@pytest.mark.parametrize(
    ("policy", "quantity", "quality_grade", "expected"),
    [
        ("fair", 67, 80, 72),  # 40.2 + 32
        ("strict", 56, 67, 62),  # 28 + 33.5 = 61.5, rounded half up
        ("lenient", 83, 100, 88),  # 58.1 + 30
        ("fair", 90, None, 54),  # no qualitative grade counts as 0
    ],
)
def test_period_grade_weighs_both_grades(policy, quantity, quality_grade, expected):
    student = result("Test Öğrenci Bir", "Back", quantity)
    assert period_grade(student, quality(quality_grade), POLICIES[policy]) == expected


def test_period_grade_of_an_unmatched_or_missing_student_is_none():
    assert period_grade(result("Test Öğrenci Üç", "Back", None), None, POLICIES["fair"]) is None
    assert period_grade(None, None, POLICIES["fair"]) is None


def test_each_student_gets_period_grades_and_a_project_grade():
    rows = rows_by_name(combine(PERIODS))
    assert rows["Test Öğrenci Bir"].roles == ("Front", "Testçi")
    assert rows["Test Öğrenci Bir"].grades == (90, 81)
    assert rows["Test Öğrenci Bir"].final == 86
    assert rows["Test Öğrenci İki"].final == 73


def test_rows_keep_the_order_of_the_student_list():
    names = [row.name for row in combine(PERIODS).rows]
    assert names == ["Test Öğrenci Bir", "Test Öğrenci İki", "Test Öğrenci Üç"]


def test_unmatched_student_has_no_project_grade():
    row = rows_by_name(combine(PERIODS))["Test Öğrenci Üç"]
    assert row.unmatched
    assert row.final is None


def test_adjustment_applies_to_the_project_grade_and_stays_within_0_and_100():
    adjustments = [
        Adjustment("Test Öğrenci Bir", 20, "Sunum"),
        Adjustment("test öğrenci iki", -80, "Kopya"),
    ]
    rows = rows_by_name(combine(PERIODS, adjustments))
    assert rows["Test Öğrenci Bir"].calculated == 86
    assert rows["Test Öğrenci Bir"].final == 100
    assert rows["Test Öğrenci Bir"].reasons == ("+20: Sunum",)
    assert rows["Test Öğrenci İki"].final == 0


def test_adjustment_for_an_unknown_student_stops_the_tool():
    with pytest.raises(ValueError, match="not in the list"):
        combine(PERIODS, [Adjustment("Test Öğrenci Dört", 5, "Kanaat")])


def test_student_with_a_warning_in_any_period_is_marked():
    rows = rows_by_name(combine(PERIODS))
    assert rows["Test Öğrenci İki"].warned
    assert not rows["Test Öğrenci Bir"].warned


def test_no_period_is_refused():
    with pytest.raises(ValueError, match="At least one"):
        combine([])


def test_terminal_summary_shows_every_period():
    text = format_overall(combine(PERIODS, [Adjustment("Test Öğrenci Bir", 5, "Sunum")]))
    lines = text.splitlines()
    assert lines[0].split() == ["Student", "D1", "D2", "Calc", "Adj", "Final"]
    assert lines[1].split()[-5:] == ["90", "81", "86", "+5", "91"]
    assert "UNMATCHED" in lines[3]
    assert "Policy: fair. Dönem notu = nicel %60 + nitel %40;" in text
    assert "with warnings (see the Excel file): Test Öğrenci İki" in text


def test_lenient_policy_gives_the_best_period_more_weight():
    rows = rows_by_name(combine(PERIODS, policy=POLICIES["lenient"]))
    assert rows["Test Öğrenci İki"].grades == (45, 100)
    assert rows["Test Öğrenci İki"].final == 78  # 0.6 x 100 + 0.4 x 45


# REQ-8.2 — A student without work in one period gets 0 there, not "not matched"


def github_data(counts):
    data = GitHubData()
    for login, values in counts.items():
        data.counts[login] = Counter(values)
    return data


def test_whole_term_data_links_a_student_without_work_in_the_period():
    students = [
        Student("Test Öğrenci Bir", "Back", usernames=("ogrencibir",)),
        Student("Test Öğrenci İki", "Back", usernames=("ogrenciiki",)),
    ]
    period_data = github_data({"ogrencibir": {"pr_merged": 2}})
    term_data = github_data({"ogrencibir": {"pr_merged": 3}, "ogrenciiki": {"pr_merged": 1}})

    alone = build_report(students, period_data, TaigaData())
    linked = build_report(students, period_data, TaigaData(), match_with=(term_data, TaigaData()))

    assert alone.students[1].grade is None
    assert linked.students[1].grade == 0
    assert linked.students[0].counts == {"pr_merged": 2}  # counts still come from the period


# REQ-8.9 — The overall sheet comes first; the details follow on other sheets


def test_workbook_starts_with_the_overall_sheet(tmp_path):
    overall = combine(PERIODS, [Adjustment("Test Öğrenci Bir", 5, "Sunum")])
    book = load_workbook(write_overall_excel(overall, tmp_path / "out" / "notlar.xlsx"))
    assert book.sheetnames == [
        "Genel",
        "D1 nicel",
        "D1 rehber",
        "D1 nitel",
        "D2 nicel",
        "D2 rehber",
        "D2 nitel",
        "Uyarılar",
        "Bağlanmayan hesaplar",
        "Düzeltmeler",
        "Ayarlar",
    ]
    sheet = book["Genel"]
    header = [cell.value for cell in sheet[4]]
    assert header == [
        "Öğrenci",
        "Roller",
        "D1",
        "D2",
        "Hesaplanan",
        "Düzeltme",
        "Proje notu",
        "Not",
    ]
    rows = [list(row) for row in sheet.iter_rows(min_row=5, values_only=True)]
    assert rows[0] == ["Test Öğrenci Bir", "Front → Testçi", 90, 81, 86, 5, 91, None]
    assert rows[1][-1] == "bkz. Uyarılar"
    assert rows[2][-2:] == ["UNMATCHED", "eşleşmedi"]


def test_detail_sheets_name_the_period_of_each_line(tmp_path):
    overall = combine(PERIODS, method="m (uyuşma %85); oylama yok")
    book = load_workbook(write_overall_excel(overall, tmp_path / "notlar.xlsx"))
    assert book["D2 nicel"]["A1"].value == "D2 · 2026-11-03 – 2026-11-30 · rol_d2"
    quality_rows = list(book["D1 nitel"].iter_rows(min_row=4, values_only=True))
    assert quality_rows[0] == ("Test Öğrenci Bir", "Front", 90, 0.75, 90, None, 90, 2, 3, 4, 0)
    assert quality_rows[2][2] == "UNMATCHED"
    warnings = list(book["Uyarılar"].iter_rows(min_row=2, values_only=True))
    assert warnings == [("D1", PERIODS[0].report.warnings[0])]
    assert list(book["Bağlanmayan hesaplar"].iter_rows(min_row=2, values_only=True)) == [
        ("D1", "yabanci")
    ]
    settings = dict(book["Ayarlar"].iter_rows(min_row=2, values_only=True))
    assert settings["Dönem D1"] == "2026-09-29 – 2026-11-02, rol_d1"
    assert settings["Politika"] == "fair"
    assert settings["Belirsiz maddeler"] == "orana girmez"
    assert settings["Nitel değerlendirme"] == "m (uyuşma %85); oylama yok"


# REQ-8.1, REQ-8.2 — The grade command reads the periods and grades each one


STUDENTS = (
    "ad_soyad,rol_d1,rol_d2,github\n"
    "Test Öğrenci Bir,Back,Front,ogrencibir\n"
    "Test Öğrenci İki,Back,Front,ogrenciiki\n"
)
PERIODS_TOML = """
[[period]]
name = "D1"
start = 2026-09-29
end = 2026-11-02
role_column = "rol_d1"

[[period]]
name = "D2"
start = 2026-11-03
end = 2026-11-30
role_column = "rol_d2"
"""


CARDS = {
    "pull_request": Card(
        kind="pull_request",
        title="Pull request",
        items=(
            CardItem("pr.tg", "TG numarası var mı?", "kaynak", "Başlığa TG-42 yazın."),
            CardItem("pr.why", "Neden yapıldığı yazılmış mı?", "kaynak", "Nedenini yazın."),
            CardItem(
                "pr.tests",
                "Test sonucu var mı? (Test yoksa uygulanamaz.)",
                "kaynak",
                "Test çıktısını ekleyin.",
                not_applicable=True,
            ),
        ),
        fingerprint="card123",
    ),
    "discussion_post": Card(
        kind="discussion_post",
        title="Günlük yazısı",
        items=(CardItem("pr.tg", "Yapılan iş yazılmış mı?", "kaynak", "Ne yaptığını yaz."),),
        fingerprint="card456",
    ),
}
REASON = "GEREKCE-VAR"  # the fake model says pr.why is met only when this is in the text


def fake_ollama(model):
    def ask(system, prompt, schema):
        why = MET if REASON in prompt else NOT_MET
        return {
            "pr.tg": {"answer": MET, "note": "var"},
            "pr.why": {"answer": why, "note": "neden"},
            "pr.tests": {"answer": NOT_APPLICABLE, "note": "test yok"},
            "suspicious": False,
        }

    return ask


def pull_request(number, login, day, reason=True):
    return {
        "number": number,
        "title": f"TG-{number}",
        "body": f"Açıklama {REASON}" if reason else "Açıklama",
        "url": f"https://example.org/pull/{number}",
        "author": {"login": login},
        "createdAt": f"{day}T10:00:00Z",
        "mergedAt": f"{day}T12:00:00Z",
        "reviews": {"nodes": []},
        "commits": {"nodes": []},
    }


def save_calibration(folder, models):
    path = folder / "data" / "calibration" / "results.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"threshold": 0.8, "models": models}), encoding="utf-8")


@pytest.fixture
def grade_files(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)  # answers are saved in data/cache of this folder
    pulls = [
        pull_request(1, "ogrencibir", "2026-10-01"),
        pull_request(2, "ogrencibir", "2026-10-02", reason=False),
        pull_request(3, "ogrenciiki", "2026-10-03", reason=False),  # İki works only in D1
        pull_request(4, "ogrencibir", "2026-11-10"),
    ]
    downloads = []
    monkeypatch.setattr(cli, "get_token", lambda: "test-token")
    monkeypatch.setattr(cli, "fetch_pull_requests", lambda repo, send: downloads.append(1) or pulls)
    monkeypatch.setattr(cli, "fetch_discussions", lambda repo, send: [])
    monkeypatch.setattr(review_cli, "ollama", fake_ollama)
    monkeypatch.setattr(review_cli, "load_cards", lambda: CARDS)
    save_calibration(tmp_path, {"m": {"rate": 0.85, "passed": True}})
    students = tmp_path / "ogrenciler.csv"
    students.write_text(STUDENTS, encoding="utf-8")
    periods = tmp_path / "periods.toml"
    periods.write_text(PERIODS_TOML, encoding="utf-8")
    return students, periods, downloads


def run_grade(grade_files, tmp_path, *extra):
    students, periods, _ = grade_files
    excel = tmp_path / "notlar.xlsx"
    argv = ["grade", "--students", str(students), "--periods", str(periods)]
    return review_cli.main([*argv, "--excel", str(excel), *extra]), excel


def overall_rows(excel):
    return list(load_workbook(excel)["Genel"].iter_rows(min_row=5, values_only=True))


def test_grade_command_grades_each_period_and_downloads_once(grade_files, tmp_path, capsys):
    code, excel = run_grade(grade_files, tmp_path)
    assert code == 0
    assert len(grade_files[2]) == 1
    rows = overall_rows(excel)
    # D1: Bir quantitative 100, qualitative 3/4 vs median 0.625 -> 100
    #     İki quantitative 4/6 -> 67, qualitative 0.5/0.625 -> 80; 0.6 x 67 + 0.4 x 80 = 72
    # D2: Bir 100; İki has no work: 0
    assert rows[0][:7] == ("Test Öğrenci Bir", "Back → Front", 100, 100, 100, None, 100)
    assert rows[1][:7] == ("Test Öğrenci İki", "Back → Front", 72, 0, 36, None, 36)
    output = capsys.readouterr().out
    assert "Qualitative answers: m (uyuşma %85); oylama yok" in output


@pytest.mark.parametrize(("policy", "final"), [("strict", 31), ("fair", 36), ("lenient", 53)])
def test_policy_changes_the_grade(grade_files, tmp_path, policy, final):
    # strict: D1 0.5 x 56 + 0.5 x 67 = 62, project (62 + 0) / 2 = 31
    # lenient: D1 0.7 x 83 + 0.3 x 100 = 88, project 0.6 x 88 + 0.4 x 0 = 53
    code, excel = run_grade(grade_files, tmp_path, "--policy", policy)
    assert code == 0
    assert overall_rows(excel)[1][6] == final


def test_saved_answers_are_reused(grade_files, tmp_path, monkeypatch):
    run_grade(grade_files, tmp_path)

    def must_not_ask(model):
        def ask(system, prompt, schema):
            raise AssertionError("every answer is saved")

        return ask

    monkeypatch.setattr(review_cli, "ollama", must_not_ask)
    code, excel = run_grade(grade_files, tmp_path)
    assert code == 0
    assert overall_rows(excel)[1][6] == 36


def test_grade_command_can_grade_one_period(grade_files, tmp_path):
    code, excel = run_grade(grade_files, tmp_path, "--period", "d2")
    assert code == 0
    book = load_workbook(excel)
    assert "D1 nicel" not in book.sheetnames
    rows = list(book["Genel"].iter_rows(min_row=5, values_only=True))
    assert rows[1][:3] == ("Test Öğrenci İki", "Front", 0)  # matched through D1, not UNMATCHED


def test_unknown_period_stops_before_downloading(grade_files, tmp_path, capsys):
    code, _ = run_grade(grade_files, tmp_path, "--period", "D3")
    assert code == 1
    assert "Period 'D3' is not in the periods file" in capsys.readouterr().err
    assert grade_files[2] == []


def test_missing_role_column_stops_before_downloading(grade_files, tmp_path, capsys):
    students, _, downloads = grade_files
    students.write_text("ad_soyad,rol_d1,github\nTest Öğrenci Bir,Back,ogrencibir\n")
    code, _ = run_grade(grade_files, tmp_path)
    assert code == 1
    assert "Role column 'rol_d2' not found" in capsys.readouterr().err
    assert downloads == []


def test_no_calibrated_model_stops_before_downloading(grade_files, tmp_path, capsys):
    save_calibration(tmp_path, {"m": {"rate": 0.7, "passed": False}})
    code, _ = run_grade(grade_files, tmp_path)
    assert code == 1
    assert "REQ-8.8" in capsys.readouterr().err
    assert grade_files[2] == []


def test_grade_command_reads_adjustments(grade_files, tmp_path):
    adjustments = tmp_path / "duzeltmeler.csv"
    adjustments.write_text("ad_soyad,puan,gerekce\nTest Öğrenci İki,10,Sunum\n", encoding="utf-8")
    code, excel = run_grade(grade_files, tmp_path, "--adjustments", str(adjustments))
    assert code == 0
    assert overall_rows(excel)[1][5:7] == (10, 46)


def test_grade_command_has_no_start_or_end_option(capsys):
    with pytest.raises(SystemExit):
        review_cli.parse_args(["grade", "--students", "x.csv", "--start", "2026-10-01"])
    assert "unrecognized arguments: --start" in capsys.readouterr().err


def test_unknown_policy_is_refused(capsys):
    with pytest.raises(SystemExit):
        review_cli.parse_args(["grade", "--students", "x.csv", "--policy", "kind"])
    assert "invalid choice: 'kind'" in capsys.readouterr().err


# REQ-8.13, REQ-8.16 — With a team column the grade command adds the outcome grades


def test_grade_command_adds_outcome_grades_with_a_team_column(grade_files, tmp_path, monkeypatch):
    students, _, _ = grade_files
    students.write_text(
        "ad_soyad,rol_d1,rol_d2,takim,github\n"
        "Test Öğrenci Bir,SM,Back,events,ogrencibir\n"
        "Test Öğrenci İki,SM,Back,tickets,ogrenciiki\n",
        encoding="utf-8",
    )
    thread = {
        "id": "D_1",
        "title": "Günlük — team-events",
        "url": "https://example.org/d/2",
        "createdAt": "2026-10-01T10:00:00Z",
        "author": {"login": "hoca"},
        "category": {"name": "Günlük"},
        "comments": {
            "pageInfo": {"hasNextPage": False},
            "nodes": [
                {
                    "createdAt": f"2026-10-{day:02d}T10:00:00Z",
                    "body": "Bugün testleri yazdım.",
                    "url": "https://example.org/d/2#c",
                    "author": {"login": "ogrencibir"},
                    "replies": {"nodes": []},
                }
                for day in (5, 6, 12, 13)
            ],
        },
    }
    monkeypatch.setattr(cli, "fetch_discussions", lambda repo, send: [thread])
    code, excel = run_grade(grade_files, tmp_path, "--period", "D1")
    assert code == 0
    book = load_workbook(excel)
    assert "D1 sonuç" in book.sheetnames
    notes = dict(book["Ekip verisi"].iter_rows(min_row=2, values_only=True))
    assert notes["Ekipler"] == "events, tickets"
    assert notes["Günlük başlığı olmayan ekip"] == "tickets (ölçüt dışarıda)"
    rows = book["D1 sonuç"].iter_rows(min_row=4, values_only=True)
    # the grade follows the value and score columns of the role's metrics
    grades = {
        (row[0], row[1]): row[2 + 2 * len(METRICS[row[0]])] for row in rows if row[0] in METRICS
    }
    # without Taiga only the daily meeting can be measured: events has a thread, tickets not
    assert {
        key: grade for key, grade in grades.items() if key[0] in ("Product Owner", "Scrum Master")
    } == {
        ("Product Owner", "events"): None,
        ("Product Owner", "tickets"): None,
        ("Scrum Master", "events"): 100,
        ("Scrum Master", "tickets"): None,
    }
    quality = list(book["D1 nitel"].iter_rows(min_row=4, values_only=True))
    assert quality[0][5] == 100  # the outcome grade of Test Öğrenci Bir (SM, events)


# REQ-8.10 — Each student's report gets the project grade section


def test_grade_command_writes_reports_with_the_grade(grade_files, tmp_path):
    reports = tmp_path / "raporlar"
    extra = ["--reports", str(reports), "--appeal-until", "2026-12-17"]
    code, _ = run_grade(grade_files, tmp_path, *extra)
    assert code == 0
    second = (reports / "test-ogrenci-iki.md").read_text(encoding="utf-8")
    assert "## Proje notu: 36 (ön değerlendirme)" in second
    assert "| D1 | Back | 67 | 80 | - | 72 |" in second
    assert "17 Aralık 2026" in second
    assert "Test Öğrenci Bir" not in second
    assert (reports / "test-ogrenci-bir.md").exists()
    assert (reports / "_ogretim-uyesi-ozet.md").exists()


def test_appeal_date_must_be_a_date(capsys):
    with pytest.raises(SystemExit):
        review_cli.parse_args(["grade", "--students", "x.csv", "--appeal-until", "17 Aralık"])
    assert "--appeal-until" in capsys.readouterr().err
