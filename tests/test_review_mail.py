"""Tests for e-mailing the reports (REQ-7.12).

The mail server is a fake; no test sends a real e-mail. Addresses are example.org.
"""

import pytest

from contribution_tool import review_cli
from contribution_tool.review import mail as mail_module
from contribution_tool.review.mail import (
    MailConfig,
    already_sent,
    build_message,
    load_mail_config,
    plan_mail,
    send_all,
)
from contribution_tool.students import Student

CONFIG = MailConfig("smtp.example.org", 587, "hoca", "hoca@example.org")


class FakeServer:
    """Records what would have been sent."""

    def __init__(self):
        self.messages = []
        self.logins = []
        self.tls = False

    def __call__(self, host, port):
        self.address = (host, port)
        return self

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context):
        self.tls = True

    def login(self, username, password):
        self.logins.append((username, password))

    def send_message(self, message):
        self.messages.append(message)


@pytest.fixture
def reports(tmp_path):
    folder = tmp_path / "reports"
    folder.mkdir()
    (folder / "test-ogrenci-bir.md").write_text("# Rapor Bir\n", encoding="utf-8")
    (folder / "test-ogrenci-iki.md").write_text("# Rapor İki\n", encoding="utf-8")
    return folder


STUDENTS = [
    Student("Test Öğrenci Bir", emails=("bir@example.org", "bir@example.com")),
    Student("Test Öğrenci İki", emails=("iki@example.org",)),
    Student("Test Öğrenci Üç", emails=("uc@example.org",)),  # no report
    Student("Test Öğrenci Bir Dört"),  # no e-mail, no report
]


def send(plan, server, log, **options):
    return send_all(plan, CONFIG, "parola", log, connect=server, sleep=lambda s: None, **options)


# Who gets what


def test_each_student_gets_their_own_file_at_their_own_address(reports):
    plan, problems = plan_mail(STUDENTS, reports)
    assert [(o.name, o.to, o.path.name) for o in plan] == [
        ("Test Öğrenci Bir", "bir@example.org", "test-ogrenci-bir.md"),
        ("Test Öğrenci İki", "iki@example.org", "test-ogrenci-iki.md"),
    ]
    assert problems == ["Test Öğrenci Üç: no report", "Test Öğrenci Bir Dört: no report"]


def test_domain_picks_the_school_address(reports):
    plan, problems = plan_mail(STUDENTS[:2], reports, domain="example.com")
    assert [(o.name, o.to) for o in plan] == [("Test Öğrenci Bir", "bir@example.com")]
    assert problems == ["Test Öğrenci İki: no e-mail address at example.com"]


def test_message_holds_the_report_as_text_and_attachment(reports):
    plan, _ = plan_mail(STUDENTS[:1], reports)
    message = build_message(plan[0], CONFIG)
    assert message["To"] == "bir@example.org"
    assert message["From"] == "hoca@example.org"
    body = message.get_body(("plain",)).get_content()
    assert "yalnızca sana gönderildi" in body and "# Rapor Bir" in body
    (attachment,) = message.iter_attachments()
    assert attachment.get_filename() == "test-ogrenci-bir.md"


def test_html_version_is_for_mail_programs_without_markdown(reports):
    (reports / "test-ogrenci-bir.md").write_text(
        "# Rapor Bir\n\n- **Öneri:** [PR <b>#1</b>](https://example.org/pull/1)\n\n"
        "| Madde | D1 |\n|---|---|\n| TG | 1/1 |\n",
        encoding="utf-8",
    )
    plan, _ = plan_mail(STUDENTS[:1], reports)
    html_part = build_message(plan[0], CONFIG).get_body(("html",)).get_content()
    assert "<h1>Rapor Bir</h1>" in html_part
    assert "<strong>Öneri:</strong>" in html_part
    assert '<a href="https://example.org/pull/1">' in html_part
    assert "<table>" in html_part
    assert "&lt;b&gt;#1&lt;/b&gt;" in html_part  # HTML from a student's title is not run


# Sending


def test_reports_are_sent_over_tls_and_logged(reports):
    server = FakeServer()
    plan, _ = plan_mail(STUDENTS, reports)
    sent, skipped = send(plan, server, reports / "_log.csv")
    assert server.tls and server.logins == [("hoca", "parola")]
    assert [m["To"] for m in server.messages] == ["bir@example.org", "iki@example.org"]
    assert len(sent) == 2 and skipped == []
    assert len(already_sent(reports / "_log.csv")) == 2


def test_unchanged_report_is_not_sent_again_but_a_changed_one_is(reports):
    plan, _ = plan_mail(STUDENTS, reports)
    send(plan, FakeServer(), reports / "_log.csv")
    (reports / "test-ogrenci-iki.md").write_text("# Rapor İki, güncel\n", encoding="utf-8")
    server = FakeServer()
    sent, skipped = send(plan_mail(STUDENTS, reports)[0], server, reports / "_log.csv")
    assert [m["To"] for m in server.messages] == ["iki@example.org"]
    assert [o.name for o in skipped] == ["Test Öğrenci Bir"]


def test_test_address_gets_the_mail_and_nothing_is_logged(reports):
    server = FakeServer()
    plan, _ = plan_mail(STUDENTS[:1], reports)
    send(plan, server, reports / "_log.csv", test_to="hoca@example.org")
    assert [m["To"] for m in server.messages] == ["hoca@example.org"]
    assert not (reports / "_log.csv").exists()


# Settings


def test_missing_settings_file_explains_what_to_write(tmp_path):
    with pytest.raises(ValueError, match="host = "):
        load_mail_config(tmp_path / "smtp.toml")


def test_settings_are_read_with_defaults(tmp_path):
    path = tmp_path / "smtp.toml"
    path.write_text(
        'host = "smtp.example.org"\nusername = "hoca"\nsender = "hoca@example.org"\n',
        encoding="utf-8",
    )
    config = load_mail_config(path)
    assert (config.port, config.subject) == (587, "EventHub katkı geri bildirimin")


# The command


@pytest.fixture
def command(reports, tmp_path, monkeypatch):
    (tmp_path / "ogrenciler.csv").write_text(
        "ad_soyad,eposta\nTest Öğrenci Bir,bir@example.org\nTest Öğrenci İki,iki@example.org\n",
        encoding="utf-8",
    )
    server = FakeServer()
    config = tmp_path / "smtp.toml"
    config.write_text(
        'host = "smtp.example.org"\nusername = "hoca"\nsender = "hoca@example.org"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(review_cli, "mail_config_file", lambda: config)
    monkeypatch.setattr(review_cli.getpass, "getpass", lambda prompt: "parola")
    monkeypatch.setattr(mail_module.smtplib, "SMTP", server)
    monkeypatch.setattr(mail_module.time, "sleep", lambda seconds: None)
    base = ["send", "--students", str(tmp_path / "ogrenciler.csv"), "--reports", str(reports)]
    return base, server


def test_without_send_nothing_is_sent(command, capsys):
    base, server = command
    assert review_cli.main(base) == 0
    assert server.messages == []
    assert "Nothing sent: add --send" in capsys.readouterr().err


def test_send_sends_every_report(command, capsys):
    base, server = command
    assert review_cli.main([*base, "--send"]) == 0
    assert len(server.messages) == 2
    assert "Sent 2;" in capsys.readouterr().err


def test_test_to_sends_only_one_report_to_the_instructor(command):
    base, server = command
    assert review_cli.main([*base, "--test-to", "hoca@example.org"]) == 0
    assert [m["To"] for m in server.messages] == ["hoca@example.org"]


def test_only_limits_to_named_students(command):
    base, server = command
    assert review_cli.main([*base, "--only", "test öğrenci iki", "--send"]) == 0
    assert [m["To"] for m in server.messages] == ["iki@example.org"]
