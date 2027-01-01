"""对比与深读的证据检索：按 8 维分治数据源召回、批量 rerank 并分配稳定 ev_id。

每个证据都带经校验的 http(s) source_url，前端可以逐格回溯源文；
拿不到有效证据时由上层写「信息不足」。
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, replace
from typing import Any

import structlog

from app.clients.rerank import RerankClient
from app.clients.vector import VectorHit, VectorStore, build_filter
from app.core.config import Settings
from app.schemas.compare import (
    DIMENSION_KEYS,
    DIMENSION_QUERIES,
    MANIFEST_FIRST_DIMENSIONS,
    METADATA_DIMENSIONS,
    SUMMARY_ONLY_NOTE,
    sanitize_http_url,
)
from app.services.embedding import EmbeddingService

logger = structlog.get_logger("doc_tools")

SNIPPET_LIMIT = 360
PROMPT_TOP_K = 3
README_RECALL_TOP_K = 8
MANIFEST_RECALL_TOP_K = 3
README_SUPPLEMENT_TOP_K = 3
METADATA_SUPPLEMENT_TOP_K = 6
RERANK_CONCURRENCY = 4

_REPO_FULL_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_INVALID_LICENSE_VALUES = {"", "none", "null", "unknown", "noassertion"}


def repo_github_url(repo: dict[str, Any] | None) -> str | None:
    """从仓库对象提取合法 http(s) 回溯链接（优先显式 URL，否则按 owner/repo 拼接）。"""
    if not repo:
        return None
    for key in ("htmlUrl", "url", "sourceUrl"):
        candidate = sanitize_http_url(repo.get(key))
        if candidate:
            return candidate
    full_name = str(repo.get("fullName") or repo.get("full_name") or "").strip().strip("/")
    if _REPO_FULL_NAME_RE.match(full_name) and ".." not in full_name.split("/"):
        return f"https://github.com/{full_name}"
    return None


def is_summary_only_repo(settings: Settings, repo: dict[str, Any] | None) -> bool:
    """判断仓库是否属于 summary_only 池（默认 trending / frontier）。"""
    if not repo:
        return False
    pool = str(repo.get("poolType") or repo.get("pool_type") or "").strip().lower()
    if not pool:
        return False
    pools = {
        part.strip().lower()
        for part in settings.catalog_summary_only_pools.split(",")
        if part.strip()
    }
    return pool in pools


@dataclass(frozen=True)
class EvidenceHit:
    section: str
    snippet: str
    source_url: str | None
    chunk_type: str
    score: float
    ev_id: str | None = None
    summary_only: bool = False
    rerank_degraded: bool = False

    def as_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "section": self.section,
            "snippet": self.snippet,
            "sourceUrl": sanitize_http_url(self.source_url),
            "chunkType": self.chunk_type,
        }
        if self.ev_id:
            payload["evId"] = self.ev_id
        if self.summary_only:
            payload["summaryOnly"] = True
            payload["note"] = SUMMARY_ONLY_NOTE
        return payload


def to_evidence(
    hit: VectorHit,
    *,
    limit: int = SNIPPET_LIMIT,
    summary_only: bool = False,
) -> EvidenceHit:
    if hit.chunk_type == "manifest":
        default_section = "manifest"
    elif hit.chunk_type == "repo_summary":
        default_section = "仓库摘要"
    else:
        default_section = "README"
    section = (hit.section or default_section).strip() or default_section
    if summary_only and SUMMARY_ONLY_NOTE not in section:
        section = f"{section}（{SUMMARY_ONLY_NOTE}）"
    return EvidenceHit(
        section=section,
        snippet=hit.content[:limit],
        source_url=sanitize_http_url(hit.source_url),
        chunk_type=hit.chunk_type,
        score=round(hit.score, 4),
        summary_only=summary_only,
    )


def build_metadata_evidence(dimension: str, repo: dict[str, Any] | None) -> list[EvidenceHit]:
    """为 license / activity 构建结构化元数据权威证据；字段缺失时返回空列表。"""
    if not repo or dimension not in METADATA_DIMENSIONS:
        return []
    source_url = repo_github_url(repo)
    if not source_url:
        return []

    if dimension == "license":
        raw_license = str(repo.get("license") or "").strip()
        if raw_license.lower() in _INVALID_LICENSE_VALUES:
            return []
        return [
            EvidenceHit(
                section="仓库元数据",
                snippet=f"结构化元数据（权威）：license={raw_license}",
                source_url=source_url,
                chunk_type="metadata",
                score=1.0,
            )
        ]

    if dimension == "activity":
        parts: list[str] = []
        pushed_at = str(repo.get("pushedAt") or "").strip()
        if pushed_at:
            parts.append(f"pushedAt={pushed_at}")
        archived = repo.get("archived")
        if isinstance(archived, bool):
            parts.append(f"archived={str(archived).lower()}")
        latest_release_at = str(repo.get("latestReleaseAt") or "").strip()
        latest_release_tag = str(repo.get("latestReleaseTag") or "").strip()
        if latest_release_at:
            release_text = f"latestReleaseAt={latest_release_at}"
            if latest_release_tag:
                release_text = f"{release_text} ({latest_release_tag})"
            parts.append(release_text)
        if not parts:
            return []
        return [
            EvidenceHit(
                section="仓库元数据",
                snippet=f"结构化元数据（权威）：{', '.join(parts)}",
                source_url=source_url,
                chunk_type="metadata",
                score=1.0,
            )
        ]

    return []


def build_repo_summary_fallback(repo: dict[str, Any] | None) -> list[EvidenceHit]:
    """Qdrant 未命中 repo_summary 分块时，以仓库对象中的 repoSummary 作兜底证据。"""
    if not repo:
        return []
    summary = str(repo.get("repoSummary") or "").strip()
    source_url = repo_github_url(repo)
    if not summary or not source_url:
        return []
    return [
        EvidenceHit(
            section=f"仓库摘要（{SUMMARY_ONLY_NOTE}）",
            snippet=summary[:SNIPPET_LIMIT],
            source_url=source_url,
            chunk_type="repo_summary",
            score=1.0,
            summary_only=True,
        )
    ]


def assign_evidence_ids(
    evidence: dict[str, list[EvidenceHit]],
    *,
    per_dimension_limit: int | None = PROMPT_TOP_K,
    prefix: str = "E",
) -> dict[str, list[EvidenceHit]]:
    """按固定维度顺序分配稳定编号（如 E1, E2, ...），并剔除无有效 http(s) 链接或空文本的片段。"""
    ordered_keys = [
        *DIMENSION_KEYS,
        *(key for key in evidence if key not in DIMENSION_KEYS),
    ]
    used_ids = {
        hit.ev_id.strip().upper()
        for hits in evidence.values()
        for hit in hits
        if hit.ev_id and hit.ev_id.strip()
    }
    assigned_ids: set[str] = set()
    counter = 1
    assigned: dict[str, list[EvidenceHit]] = {}
    for key in ordered_keys:
        if key not in evidence:
            continue
        raw_hits = evidence[key]
        sliced = raw_hits[:per_dimension_limit] if per_dimension_limit is not None else raw_hits
        items: list[EvidenceHit] = []
        for hit in sliced:
            safe_url = sanitize_http_url(hit.source_url)
            if not safe_url or not hit.snippet.strip():
                continue
            existing_id = (hit.ev_id or "").strip()
            normalized_existing = existing_id.upper()
            if existing_id and normalized_existing not in assigned_ids:
                ev_id = existing_id
            else:
                while (
                    f"{prefix}{counter}".upper() in used_ids
                    or f"{prefix}{counter}".upper() in assigned_ids
                ):
                    counter += 1
                ev_id = f"{prefix}{counter}"
                used_ids.add(ev_id.upper())
                counter += 1
            assigned_ids.add(ev_id.upper())
            items.append(replace(hit, source_url=safe_url, ev_id=ev_id))
        assigned[key] = items
    return assigned


def _sort_with_scores(hits: list[EvidenceHit], scores: list[float]) -> list[EvidenceHit]:
    indexed = [
        (
            float(score),
            -index,
            replace(hit, score=round(float(score), 4)),
        )
        for index, (hit, score) in enumerate(zip(hits, scores, strict=True))
    ]
    indexed.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [item[2] for item in indexed]


class DocToolExecutor:
    """search_repo_docs 与 Compare 8 维分治证据检索实现：Qdrant 过滤 + 批量段落重排。"""

    def __init__(
        self,
        *,
        settings: Settings,
        vector: VectorStore,
        embedding: EmbeddingService,
        reranker: RerankClient | None = None,
    ) -> None:
        self._settings = settings
        self._vector = vector
        self._embedding = embedding
        self._reranker = reranker if reranker is not None else RerankClient(settings)
        self.last_rerank_degraded: bool = False

    async def search_repo_docs(
        self,
        *,
        repo_id: int,
        query: str,
        top_k: int = 6,
        chunk_types: list[str] | None = None,
    ) -> list[EvidenceHit]:
        if not repo_id or not query.strip():
            return []
        limit = max(1, min(top_k, 12))
        try:
            vector = await self._embedding.embed_query(query)
            hits = await self._vector.search(
                vector,
                limit=limit,
                query_filter=build_filter(
                    repo_id=repo_id,
                    in_catalog_only=self._settings.catalog_filter_in_catalog,
                    chunk_types=chunk_types or ["readme", "manifest"],
                ),
            )
        except Exception as exc:
            logger.warning("repo_doc_search_failed", repo_id=repo_id, error=type(exc).__name__)
            return []
        return dedupe([to_evidence(hit) for hit in hits])[:limit]

    async def _search_vector_chunks(
        self,
        *,
        repo_id: int,
        dimension: str,
        vector: list[float],
        limit: int,
        chunk_types: list[str],
        summary_only: bool = False,
    ) -> list[EvidenceHit]:
        if not repo_id or not vector:
            return []
        try:
            hits = await self._vector.search(
                vector,
                limit=max(1, limit),
                query_filter=build_filter(
                    repo_id=repo_id,
                    chunk_types=chunk_types,
                    in_catalog_only=self._settings.catalog_filter_in_catalog,
                ),
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning(
                "dimension_search_failed",
                repo_id=repo_id,
                dimension=dimension,
                chunk_types=chunk_types,
                error=type(exc).__name__,
            )
            return []
        return dedupe([to_evidence(hit, summary_only=summary_only) for hit in hits])

    async def _score_candidates(
        self,
        *,
        repo_id: int,
        dimension: str,
        query: str,
        hits: list[EvidenceHit],
        semaphore: asyncio.Semaphore,
    ) -> tuple[list[float] | None, bool]:
        """对单个维度的候选片段执行一次批量 rerank；失败时降级保序并显式标记。"""
        if not hits or self._reranker is None or not getattr(self._reranker, "enabled", False):
            return None, False
        documents = [f"{hit.section}\n{hit.snippet}".strip() for hit in hits]
        try:
            async with semaphore:
                raw_scores = await self._reranker.score(query, documents)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning(
                "dimension_rerank_failed",
                repo_id=repo_id,
                dimension=dimension,
                error=type(exc).__name__,
            )
            return None, True
        try:
            scores = [
                float(raw_scores[i]) if i < len(raw_scores) else 0.0 for i in range(len(hits))
            ]
        except (TypeError, ValueError, IndexError) as exc:
            logger.warning(
                "dimension_rerank_invalid_response",
                repo_id=repo_id,
                dimension=dimension,
                error=type(exc).__name__,
            )
            return None, True
        return scores, False

    async def collect_dimension_evidence(
        self,
        *,
        repo_id: int,
        goal: str,
        repo: dict[str, Any] | None = None,
        top_k: int | None = None,
    ) -> dict[str, list[EvidenceHit]]:
        """按 8 维分治策略批量召回证据。

        一次 embedding，分源检索，每维批量 rerank 取 top-3 并分配 ev_id。
        """
        resolved_repo_id = repo_id or int((repo or {}).get("id") or 0)
        if not resolved_repo_id and not repo:
            self.last_rerank_degraded = False
            return {key: [] for key in DIMENSION_KEYS}

        queries = [f"{goal} {DIMENSION_QUERIES[key]}".strip() for key in DIMENSION_KEYS]
        vectors: list[list[float]] = []
        if resolved_repo_id:
            try:
                vectors = await self._embedding.embed_queries(queries)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning(
                    "dimension_embed_failed",
                    repo_id=resolved_repo_id,
                    error=type(exc).__name__,
                )
                if not repo:
                    self.last_rerank_degraded = False
                    return {key: [] for key in DIMENSION_KEYS}
                vectors = [[] for _ in DIMENSION_KEYS]
        else:
            vectors = [[] for _ in DIMENSION_KEYS]

        summary_only = is_summary_only_repo(self._settings, repo)
        readme_limit = max(README_RECALL_TOP_K, top_k or 0)
        meta_supp_limit = max(METADATA_SUPPLEMENT_TOP_K, top_k or 0)
        rerank_sem = asyncio.Semaphore(RERANK_CONCURRENCY)

        async def one(
            key: str, query: str, vector: list[float]
        ) -> tuple[str, list[EvidenceHit], bool]:
            # 1) license / activity：结构化元数据权威置顶，README/manifest 仅作补充
            if key in METADATA_DIMENSIONS:
                meta_hits = build_metadata_evidence(key, repo)
                supp_hits = await self._search_vector_chunks(
                    repo_id=resolved_repo_id,
                    dimension=key,
                    vector=vector,
                    limit=meta_supp_limit,
                    chunk_types=["readme", "manifest"],
                )
                scores, degraded = await self._score_candidates(
                    repo_id=resolved_repo_id,
                    dimension=key,
                    query=query,
                    hits=supp_hits,
                    semaphore=rerank_sem,
                )
                ranked_supp = (
                    _sort_with_scores(supp_hits, scores) if scores is not None else supp_hits
                )
                merged = dedupe([*meta_hits, *ranked_supp])[:PROMPT_TOP_K]
                if degraded:
                    merged = [replace(hit, rerank_degraded=True) for hit in merged]
                return key, merged, degraded

            # 2) tech_stack / deploy：优先检索 manifest (top 3)，再以 README (top 3) 补充
            if key in MANIFEST_FIRST_DIMENSIONS:
                manifest_hits, readme_hits = await asyncio.gather(
                    self._search_vector_chunks(
                        repo_id=resolved_repo_id,
                        dimension=key,
                        vector=vector,
                        limit=MANIFEST_RECALL_TOP_K,
                        chunk_types=["manifest"],
                    ),
                    self._search_vector_chunks(
                        repo_id=resolved_repo_id,
                        dimension=key,
                        vector=vector,
                        limit=README_SUPPLEMENT_TOP_K,
                        chunk_types=["readme"],
                    ),
                )
                manifest_top = manifest_hits[:MANIFEST_RECALL_TOP_K]
                readme_top = readme_hits[:README_SUPPLEMENT_TOP_K]
                combined = [*manifest_top, *readme_top]
                scores, degraded = await self._score_candidates(
                    repo_id=resolved_repo_id,
                    dimension=key,
                    query=query,
                    hits=combined,
                    semaphore=rerank_sem,
                )
                if scores is not None:
                    m_len = len(manifest_top)
                    ranked_manifest = _sort_with_scores(manifest_top, scores[:m_len])
                    ranked_readme = _sort_with_scores(readme_top, scores[m_len:])
                    merged = dedupe([*ranked_manifest, *ranked_readme])[:PROMPT_TOP_K]
                else:
                    merged = dedupe(combined)[:PROMPT_TOP_K]
                if degraded:
                    merged = [replace(hit, rerank_degraded=True) for hit in merged]
                return key, merged, degraded

            # 3) positioning / features / extensibility / risks：
            #    README (top 8 -> rerank top 3)；summary_only 池无 README 时回退 repo_summary
            readme_hits = await self._search_vector_chunks(
                repo_id=resolved_repo_id,
                dimension=key,
                vector=vector,
                limit=readme_limit,
                chunk_types=["readme"],
            )
            candidates = readme_hits[:readme_limit]
            if not candidates and summary_only:
                summary_hits = await self._search_vector_chunks(
                    repo_id=resolved_repo_id,
                    dimension=key,
                    vector=vector,
                    limit=PROMPT_TOP_K,
                    chunk_types=["repo_summary"],
                    summary_only=True,
                )
                candidates = summary_hits or build_repo_summary_fallback(repo)

            scores, degraded = await self._score_candidates(
                repo_id=resolved_repo_id,
                dimension=key,
                query=query,
                hits=candidates,
                semaphore=rerank_sem,
            )
            ranked = _sort_with_scores(candidates, scores) if scores is not None else candidates
            merged = dedupe(ranked)[:PROMPT_TOP_K]
            if degraded:
                merged = [replace(hit, rerank_degraded=True) for hit in merged]
            return key, merged, degraded

        triples = await asyncio.gather(
            *(
                one(key, query, vector)
                for key, query, vector in zip(DIMENSION_KEYS, queries, vectors, strict=False)
            )
        )
        raw_by_dim = {key: hits for key, hits, _ in triples}
        self.last_rerank_degraded = any(degraded for _, _, degraded in triples)
        return assign_evidence_ids(raw_by_dim, per_dimension_limit=PROMPT_TOP_K)

    async def collect_overview_evidence(
        self,
        *,
        repo_id: int,
        goal: str,
        description: str,
        top_k: int = 4,
        repo: dict[str, Any] | None = None,
    ) -> list[EvidenceHit]:
        query = f"{goal} {description} 项目介绍 架构 overview architecture".strip()
        hits = await self.search_repo_docs(repo_id=repo_id, query=query, top_k=top_k)
        if hits or not is_summary_only_repo(self._settings, repo):
            return hits
        summary_hits = await self.search_repo_docs(
            repo_id=repo_id,
            query=query,
            top_k=min(top_k, PROMPT_TOP_K),
            chunk_types=["repo_summary"],
        )
        if summary_hits:
            return [
                replace(
                    hit,
                    section=(
                        hit.section
                        if SUMMARY_ONLY_NOTE in hit.section
                        else f"{hit.section}（{SUMMARY_ONLY_NOTE}）"
                    ),
                    summary_only=True,
                )
                for hit in summary_hits
            ]
        return build_repo_summary_fallback(repo)

    async def close(self) -> None:
        await self._vector.close()


def dedupe(hits: list[EvidenceHit]) -> list[EvidenceHit]:
    seen: set[str] = set()
    result: list[EvidenceHit] = []
    for hit in hits:
        fingerprint = f"{hit.chunk_type}:{hit.section}:{hit.snippet[:80]}"
        if fingerprint in seen:
            continue
        seen.add(fingerprint)
        result.append(hit)
    return result


def match_evidence(
    cells: list[Any], evidence: dict[str, list[EvidenceHit]]
) -> dict[str, list[EvidenceHit]]:
    """严格按 cell.evidence_ids 校验并映射本维度候选证据；空引用、非法/越界或跨维度引用一律置空。"""
    has_any_id = any(bool((hit.ev_id or "").strip()) for hits in evidence.values() for hit in hits)
    normalized_evidence = (
        evidence if has_any_id else assign_evidence_ids(evidence, per_dimension_limit=None)
    )

    matched: dict[str, list[EvidenceHit]] = {}
    for cell in cells:
        key = str(getattr(cell, "key", "")).strip()
        if key not in normalized_evidence:
            continue
        raw_ids = getattr(cell, "evidence_ids", None)
        if not isinstance(raw_ids, list) or not raw_ids:
            matched[key] = []
            continue

        valid_by_id: dict[str, EvidenceHit] = {}
        for hit in normalized_evidence[key]:
            ev_id = (hit.ev_id or "").strip().upper()
            safe_url = sanitize_http_url(hit.source_url)
            if ev_id and safe_url and hit.snippet.strip():
                valid_by_id[ev_id] = (
                    hit if hit.source_url == safe_url else replace(hit, source_url=safe_url)
                )

        picked: list[EvidenceHit] = []
        seen_ids: set[str] = set()
        invalid = False
        for raw_id in raw_ids:
            if not isinstance(raw_id, str):
                invalid = True
                break
            norm_id = raw_id.strip().upper()
            if not norm_id or norm_id not in valid_by_id:
                invalid = True
                break
            if norm_id in seen_ids:
                continue
            seen_ids.add(norm_id)
            picked.append(valid_by_id[norm_id])

        if invalid or not picked or len(picked) > PROMPT_TOP_K:
            matched[key] = []
        else:
            matched[key] = picked
    return matched
