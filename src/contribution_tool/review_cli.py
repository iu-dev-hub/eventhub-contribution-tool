"""Command line for the qualitative review (REQ-7) and the overall grade (REQ-8)."""

from __future__ import annotations

import argparse
import getpass
import sys
from datetime import date
from pathlib import Path

from contribution_tool.adjustments import load_adjustments
from contribution_tool.cards import load_cards
from contribution_tool.cli import (
    add_source_arguments,
    check_dates,
    collect,
    count_sources,
    download,
)
from contribution_tool.excel import write_overall_excel
from contribution_tool.matching import match_students, normalize_name
from contribution_tool.outcome import build_context, data_notes, period_outcome
from contribution_tool.overall import PeriodResult, combine, format_overall
from contribution_tool.periods import load_periods, periods_file
from contribution_tool.policy import DEFAULT_POLICY, POLICIES
from contribution_tool.report import build_report
from contribution_tool.review.agreement import (
    CANDIDATES,
    DEFAULT_DISAGREEMENTS,
    DEFAULT_RESULTS,
    DEFAULT_THRESHOLD,
    best_method,
    calibrated,
    evidence_from_sheet,
    format_agreement,
    measure,
    save_results,
)
from contribution_tool.review.assess import Assessment, ModelResponseError
from contribution_tool.review.cache import Cache, assess_cached
from contribution_tool.review.calibration import (
    DEFAULT_SHEET,
    PER_KIND,
    choose_sample,
    load_labels,
    write_label_sheet,
)
from contribution_tool.review.grade_section import grade_section
from contribution_tool.review.llm import ollama
from contribution_tool.review.mail import (
    SENT_LOG,
    load_mail_config,
    mail_config_file,
    plan_mail,
    send_all,
)
from contribution_tool.review.quality import quality_grades
from contribution_tool.review.report import (
    DEFAULT_REPORT_DIR,
    SUMMARY_FILE,
    Period,
    parse_period,
    write_reports,
)
from contribution_tool.review.signals import period_signals
from contribution_tool.review.vote import VOTERS, Judge, majority, run_models
from contribution_tool.snapshot import snapshots
from contribution_tool.students import load_students

MIN_VOTERS = 3  # with two models, every disagreement would be "uncertain"
DEFAULT_GRADES = Path("data") / "proje-notlari.xlsx"


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="contribution-review",
        description="Review student contributions with a local model.",
    )
    commands = parser.add_subparsers(dest="command", required=True)

    sheet = commands.add_parser(
        "sheet", help="write a sample of contributions for the instructor's labels"
    )
    add_source_arguments(sheet)
    sheet.add_argument("--out", type=Path, default=DEFAULT_SHEET, help=f"default: {DEFAULT_SHEET}")
    sheet.add_argument(
        "--per-kind",
        type=int,
        default=PER_KIND,
        help=f"contributions per kind (default {PER_KIND})",
    )

    calibrate = commands.add_parser(
        "calibrate", help="compare local models with the instructor's labels"
    )
    calibrate.add_argument(
        "--labels", type=Path, default=DEFAULT_SHEET, help=f"default: {DEFAULT_SHEET}"
    )
    calibrate.add_argument(
        "--model",
        action="append",
        help=f"model to test; repeat for several (default: {', '.join(CANDIDATES)})",
    )
    calibrate.add_argument(
        "--threshold",
        type=float,
        default=DEFAULT_THRESHOLD,
        help=f"lowest agreement rate a model needs (default {DEFAULT_THRESHOLD})",
    )
    calibrate.add_argument(
        "--vote",
        action="store_true",
        help=f"also measure the majority vote of the models that pass (at least {MIN_VOTERS})",
    )

    run = commands.add_parser(
        "assess", help="run the models over every contribution and save their answers"
    )
    add_source_arguments(run)
    run.add_argument(
        "--model",
        action="append",
        help=f"model to run; repeat for several (default: {', '.join(VOTERS)})",
    )

    report = commands.add_parser(
        "report", help="write one private Markdown report per student (REQ-7.6 to REQ-7.9)"
    )
    report.add_argument("--students", required=True, type=Path, help="student list CSV")
    report.add_argument("--role", help="role column in the student list, e.g. rol_d1")
    add_source_arguments(report)
    report.add_argument(
        "--model",
        action="append",
        help=f"model(s) whose answers are used; several = vote (default: {', '.join(VOTERS)})",
    )
    report.add_argument(
        "--period",
        action="append",
        type=parse_period,
        default=[],
        help="role period for the progress table, e.g. D1=2026-09-29..2026-11-02 (repeat)",
    )
    report.add_argument(
        "--out", type=Path, default=DEFAULT_REPORT_DIR, help=f"default: {DEFAULT_REPORT_DIR}"
    )

    send = commands.add_parser("send", help="e-mail each student their own report")
    send.add_argument("--students", required=True, type=Path, help="student list CSV")
    send.add_argument(
        "--reports", type=Path, default=DEFAULT_REPORT_DIR, help=f"default: {DEFAULT_REPORT_DIR}"
    )
    send.add_argument("--domain", help="use only addresses at this domain, e.g. igdir.edu.tr")
    send.add_argument("--only", action="append", help="only this student (full name; repeat)")
    send.add_argument("--test-to", help="send the first report to this address instead")
    send.add_argument("--send", action="store_true", help="really send (default: only show)")

    grade = commands.add_parser(
        "grade", help="one project grade per student across the role periods (REQ-8)"
    )
    grade.add_argument("--students", required=True, type=Path, help="student list CSV")
    add_source_arguments(grade, dates=False)
    grade.add_argument(
        "--periods", type=Path, help=f"role periods file (default: {periods_file()})"
    )
    grade.add_argument("--period", help="grade only this period, e.g. D2")
    grade.add_argument(
        "--policy",
        choices=sorted(POLICIES),
        default=DEFAULT_POLICY,
        help=f"strict, fair or lenient (default {DEFAULT_POLICY}); see docs/requirements.md",
    )
    grade.add_argument("--adjustments", type=Path, help="instructor adjustments CSV")
    grade.add_argument(
        "--reports",
        type=Path,
        help=f"also write each student's report with the grade section, e.g. {DEFAULT_REPORT_DIR}",
    )
    grade.add_argument(
        "--appeal-until",
        type=date.fromisoformat,
        help="last day for an appeal, written in the reports (YYYY-MM-DD)",
    )
    grade.add_argument(
        "--eventhub",
        type=Path,
        help="local clone of the EventHub repository, for code and rule coverage (REQ-8.15)",
    )
    grade.add_argument(
        "--eventhub-python",
        help="Python with EventHub's requirements (default: the clone's .venv, else this one)",
    )
    grade.add_argument(
        "--excel", type=Path, default=DEFAULT_GRADES, help=f"default: {DEFAULT_GRADES}"
    )

    args = parser.parse_args(argv)
    if args.command in ("sheet", "assess", "report"):
        check_dates(commands.choices[args.command], args)
    elif args.command == "calibrate" and not 0 < args.threshold <= 1:
        calibrate.error("--threshold must be between 0 and 1, e.g. 0.8")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        if args.command == "sheet":
            _sheet(args)
        elif args.command == "assess":
            _assess(args)
        elif args.command == "report":
            _report(args)
        elif args.command == "send":
            _send(args)
        elif args.command == "grade":
            _grade(args)
        else:
            _calibrate(args)
    except (ValueError, RuntimeError, OSError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    return 0


def _sheet(args: argparse.Namespace) -> None:
    github, taiga = collect(args)
    sample = choose_sample(github.evidence + taiga.evidence, args.per_kind)
    path = write_label_sheet(sample, load_cards(), args.out)
    print(f"Saved {len(sample)} contributions for labelling: {path}", file=sys.stderr)


def _calibrate(args: argparse.Namespace) -> None:
    """Ask each model about the labelled contributions; saved answers are reused."""
    cards = load_cards()
    labels = load_labels(args.labels, cards)
    if not labels:
        raise ValueError(f"No labels in {args.labels}: fill in the label column first")
    evidence = evidence_from_sheet(args.labels)
    cache = Cache()
    models = args.model or list(CANDIDATES)
    judges = {model: _judge(model, cache) for model in models}
    results = []
    for model in models:
        print(f"Asking {model} ({len(labels)} labels)...", file=sys.stderr)
        results.append(measure(model, evidence, labels, cards, judges[model]))
    if args.vote:
        voters = [r.model for r in results if r.passed(args.threshold)]
        if len(voters) >= MIN_VOTERS:
            name = "vote:" + "+".join(voters)
            print(f"Voting: {', '.join(voters)}", file=sys.stderr)
            judge = majority([judges[model] for model in voters], name)
            results.append(measure(name, evidence, labels, cards, judge))
        else:
            print(
                f"No vote: {len(voters)} model(s) passed, at least {MIN_VOTERS} are needed",
                file=sys.stderr,
            )
    print(format_agreement(results, args.threshold))
    path = save_results(results, args.threshold)
    print(f"Saved: {path}, {DEFAULT_DISAGREEMENTS}", file=sys.stderr)


def _assess(args: argparse.Namespace) -> None:
    """Every model over every contribution, one model at a time; the answers are saved."""
    github, taiga = collect(args)
    evidence = github.evidence + taiga.evidence
    cache = Cache()
    models = args.model or list(VOTERS)
    judges = {model: _judge(model, cache) for model in models}
    print(f"{len(evidence)} contributions, {len(models)} model(s)", file=sys.stderr)
    failed = run_models(evidence, load_cards(), judges, _progress)
    print(f"Saved answers: {cache.hits} reused, {cache.misses} new", file=sys.stderr)
    for model, count in failed.items():
        if count:
            print(f"  {model}: {count} contribution(s) without a usable answer", file=sys.stderr)


def _report(args: argparse.Namespace) -> None:
    """Check calibration, make sure every answer is saved, then write the reports."""
    models = args.model or list(VOTERS)
    if len(models) == 2:
        raise ValueError(f"Use one model or at least {MIN_VOTERS} for a vote, not two")
    name, agreement = calibrated(models, DEFAULT_RESULTS)  # stops here if not passed
    students = load_students(args.students, role_column=args.role)
    github, taiga = collect(args)
    evidence = github.evidence + taiga.evidence
    cards = load_cards()
    assessments = _assessments(evidence, cards, models, name)
    method = models[0] if len(models) == 1 else f"{len(models)} modelin çoğunluk oyu"
    matches = match_students(students, github.users, github.emails, taiga.users)
    written = write_reports(
        matches, evidence, assessments, cards, args.period, method, agreement, args.out
    )
    print(f"Saved {len(written)} student reports and {SUMMARY_FILE} in {args.out}", file=sys.stderr)


def _send(args: argparse.Namespace) -> None:
    """Show who gets which report; send only with --send (or --test-to)."""
    students = load_students(args.students)
    if args.only:
        wanted = {normalize_name(name) for name in args.only}
        students = [s for s in students if normalize_name(s.name) in wanted]
    plan, problems = plan_mail(students, args.reports, args.domain)
    for outgoing in plan:
        print(f"  {outgoing.name} -> {outgoing.to}  ({outgoing.path.name})", file=sys.stderr)
    for problem in problems:
        print(f"  skipped: {problem}", file=sys.stderr)
    if args.test_to:
        plan = plan[:1]
    elif not args.send:
        print(f"{len(plan)} report(s) ready. Nothing sent: add --send.", file=sys.stderr)
        return
    if not plan:
        raise ValueError("No report to send")
    config = load_mail_config(mail_config_file())
    password = getpass.getpass(f"SMTP password for {config.username}: ")
    log = None if args.test_to else args.reports / SENT_LOG
    sent, skipped = send_all(plan, config, password, log, test_to=args.test_to)
    target = f" to {args.test_to}" if args.test_to else ""
    print(f"Sent {len(sent)}{target}; {len(skipped)} unchanged, not sent again", file=sys.stderr)


def _grade(args: argparse.Namespace) -> None:
    """Grade each role period with its own dates and roles, then combine (REQ-8)."""
    policy = POLICIES[args.policy]
    periods = load_periods(args.periods or periods_file())
    term = (periods[0].start, periods[-1].end)
    if args.period:
        periods = [p for p in periods if p.name.lower() == args.period.strip().lower()]
        if not periods:
            raise ValueError(f"Period '{args.period}' is not in the periods file")
    # Every file and the calibration are checked before anything is downloaded
    student_lists = [load_students(args.students, role_column=p.role_column) for p in periods]
    adjustments = load_adjustments(args.adjustments) if args.adjustments else []
    models, name, agreement = best_method(DEFAULT_RESULTS)

    sources = download(args)
    term_github, term_taiga = count_sources(sources, *term)  # links students to accounts
    assessments = _assessments(
        term_github.evidence + term_taiga.evidence, load_cards(), models, name
    )
    measured = snapshots(args.eventhub, periods, args.eventhub_python)
    team_data = _team_context(sources, student_lists[0], term_github, term_taiga, measured)
    results = []
    for period, students in zip(periods, student_lists, strict=True):
        github, taiga = count_sources(sources, period.start, period.end)
        report = build_report(
            students, github, taiga, policy.factor, match_with=(term_github, term_taiga)
        )
        matches = match_students(students, term_github.users, term_github.emails, term_taiga.users)
        evidence = github.evidence + taiga.evidence
        quality = quality_grades(matches, evidence, assessments, policy)
        outcome = period_outcome(team_data[0], period, matches, policy.factor)
        signals = period_signals(period, report, quality, matches, evidence)
        results.append(PeriodResult(period, report, quality, outcome, signals))
    overall = combine(results, adjustments, policy, _method_text(models, agreement), team_data[1])
    print(format_overall(overall))
    print(f"Saved: {write_overall_excel(overall, args.excel)}", file=sys.stderr)
    if args.reports:
        cards = load_cards()
        matches = match_students(
            student_lists[0], term_github.users, term_github.emails, term_taiga.users
        )
        sections = {
            row.name: grade_section(row, overall, args.appeal_until) for row in overall.rows
        }
        written = write_reports(
            matches,
            term_github.evidence + term_taiga.evidence,
            assessments,
            cards,
            [Period(p.name, p.start, p.end) for p in periods],
            models[0] if len(models) == 1 else f"{len(models)} modelin çoğunluk oyu",
            agreement,
            args.reports,
            grades=sections,
        )
        print(
            f"Saved {len(written)} student reports with the grade in {args.reports}",
            file=sys.stderr,
        )


def _team_context(sources, students, term_github, term_taiga, measured):
    """Team data for the role outcome grades (REQ-8.12) and its notes (REQ-8.16)."""
    matches = match_students(students, term_github.users, term_github.emails, term_taiga.users)
    stories, _, issues = sources.exports or ([], [], [])
    context = build_context(
        matches,
        stories,
        sources.story_histories,
        issues,
        sources.issue_histories,
        sources.discussions,
        sources.pull_requests,
        measured,
    )
    return context, data_notes(context, matches)


def _method_text(models: list[str], agreement: float) -> str:
    """Which model(s) answered, for the settings sheet (REQ-8.8)."""
    rate = f"uyuşma %{round(agreement * 100)}"
    if len(models) == 1:
        return f"{models[0]} ({rate}); oylama yok"
    return f"{len(models)} modelin çoğunluk oyu: {', '.join(models)} ({rate})"


def _assessments(
    evidence: list, cards: dict, models: list[str], name: str
) -> dict[str, Assessment]:
    """Saved answers for every contribution; new contributions are sent to the models."""
    cache = Cache()
    judges = {model: _judge(model, cache) for model in models}
    run_models(evidence, cards, judges, _progress)  # new contributions only; the rest is saved
    judge = judges[models[0]] if len(models) == 1 else majority(list(judges.values()), name)
    assessments = {}
    for item in evidence:
        try:
            assessments[item.item_id] = judge(item, cards[item.kind])
        except ModelResponseError:
            continue  # no model could answer: left out
    return assessments


def _progress(text: str) -> None:
    """One line per model, rewritten in place; a new line when the model is done."""
    done, total = text.rsplit(" ", 1)[1].split("/")
    print(f"\r{text}   ", end="\n" if done == total else "", file=sys.stderr, flush=True)


def _judge(model: str, cache: Cache) -> Judge:
    """One local model, with saved answers."""
    ask = ollama(model)
    return lambda evidence, card: assess_cached(evidence, card, ask, model, cache)


if __name__ == "__main__":
    sys.exit(main())
