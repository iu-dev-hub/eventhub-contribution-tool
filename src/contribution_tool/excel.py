"""Writing the report to an Excel file (REQ-5.1, REQ-8.9, REQ-8.16)."""

from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import ColorScaleRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from contribution_tool.guidance import LABELS, build_guidance
from contribution_tool.outcome import METRICS as ROLE_METRICS
from contribution_tool.overall import Overall, PeriodResult
from contribution_tool.report import Report
from contribution_tool.review.signals import warning_lines
from contribution_tool.scoring import METRICS

UNMATCHED = "UNMATCHED"
HEADER_FONT = Font(bold=True, color="FFFFFF")
HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
UNMATCHED_FILL = PatternFill("solid", fgColor="F8CBAD")
GRADE_COLUMNS = ["Student", "Role", "Grade", "Adjustment", "Final", "Score", "Accounts"]


def write_excel(report: Report, path: str | Path, title: str = "") -> Path:
    """Write grades, warnings, adjustments and unlinked accounts to one workbook."""
    workbook = Workbook()
    grades = workbook.active
    grades.title = "Grades"
    _grades_sheet(grades, report, title)
    _guidance_sheet(workbook.create_sheet("Guidance"), report)
    _list_sheet(workbook.create_sheet("Warnings"), "Warning", report.warnings)
    adjustments = [(r.name, reason) for r in report.students for reason in r.reasons]
    _table_sheet(workbook.create_sheet("Adjustments"), ["Student", "Adjustment"], adjustments)
    _list_sheet(workbook.create_sheet("Unlinked accounts"), "Account", report.unlinked)

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)
    return path


def write_overall_excel(overall: Overall, path: str | Path) -> Path:
    """The overall sheet first, then the details of each period (REQ-8.9)."""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Genel"
    _overall_sheet(sheet, overall)
    for result in overall.periods:
        period = result.period
        title = f"{period.name} · {period.start} – {period.end} · {period.role_column}"
        _grades_sheet(workbook.create_sheet(f"{period.name} nicel"), result.report, title)
        _guidance_sheet(workbook.create_sheet(f"{period.name} rehber"), result.report)
        _quality_sheet(workbook.create_sheet(f"{period.name} nitel"), result, overall)
        if result.outcome.teams:
            _outcome_sheet(workbook.create_sheet(f"{period.name} sonuç"), result)
    warnings = [(r.period.name, w) for r in overall.periods for w in r.report.warnings]
    warnings += [
        (r.period.name, line)
        for r in overall.periods
        for line in warning_lines(r.period.name, r.signals)
    ]
    _table_sheet(workbook.create_sheet("Uyarılar"), ["Dönem", "Uyarı"], warnings)
    unlinked = [(r.period.name, a) for r in overall.periods for a in r.report.unlinked]
    _table_sheet(workbook.create_sheet("Bağlanmayan hesaplar"), ["Dönem", "Hesap"], unlinked)
    adjustments = [(row.name, reason) for row in overall.rows for reason in row.reasons]
    _table_sheet(workbook.create_sheet("Düzeltmeler"), ["Öğrenci", "Düzeltme"], adjustments)
    if overall.data:
        _table_sheet(workbook.create_sheet("Ekip verisi"), ["Konu", "Değer"], overall.data)
    _table_sheet(workbook.create_sheet("Ayarlar"), ["Ayar", "Değer"], _settings(overall))

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    workbook.save(path)
    return path


def _overall_sheet(sheet, overall: Overall) -> None:
    sheet["A1"] = "Proje notları"
    sheet["A1"].font = Font(bold=True, size=13)
    sheet["A2"] = (
        f"{overall.policy.describe()} Nicel ve nitel notta rol medyanındaki öğrenci 100 alır; "
        "proje notuna düzeltme eklenir."
    )
    periods = [result.period.name for result in overall.periods]
    names = ["Öğrenci", "Roller", *periods, "Hesaplanan", "Düzeltme", "Proje notu", "Not"]
    _header(sheet, 4, names)
    for row, r in enumerate(overall.rows, 5):
        note = "eşleşmedi" if r.unmatched else ("bkz. Uyarılar" if r.warned else None)
        values = [
            r.name,
            " → ".join(role for role in r.roles if role),
            *r.grades,
            r.calculated,
            r.adjustment or None,
            UNMATCHED if r.unmatched else r.final,
            note,
        ]
        for column, value in enumerate(values, 1):
            sheet.cell(row, column, value)
        if r.unmatched:
            for column in range(1, len(names) + 1):
                sheet.cell(row, column).fill = UNMATCHED_FILL
        sheet.cell(row, len(names) - 1).font = Font(bold=True)

    last = 4 + len(overall.rows)
    final = get_column_letter(len(names) - 1)
    sheet.conditional_formatting.add(
        f"{final}5:{final}{max(last, 5)}",
        ColorScaleRule(
            start_type="num",
            start_value=0,
            start_color="F8696B",
            mid_type="num",
            mid_value=60,
            mid_color="FFEB84",
            end_type="num",
            end_value=100,
            end_color="63BE7B",
        ),
    )
    sheet.freeze_panes = "B5"
    sheet.auto_filter.ref = f"A4:{get_column_letter(len(names))}{max(last, 4)}"
    sheet.column_dimensions["A"].width = 26
    sheet.column_dimensions["B"].width = 24
    for column in range(3, len(names)):
        sheet.column_dimensions[get_column_letter(column)].width = 11
    sheet.column_dimensions[get_column_letter(len(names))].width = 16


def _quality_sheet(sheet, result: PeriodResult, overall: Overall) -> None:
    """Quantitative and qualitative grade of each student in one period (REQ-8.3)."""
    period = result.period
    sheet["A1"] = f"{period.name} · nicel ve nitel not"
    sheet["A1"].font = Font(bold=True, size=13)
    names = [
        "Öğrenci",
        "Rol",
        "Nicel",
        "Nitel oran",
        "Nitel",
        "Sonuç",
        "Dönem notu",
        "Katkı",
        "Karşılanan",
        "Cevaplanan",
        "Belirsiz",
    ]
    _header(sheet, 3, names)
    index = [p.period.name for p in overall.periods].index(period.name)
    for row, (student, overall_row) in enumerate(
        zip(result.report.students, overall.rows, strict=True), 4
    ):
        quality = result.quality.get(student.name)
        values = [
            student.name,
            student.role,
            UNMATCHED if student.unmatched else student.grade,
            quality.rate if quality else None,
            quality.grade if quality else None,
            result.outcome.students.get(student.name),
            overall_row.grades[index],
            quality.contributions if quality else None,
            quality.met if quality else None,
            quality.answered if quality else None,
            quality.uncertain if quality else None,
        ]
        for column, value in enumerate(values, 1):
            cell = sheet.cell(row, column, value)
            if column == 4 and value is not None:
                cell.number_format = "0%"
    sheet.freeze_panes = "C4"
    sheet.column_dimensions["A"].width = 26
    sheet.column_dimensions["B"].width = 14
    for column in range(3, len(names) + 1):
        sheet.column_dimensions[get_column_letter(column)].width = 12


def _outcome_sheet(sheet, result: PeriodResult) -> None:
    """Each team's metric values, scores and outcome grade per role (REQ-8.13, REQ-8.16)."""
    sheet["A1"] = f"{result.period.name} · rol sonuç notu (ekiplerin medyanı = 100)"
    sheet["A1"].font = Font(bold=True, size=13)
    row = 3
    for role, metrics in ROLE_METRICS.items():
        teams = [t for t in result.outcome.teams if t.role == role]
        if not teams:
            continue
        names = ["Rol", "Ekip"]
        for metric in metrics:
            names += [metric.label, "puan"]
        names.append("Sonuç notu")
        _header(sheet, row, names)
        for team in teams:
            row += 1
            values: list = [role, team.team]
            for metric in metrics:
                value = team.values.get(metric.id)
                values += [None if value is None else round(value, 3), team.scores.get(metric.id)]
            values.append(team.grade)
            for column, value in enumerate(values, 1):
                cell = sheet.cell(row, column, value)
                if column > 2 and column % 2 == 0 and value is not None and column < len(names):
                    cell.number_format = "0%"
        row += 2
    sheet.column_dimensions["A"].width = 16
    sheet.column_dimensions["B"].width = 12
    for column in range(3, 3 + 2 * max(len(m) for m in ROLE_METRICS.values()) + 1):
        sheet.column_dimensions[get_column_letter(column)].width = 13


def _settings(overall: Overall) -> list[tuple]:
    policy = overall.policy
    rows: list[tuple] = [
        (f"Dönem {r.period.name}", f"{r.period.start} – {r.period.end}, {r.period.role_column}")
        for r in overall.periods
    ]
    rows += [
        ("Politika", policy.name),
        ("Rol hedef katsayısı", policy.factor),
        ("Hesap", policy.describe()),
        (
            "Belirsiz maddeler",
            "karşılanmadı sayılır" if policy.uncertain_as_not_met else "orana girmez",
        ),
        ("Nitel değerlendirme", overall.method),
    ]
    return rows


def _header(sheet, row: int, names: list[str]) -> None:
    for column, name in enumerate(names, 1):
        cell = sheet.cell(row, column, name)
        cell.font, cell.fill = HEADER_FONT, HEADER_FILL
        cell.alignment = Alignment(horizontal="center", wrap_text=True)


def _grades_sheet(sheet, report: Report, title: str) -> None:
    sheet["A1"] = title or "Contribution grades"
    sheet["A1"].font = Font(bold=True, size=13)
    names = GRADE_COLUMNS + list(METRICS)
    _header(sheet, 3, names)
    for row, r in enumerate(report.students, 4):
        values = [
            r.name,
            r.role,
            UNMATCHED if r.unmatched else r.grade,
            r.adjustment or None,
            r.final,
            round(r.score, 2),
            ", ".join(r.accounts),
        ] + [r.counts.get(metric, 0) for metric in METRICS]
        for column, value in enumerate(values, 1):
            sheet.cell(row, column, value)
        if r.unmatched:
            for column in range(1, len(GRADE_COLUMNS) + 1):
                sheet.cell(row, column).fill = UNMATCHED_FILL

    last = 3 + len(report.students)
    final = get_column_letter(GRADE_COLUMNS.index("Final") + 1)
    sheet.conditional_formatting.add(
        f"{final}4:{final}{max(last, 4)}",
        ColorScaleRule(
            start_type="num",
            start_value=0,
            start_color="F8696B",
            mid_type="num",
            mid_value=60,
            mid_color="FFEB84",
            end_type="num",
            end_value=100,
            end_color="63BE7B",
        ),
    )
    sheet.freeze_panes = "C4"
    sheet.auto_filter.ref = f"A3:{get_column_letter(len(names))}{max(last, 3)}"
    sheet.column_dimensions["A"].width = 26
    sheet.column_dimensions["B"].width = 14
    sheet.column_dimensions["G"].width = 28
    for column in range(len(GRADE_COLUMNS) + 1, len(names) + 1):
        sheet.column_dimensions[get_column_letter(column)].width = 12


def _guidance_sheet(sheet, report: Report) -> None:
    """REQ-4: each important metric as a percentage of the role median, and one focus area."""
    sheet["A1"] = "Contribution compared with the role median (100% = median of the role)"
    sheet["A1"].font = Font(bold=True, size=13)
    names = ["Student", "Role", "Final"] + [LABELS[m] for m in METRICS] + ["Focus"]
    _header(sheet, 3, names)
    guidance = build_guidance(report)
    row = 4
    for r in report.students:
        if r.name not in guidance:
            continue
        g = guidance[r.name]
        values = [r.name, r.role, r.final] + [g.ratios[m] for m in METRICS] + [g.focus]
        for column, value in enumerate(values, 1):
            cell = sheet.cell(row, column, value)
            if 4 <= column < 4 + len(METRICS) and value is not None:
                cell.number_format = "0%"
        row += 1

    first, last_metric = get_column_letter(4), get_column_letter(3 + len(METRICS))
    sheet.conditional_formatting.add(
        f"{first}4:{last_metric}{max(row - 1, 4)}",
        ColorScaleRule(
            start_type="num",
            start_value=0,
            start_color="F8696B",
            mid_type="num",
            mid_value=0.75,
            mid_color="FFEB84",
            end_type="num",
            end_value=1.25,
            end_color="63BE7B",
        ),
    )
    sheet.freeze_panes = "D4"
    sheet.column_dimensions["A"].width = 26
    sheet.column_dimensions["B"].width = 14
    for column in range(4, 4 + len(METRICS)):
        sheet.column_dimensions[get_column_letter(column)].width = 12
    sheet.column_dimensions[get_column_letter(len(names))].width = 50


def _list_sheet(sheet, name: str, values: list[str]) -> None:
    _table_sheet(sheet, [name], [(value,) for value in values])


def _table_sheet(sheet, names: list[str], rows: list[tuple]) -> None:
    _header(sheet, 1, names)
    for row in rows:
        sheet.append(list(row))
    for column in range(1, len(names) + 1):
        sheet.column_dimensions[get_column_letter(column)].width = (
            60 if column == len(names) else 26
        )
