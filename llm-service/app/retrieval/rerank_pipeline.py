"""Evidence-augmented reranking for v4."""

from __future__ import annotations

import asyncio
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.clients.rerank import RerankClient
from app.clients.vector import VectorHit
from app.retrieval.fusion import FusedRepo
from app.retrieval.query_analyzer import QuerySpec


def build_summary_evidence_doc(
    repo: Mapping[str, Any], hits: Sequence[VectorHit], max_chars: int = 1000
) -> str:
    best = max(
        (h for h in hits if h.chunk_type in {"readme", "manifest"} and h.content.strip()),
        key=lambda h: h.score,
        default=None,
    )
    topics = repo.get("topics") or []
    summary = repo.get("repoSummary") or repo.get("repo_summary") or repo.get("summary")
    if not summary:
        summary = next((h.content for h in hits if h.chunk_type == "repo_summary"), "")
    # RerankClient also truncates at 800. Keep both primary signals before that cutoff.
    # A smaller operator limit still reserves half of the space for matching evidence.
    evidence = best.content[:380] if best else ""
    summary_limit = min(380, max_chars - min(len(evidence), max_chars // 2))
    parts = [
        str(summary)[:max(0, summary_limit)],
        evidence,
        str(repo.get("description") or "")[:160],
        (topics if isinstance(topics, str) else " ".join(map(str, topics)))[:80],
    ]
    return "\n".join(part for part in parts if part)[: max(0, max_chars)]


def aggregate_scores(
    core_score: float, facet_scores: Sequence[float], *, core_weight: float = 0.65
) -> float:
    if not 0 <= core_weight <= 1:
        raise ValueError("core_weight must be in [0, 1]")
    if not facet_scores:
        return core_score
    cap_geom_mean = math.prod(facet_scores) ** (1 / len(facet_scores))
    return core_score * (core_weight + (1 - core_weight) * cap_geom_mean)


@dataclass(frozen=True)
class RerankScores:
    scores: list[float]
    rerank_degraded: bool
    failed_queries: int


async def rerank_candidates(
    reranker: RerankClient | None,
    spec: QuerySpec,
    rows: Sequence[FusedRepo],
    documents: list[str],
    *,
    core_weight: float = 0.65,
) -> RerankScores:
    if not rows:
        return RerankScores([], False, 0)
    gate = asyncio.Semaphore(2)

    async def score(query: str) -> list[float] | None:
        if not reranker or not reranker.enabled:
            return None
        async with gate:
            try:
                values = await reranker.score(query, documents)
                if len(values) == len(rows) and all(math.isfinite(v) for v in values):
                    return [min(1.0, max(0.0, v)) for v in values]
            except Exception:
                return None
        return None

    core, *facets = await asyncio.gather(
        *(score(query) for query in [spec.core_query_en, *spec.facet_queries_en])
    )
    failed = sum(values is None for values in [core, *facets])
    if core is None:
        # Facets alone cannot establish that a repository is the requested product.
        peak = max(row.rrf_score for row in rows) or 1
        return RerankScores([row.rrf_score / peak for row in rows], True, failed)
    scores = [
        aggregate_scores(value, [f[i] for f in facets if f is not None], core_weight=core_weight)
        for i, value in enumerate(core)
    ]
    return RerankScores(scores, False, failed)
