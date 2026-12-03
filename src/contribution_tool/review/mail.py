"""E-mail each student their own report (REQ-7.12).

Sending is the only step that changes something outside this computer, so it is careful:
nothing is sent without --send; --test-to sends one report to the instructor first; every
student gets only their own file, at an address from the student list; and a report that
was already sent unchanged is not sent again. The SMTP password is asked on screen and
never stored.
"""

from __future__ import annotations

import csv
import hashlib
import html
import smtplib
import ssl
import time
import tomllib
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

import markdown

from contribution_tool.github_api import default_token_file
from contribution_tool.review.report import report_file_name
from contribution_tool.students import Student

SENT_LOG = "_gonderilenler.csv"  # in the report folder: who got which version
SUBJECT = "EventHub katkı geri bildirimin"
INTRO = (
    "Merhaba,\n\n"
    "EventHub projesindeki katkılarına ilişkin kişisel geri bildirim raporun aşağıda ve ekte. "
    "Bu rapor yalnızca sana gönderildi. Bir değerlendirmeyi hatalı bulursan bu e-postayı "
    "yanıtlayarak bağlantısıyla birlikte bildirebilirsin.\n\n"
    "---\n\n"
)


@dataclass(frozen=True)
class MailConfig:
    host: str
    port: int
    username: str
    sender: str
    subject: str = SUBJECT


@dataclass(frozen=True)
class Outgoing:
    name: str
    to: str
    path: Path

    @property
    def version(self) -> str:
        """Changes when the report changes, so an updated report is sent again."""
        return hashlib.sha256(self.path.read_bytes()).hexdigest()[:12]


def mail_config_file() -> Path:
    """Next to the GitHub token, outside the repository."""
    return default_token_file().parent / "smtp.toml"


def load_mail_config(path: str | Path) -> MailConfig:
    path = Path(path)
    if not path.exists():
        raise ValueError(
            f"No mail settings in {path}. Create it with:\n"
            '  host = "smtp.example.org"\n  port = 587\n'
            '  username = "your login"\n  sender = "your address"'
        )
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    missing = [key for key in ("host", "username", "sender") if not data.get(key)]
    if missing:
        raise ValueError(f"{path} is missing: {', '.join(missing)}")
    return MailConfig(
        host=data["host"],
        port=int(data.get("port", 587)),
        username=data["username"],
        sender=data["sender"],
        subject=data.get("subject", SUBJECT),
    )


def plan_mail(
    students: Iterable[Student], folder: str | Path, domain: str | None = None
) -> tuple[list[Outgoing], list[str]]:
    """Who gets which file; and why some students get nothing."""
    folder = Path(folder)
    plan, problems = [], []
    for student in students:
        path = folder / report_file_name(student.name)
        emails = [e for e in student.emails if not domain or e.endswith("@" + domain.lower())]
        if not path.exists():
            problems.append(f"{student.name}: no report")
        elif not emails:
            problems.append(
                f"{student.name}: no e-mail address" + (f" at {domain}" if domain else "")
            )
        else:
            plan.append(Outgoing(student.name, emails[0], path))
    return plan, problems


STYLE = (
    "body{font-family:Segoe UI,Arial,sans-serif;font-size:14px;line-height:1.5}"
    "table{border-collapse:collapse}th,td{border:1px solid #999;padding:4px 8px}"
)


def to_html(text: str) -> str:
    """Markdown to HTML for mail programs such as Outlook, which show Markdown as plain text.

    Titles and notes come from students' work, so any HTML in them is shown as text.
    """
    body = markdown.markdown(html.escape(text, quote=False), extensions=["tables"])
    return f"<html><head><style>{STYLE}</style></head><body>{body}</body></html>"


def build_message(outgoing: Outgoing, config: MailConfig, to: str | None = None) -> EmailMessage:
    """The report as plain text and HTML (the mail program picks one), and as an attachment."""
    report = outgoing.path.read_text(encoding="utf-8")
    message = EmailMessage()
    message["From"] = config.sender
    message["To"] = to or outgoing.to
    message["Subject"] = config.subject
    message.set_content(INTRO + report)
    message.add_alternative(to_html(INTRO + report), subtype="html")
    message.add_attachment(
        report.encode("utf-8"),
        maintype="text",
        subtype="markdown",
        filename=outgoing.path.name,
    )
    return message


def already_sent(log: str | Path) -> set[tuple[str, str]]:
    """(student name, report version) pairs sent before."""
    try:
        with Path(log).open(encoding="utf-8", newline="") as file:
            return {(row["name"], row["version"]) for row in csv.DictReader(file)}
    except FileNotFoundError:
        return set()


def send_all(
    plan: Sequence[Outgoing],
    config: MailConfig,
    password: str,
    log: str | Path | None,
    connect: Callable[[str, int], smtplib.SMTP] | None = None,
    pause: float = 1.0,
    sleep: Callable[[float], None] | None = None,
    test_to: str | None = None,
) -> tuple[list[Outgoing], list[Outgoing]]:
    """Send each report once; returns (sent, skipped because unchanged since last time).

    With test_to, every message goes to that address and nothing is logged.
    """
    done = already_sent(log) if log and not test_to else set()
    sent, skipped = [], []
    connect = connect or smtplib.SMTP  # looked up now, so tests can replace them
    sleep = sleep or time.sleep
    with connect(config.host, config.port) as server:
        server.starttls(context=ssl.create_default_context())
        server.login(config.username, password)
        for outgoing in plan:
            if (outgoing.name, outgoing.version) in done:
                skipped.append(outgoing)
                continue
            server.send_message(build_message(outgoing, config, to=test_to))
            sent.append(outgoing)
            if log and not test_to:
                _log(log, outgoing)
            sleep(pause)  # mail servers limit how fast one account may send
    return sent, skipped


def _log(log: str | Path, outgoing: Outgoing) -> None:
    log = Path(log)
    new = not log.exists()
    with log.open("a", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        if new:
            writer.writerow(("sent", "name", "email", "version"))
        writer.writerow(
            (
                datetime.now().isoformat(timespec="seconds"),
                outgoing.name,
                outgoing.to,
                outgoing.version,
            )
        )
