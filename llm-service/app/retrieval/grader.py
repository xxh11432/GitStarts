"""Deterministic, zero-model CRAG decision. The caller consumes the recovery budget."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from app.core.budget import RECOVERY_MIN_REMAINING_MS, TurnBudget


@dataclass(frozen=True)
class RetrievalGrade:
    status: Literal["STRONG", "WEAK", "EMPTY", "DEGRADED"]
    action: Literal["relax_soft", "expand_and_deepen", "none"] = "none"
    degraded: bool = False


def grade_retrieval_results(
    scores: Sequence[float],
    *,
    budget: TurnBudget | None = None,
    degraded: bool = False,
    strong_threshold: float = 0.60,
) -> RetrievalGrade:
    if degraded:
        return RetrievalGrade("DEGRADED", degraded=True)
    recover = budget is None or (
        budget.remaining_ms() >= RECOVERY_MIN_REMAINING_MS
        and not budget.recoveries
        and budget.can_recover()
    )
    if not scores:
        return RetrievalGrade("EMPTY", "relax_soft" if recover else "none")
    if max(scores) < strong_threshold:
        return RetrievalGrade("WEAK", "expand_and_deepen" if recover else "none")
    return RetrievalGrade("STRONG")
