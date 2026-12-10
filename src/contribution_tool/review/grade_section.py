"""The "Proje notu" section of a student's private report (REQ-8.10).

Only the student's own values are written: the grades of each period, the formula with
the weights of the policy (never its name), the instructor's adjustment without its
reason, tips instead of warnings, and the last day for an appeal. No other student's
value, and no median, is ever shown.
"""

from __future__ import annotations

from collections import Counter
from datetime import date

from contribution_tool.overall import Overall, OverallRow
from contribution_tool.review.signals import TIPS

MIN_FOR_MEDIAN = 3  # with fewer students in a role, the median sentence is left out
MONTHS = (
    "Ocak",
    "Şubat",
    "Mart",
    "Nisan",
    "Mayıs",
    "Haziran",
    "Temmuz",
    "Ağustos",
    "Eylül",
    "Ekim",
    "Kasım",
    "Aralık",
)


def turkish_date(day: date) -> str:
    """17 Aralık 2026"""
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def _value(value: int | None) -> str:
    return "-" if value is None else str(value)


def grade_section(row: OverallRow, overall: Overall, appeal_until: date | None = None) -> str:
    """Markdown section for one student; empty for a student without a project grade."""
    if row.final is None:
        return ""
    lines = [f"## Proje notu: {row.final} (ön değerlendirme)", ""]
    lines += [
        "| Dönem | Rol | Nicel | Nitel | Sonuç | Dönem notu |",
        "|---|---|---|---|---|---|",
    ]
    small_role = False
    tips: list[str] = []
    for index, result in enumerate(overall.periods):
        student = next((s for s in result.report.students if s.name == row.name), None)
        if student is None:
            continue
        roles = Counter(s.role for s in result.report.students if not s.unmatched)
        small_role |= roles[student.role] < MIN_FOR_MEDIAN
        quality = result.quality.get(row.name)
        outcome = result.outcome.students.get(row.name)
        lines.append(
            f"| {result.period.name} | {student.role} | {_value(student.grade)} | "
            f"{_value(quality.grade if quality else None)} | {_value(outcome)} | "
            f"{_value(row.grades[index])} |"
        )
        for code in result.signals.get(row.name, ()):
            tips.append(f"- **{result.period.name}:** {TIPS[code]}")
    lines.append("")

    lines.append("**Nasıl hesaplandı:**")
    lines.append("")
    lines.append("- **Nicel:** GitHub ve Taiga'daki katkılarının sayısı, rolünün ağırlıklarıyla.")
    lines.append("- **Nitel:** Katkılarının beklenti kartlarındaki maddeleri karşılama oranı.")
    lines.append(
        "- **Sonuç:** Rolünün sorumlu olduğu alanlarda ekibinin dönem sonucu "
        "(yalnızca ekip ölçütü olan rollerde)."
    )
    if small_role:
        lines.append(
            "- Bir dönemde rolünde üçten az öğrenci olduğu için karşılaştırma "
            "ayrıntısı yazılmamıştır."
        )
    else:
        lines.append(
            "- Nicel ve nitel not aynı roldeki öğrencilerle, sonuç notu diğer ekiplerle "
            "karşılaştırılır: ortadaki değer 100 sayılır."
        )
    lines.append(f"- {overall.policy.describe()}")
    if row.adjustment:
        lines.append(
            f"- Hesaplanan not {row.calculated}; öğretim üyesi düzeltmesi "
            f"{row.adjustment:+d}; proje notu {row.final}."
        )
    lines.append("")

    if tips:
        lines += ["**Gelişim önerileri:**", "", *tips, ""]

    appeal = "Bu not bir ön değerlendirmedir. Hatalı bulduğun bir değer varsa"
    if appeal_until:
        appeal += f" en geç **{turkish_date(appeal_until)}** tarihine kadar"
    appeal += " bağlantısıyla birlikte öğretim üyesine bildir."
    lines += [appeal, ""]
    return "\n".join(lines)
