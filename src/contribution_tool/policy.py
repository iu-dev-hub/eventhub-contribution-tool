"""Grading policies chosen with --policy (REQ-8.6, REQ-8.13).

The policy changes only how the grade is calculated; its name is never shown to students.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal


@dataclass(frozen=True)
class Policy:
    name: str
    factor: float  # role target = role median x factor (REQ-3.3)
    quantity_weight: Decimal  # the qualitative grade gets the rest
    uncertain_as_not_met: bool  # items the models did not agree on (REQ-7.11)
    # quantitative, qualitative and outcome weights for roles with an outcome grade
    outcome_weights: tuple[Decimal, Decimal, Decimal]
    best_period_weight: Decimal | None = None  # None: every period counts the same

    @property
    def quality_weight(self) -> Decimal:
        return 1 - self.quantity_weight

    def period_grade(self, quantity: int, quality: int, outcome: int | None = None) -> int:
        """Weighted sum of the grades of one period (REQ-8.7).

        outcome: the role outcome grade (REQ-8.13); None when the role has none.
        """
        if outcome is None:
            return _round(self.quantity_weight * quantity + self.quality_weight * quality)
        weights = self.outcome_weights
        return _round(weights[0] * quantity + weights[1] * quality + weights[2] * outcome)

    def project_grade(self, grades: Sequence[int]) -> int:
        """The period grades combined: equal weights, or more weight on the best period."""
        if not grades:
            raise ValueError("At least one period grade is needed")
        if self.best_period_weight is None or len(grades) == 1:
            return _round(Decimal(sum(grades)) / len(grades))
        best = max(grades)
        others = list(grades)
        others.remove(best)
        rest = (1 - self.best_period_weight) * Decimal(sum(others)) / len(others)
        return _round(self.best_period_weight * best + rest)

    def describe(self) -> str:
        """The formula in words, e.g. for the overall sheet."""
        quantity = int(self.quantity_weight * 100)
        quality = int(self.quality_weight * 100)
        if self.best_period_weight is None:
            combined = "dönem notlarının ortalaması"
        else:
            best = int(self.best_period_weight * 100)
            combined = f"en yüksek dönem notu %{best}, diğer dönemlerin ortalaması %{100 - best}"
        with_outcome = " + ".join(
            f"{name} %{int(weight * 100)}"
            for name, weight in zip(("nicel", "nitel", "sonuç"), self.outcome_weights, strict=True)
        )
        return (
            f"Dönem notu = nicel %{quantity} + nitel %{quality}; rol sonuç notu olanlarda "
            f"{with_outcome}. Proje notu = {combined}."
        )


def _round(value: Decimal) -> int:
    return int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _weights(*values: str) -> tuple[Decimal, Decimal, Decimal]:
    quantity, quality, outcome = (Decimal(value) for value in values)
    return quantity, quality, outcome


POLICIES = {
    "strict": Policy(
        "strict",
        1.2,
        Decimal("0.5"),
        uncertain_as_not_met=True,
        outcome_weights=_weights("0.35", "0.35", "0.30"),
    ),
    "fair": Policy(
        "fair",
        1.0,
        Decimal("0.6"),
        uncertain_as_not_met=False,
        outcome_weights=_weights("0.45", "0.30", "0.25"),
    ),
    "lenient": Policy(
        "lenient",
        0.8,
        Decimal("0.7"),
        uncertain_as_not_met=False,
        outcome_weights=_weights("0.56", "0.24", "0.20"),
        best_period_weight=Decimal("0.6"),
    ),
}
DEFAULT_POLICY = "fair"
