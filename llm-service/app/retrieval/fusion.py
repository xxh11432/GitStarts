"""Facet-weighted reciprocal rank fusion with per-repository provenance."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

DEFAULT_WEIGHTS = {"core_form": 0.45, "capabilities": 0.30, "chunk_evidence": 0.10, "bm25": 0.15}


@dataclass
class FusedRepo:
    full_name: str
    rrf_score: float = 0.0
    channel_hits: dict[str, int] = field(default_factory=dict)


def facet_weighted_rrf(
    core_form: Sequence[str],
    capabilities: Sequence[Sequence[str]],
    chunk_evidence: Sequence[str],
    bm25: Sequence[str],
    *,
    exact: Sequence[str] = (),
    catalog: Sequence[str] = (),
    k: int = 60,
    weights: Mapping[str, float] | None = None,
    limit: int | None = None,
) -> list[FusedRepo]:
    """Share capability weight across facets and count each repo once per list.

    Exact names and structured matches join the core list at its head and tail,
    respectively. They never earn a second core vote for the same repository.
    """
    w = {**DEFAULT_WEIGHTS, **(weights or {})}
    if k < 0 or any(weight < 0 for weight in w.values()):
        raise ValueError("k and weights must be nonnegative")
    rows: dict[str, FusedRepo] = {}

    def vote(channel: str, names: Sequence[str], weight: float) -> None:
        for rank, name in enumerate(names, 1):
            if not name:
                continue
            row = rows.setdefault(name.casefold(), FusedRepo(name))
            if channel not in row.channel_hits:
                row.channel_hits[channel] = rank
                row.rrf_score += weight / (k + rank)

    core = list(dict.fromkeys([*exact, *core_form, *catalog]))
    vote("core_form", core, w["core_form"])
    vote("exact", exact, 0)
    vote("catalog", catalog, 0)
    for index, ranking in enumerate(capabilities):
        vote(f"capabilities:{index}", ranking, w["capabilities"] / len(capabilities))
    vote("chunk_evidence", chunk_evidence, w["chunk_evidence"])
    vote("bm25", bm25, w["bm25"])
    ranked = sorted(rows.values(), key=lambda row: row.rrf_score, reverse=True)
    return ranked[:limit]
