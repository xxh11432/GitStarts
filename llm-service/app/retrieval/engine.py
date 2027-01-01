"""共享检索运行时：封装 v3 冻结召回链路，提供 chat_fast / match_full 双模式与完整缓存键。

设计约束（方案 3 / 4.1 / 5 W2-1）：
1. 保持 commit 8c1c436 的 v3 RRF 权重、rerank 聚合与最终排序不变；
2. mode="chat_fast" 直接复用 ChatPlan 传入的英文 query / sub_queries / filters，跳过
   parse / rewrite / split 三次 LLM 调用；
3. mode="match_full" 完整走现有 MatchRunner 需求解析、英文改写与子问题拆分链路；
4. 修复 C9 缓存键缺陷：将 pipeline_version、cache_version、user_id、归一化 query、
   全部显式过滤参数、limit、mode 稳定排序后哈希进 cache_key，带过滤条件同样安全命中缓存；
5. RAG_PIPELINE_VERSION=v4 启用独立的分面检索、证据重排与单轮恢复。
"""

from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import re
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Literal

import structlog

from app.clients.backend import BackendClient
from app.clients.llm import LlmNotConfiguredError
from app.clients.redis import CacheClient
from app.clients.rerank import RerankClient
from app.clients.vector import VectorGroup, VectorHit, VectorStore, build_filter
from app.core.budget import TurnBudget
from app.core.config import Settings
from app.graphs.match_graph import (
    MatchError,
    MatchRunner,
    _canonical_category,
    _clamp,
    _dedupe_conditions,
    _dedupe_strings,
    _normalize_languages,
    _normalize_platforms,
    _repo_text,
    apply_anti_domain_penalty,
    build_evidence_aligned_reasons,
    collect_hard_filters,
    fit_candidate,
    normalize_requirement,
    normalize_sub_questions,
    parse_requirement,
)
from app.retrieval.fusion import FusedRepo, facet_weighted_rrf
from app.retrieval.grader import grade_retrieval_results
from app.retrieval.query_analyzer import QuerySpec, analyze_query, query_spec_from_chat_plan
from app.retrieval.rerank_pipeline import build_summary_evidence_doc, rerank_candidates
from app.schemas.match import Candidate, Condition, Requirement
from app.services.embedding import EmbeddingService
from app.services.intent_routing import CatalogIntent, detect_intent
from app.services.llm_gateway import LlmGatewayError, get_llm_gateway
from app.services.query_terms import (
    TERM_ALIASES,
    has_english,
    normalize_keywords,
    normalize_search_query,
)
from app.services.usage import UsageCollector

logger = structlog.get_logger("retrieval.engine")

RetrievalMode = Literal["chat_fast", "match_full"]
DEFAULT_PIPELINE_VERSION = "v3"
_VALID_MODES: frozenset[str] = frozenset({"chat_fast", "match_full"})
_MAX_RETRIEVAL_EVIDENCE = 3
_WHITESPACE_RE = re.compile(r"\s+")
_SPLIT_RE = re.compile(r"[,，/|]")


def _as_str_list(value: Any) -> list[str]:
    if value is None or isinstance(value, bool):
        return []
    if isinstance(value, str):
        return [part.strip() for part in _SPLIT_RE.split(value) if part.strip()]
    if isinstance(value, Sequence):
        result: list[str] = []
        for item in value:
            if item is None or isinstance(item, bool):
                continue
            for part in _SPLIT_RE.split(str(item)):
                cleaned = part.strip()
                if cleaned:
                    result.append(cleaned)
        return result
    return [str(value).strip()] if str(value).strip() else []


def _as_opt_str(value: Any) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    cleaned = str(value).strip()
    return cleaned or None


def _as_opt_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    text = str(value).strip()
    if text.lstrip("-").isdigit():
        return int(text)
    return None


def _as_opt_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in {"true", "1", "yes"}:
            return True
        if lowered in {"false", "0", "no"}:
            return False
    return None


def _normalize_cache_query(query: str) -> str:
    """缓存键 query 归一化：压缩空白并统一小写，同时保留技术符号与中文避免碰撞。"""
    return _WHITESPACE_RE.sub(" ", (query or "").strip()).lower()


def _sorted_unique_ci(values: Sequence[str], *, lower: bool = False) -> list[str]:
    by_key: dict[str, str] = {}
    for item in values:
        cleaned = item.strip()
        if not cleaned:
            continue
        key = cleaned.lower()
        if key not in by_key:
            by_key[key] = key if lower else cleaned
    return [by_key[key] for key in sorted(by_key)]


@dataclass(frozen=True)
class RetrievalFilters:
    """统一显式过滤契约：同时覆盖硬过滤、Must 软判定条件、Catalog V2 路由与排除词。"""

    language: tuple[str, ...] = ()
    platform: tuple[str, ...] = ()
    license: tuple[str, ...] = ()
    pool_type: str | None = None
    track: str | None = None
    category: tuple[str, ...] = ()
    min_stars: int | None = None
    active_within_days: int | None = None
    has_docker_compose: bool | None = None
    exclude: tuple[str, ...] = ()
    difficulty: str | None = None
    in_catalog: bool | None = None

    @classmethod
    def coerce(
        cls,
        filters: RetrievalFilters | Mapping[str, Any] | None = None,
        *,
        language: str | Sequence[str] | None = None,
        platform: str | Sequence[str] | None = None,
        license: str | Sequence[str] | None = None,
        pool_type: str | None = None,
        track: str | None = None,
        category: str | Sequence[str] | None = None,
        min_stars: int | None = None,
        active_within_days: int | None = None,
        has_docker_compose: bool | None = None,
        exclude: Sequence[str] | None = None,
        difficulty: str | None = None,
        in_catalog: bool | None = None,
    ) -> RetrievalFilters:
        raw: dict[str, Any] = {}
        if isinstance(filters, RetrievalFilters):
            raw = {
                "language": list(filters.language),
                "platform": list(filters.platform),
                "license": list(filters.license),
                "pool_type": filters.pool_type,
                "track": filters.track,
                "category": list(filters.category),
                "min_stars": filters.min_stars,
                "active_within_days": filters.active_within_days,
                "has_docker_compose": filters.has_docker_compose,
                "exclude": list(filters.exclude),
                "difficulty": filters.difficulty,
                "in_catalog": filters.in_catalog,
            }
        elif isinstance(filters, Mapping):
            raw = dict(filters)

        def pick(snake: str, camel: str, override: Any) -> Any:
            if override is not None:
                return override
            if snake in raw and raw[snake] is not None:
                return raw[snake]
            return raw.get(camel)

        langs = _normalize_languages(_as_str_list(pick("language", "languages", language)))
        plats = _normalize_platforms(_as_str_list(pick("platform", "platforms", platform)))
        lics = _dedupe_strings(_as_str_list(pick("license", "licenses", license)))
        cats = _dedupe_strings(
            [
                _canonical_category(item)
                for item in _as_str_list(pick("category", "categories", category))
                if item.strip()
            ]
        )
        excl = _dedupe_strings(_as_str_list(pick("exclude", "excludes", exclude)))

        pool_val = _as_opt_str(pick("pool_type", "poolType", pool_type))
        track_val = _as_opt_str(pick("track", "track", track))
        diff_val = _as_opt_str(pick("difficulty", "difficulty", difficulty))

        return cls(
            language=tuple(langs),
            platform=tuple(plats),
            license=tuple(lics),
            pool_type=pool_val.lower() if pool_val else None,
            track=track_val.lower() if track_val else None,
            category=tuple(cats),
            min_stars=_as_opt_int(pick("min_stars", "minStars", min_stars)),
            active_within_days=_as_opt_int(
                pick("active_within_days", "activeWithinDays", active_within_days)
            ),
            has_docker_compose=_as_opt_bool(
                pick("has_docker_compose", "hasDockerCompose", has_docker_compose)
            ),
            exclude=tuple(excl),
            difficulty=diff_val.lower() if diff_val else None,
            in_catalog=_as_opt_bool(pick("in_catalog", "inCatalog", in_catalog)),
        )

    def to_must_conditions(self) -> list[Condition]:
        conditions: list[Condition] = []
        if self.language:
            val: str | list[str] = (
                self.language[0] if len(self.language) == 1 else list(self.language)
            )
            conditions.append(Condition(key="language", value=val))
        if self.platform:
            val = self.platform[0] if len(self.platform) == 1 else list(self.platform)
            conditions.append(Condition(key="platform", value=val))
        if self.license:
            val = self.license[0] if len(self.license) == 1 else list(self.license)
            conditions.append(Condition(key="license", value=val))
        if self.category:
            val = self.category[0] if len(self.category) == 1 else list(self.category)
            conditions.append(Condition(key="category", value=val))
        if self.min_stars is not None:
            conditions.append(Condition(key="min_stars", value=self.min_stars))
        if self.active_within_days is not None:
            conditions.append(Condition(key="active_within_days", value=self.active_within_days))
        return conditions

    def has_catalog_overrides(self) -> bool:
        return any(
            item is not None
            for item in (
                self.pool_type,
                self.track,
                self.difficulty,
                self.has_docker_compose,
                self.in_catalog,
            )
        )

    def to_cache_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "language": _sorted_unique_ci(self.language),
            "platform": _sorted_unique_ci(self.platform, lower=True),
            "license": _sorted_unique_ci(self.license, lower=True),
            "pool_type": self.pool_type,
            "track": self.track,
            "category": _sorted_unique_ci(self.category),
            "min_stars": self.min_stars,
            "active_within_days": self.active_within_days,
            "has_docker_compose": self.has_docker_compose,
            "exclude": _sorted_unique_ci(self.exclude, lower=True),
        }
        if self.difficulty is not None:
            payload["difficulty"] = self.difficulty
        if self.in_catalog is not None:
            payload["in_catalog"] = self.in_catalog
        return payload


def build_retrieval_cache_key(
    *,
    query: str,
    user_id: int = 0,
    filters: RetrievalFilters | Mapping[str, Any] | None = None,
    sub_queries: Sequence[str] | None = None,
    limit: int = 6,
    mode: RetrievalMode = "chat_fast",
    pipeline_version: str = DEFAULT_PIPELINE_VERSION,
    cache_version: str = "v7",
    language: str | Sequence[str] | None = None,
    platform: str | Sequence[str] | None = None,
    license: str | Sequence[str] | None = None,
    pool_type: str | None = None,
    track: str | None = None,
    category: str | Sequence[str] | None = None,
    min_stars: int | None = None,
    active_within_days: int | None = None,
    has_docker_compose: bool | None = None,
    exclude: Sequence[str] | None = None,
    catalog: CatalogIntent | None = None,
    structured: Requirement | None = None,
) -> str:
    """构建稳定检索缓存键（修复 C9：完整编码全部显式过滤参数与检索模式）。"""
    if mode not in _VALID_MODES:
        raise ValueError(f"Unsupported retrieval mode: {mode!r}")

    resolved = RetrievalFilters.coerce(
        filters,
        language=language,
        platform=platform,
        license=license,
        pool_type=pool_type,
        track=track,
        category=category,
        min_stars=min_stars,
        active_within_days=active_within_days,
        has_docker_compose=has_docker_compose,
        exclude=exclude,
    )
    if catalog is not None:
        resolved = RetrievalFilters.coerce(
            resolved,
            pool_type=resolved.pool_type or catalog.pool_type,
            track=resolved.track or catalog.track,
            difficulty=resolved.difficulty or catalog.difficulty,
            has_docker_compose=(
                resolved.has_docker_compose
                if resolved.has_docker_compose is not None
                else catalog.has_docker_compose
            ),
            in_catalog=(
                resolved.in_catalog if resolved.in_catalog is not None else catalog.in_catalog
            ),
        )

    pipeline_norm = (pipeline_version or DEFAULT_PIPELINE_VERSION).strip().lower()
    cache_ver_norm = (cache_version or "v7").strip()
    normalized_query = _normalize_cache_query(query)
    normalized_subq = sorted(
        {_normalize_cache_query(str(item)) for item in (sub_queries or ()) if str(item).strip()}
    )

    fingerprint_obj: dict[str, Any] = {
        "pipeline_version": pipeline_norm,
        "cache_version": cache_ver_norm,
        "mode": mode,
        "user_id": int(user_id),
        "query": normalized_query,
        "sub_queries": normalized_subq,
        "filters": resolved.to_cache_dict(),
        "limit": max(1, int(limit)),
    }
    if catalog is not None and catalog.rank_type:
        fingerprint_obj["rank_type"] = catalog.rank_type
    if structured is not None:
        fingerprint_obj["structured"] = structured.model_dump()

    serialized = json.dumps(fingerprint_obj, ensure_ascii=False, sort_keys=True)
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:32]
    return f"retrieval:{pipeline_norm}:{cache_ver_norm}:{mode}:{int(user_id)}:{digest}"


@dataclass(frozen=True)
class RetrievalRequest:
    """传递给各版本检索管线处理器的标准化请求上下文。"""

    query: str
    user_id: int
    mode: RetrievalMode
    pipeline_version: str
    limit: int
    filters: RetrievalFilters
    catalog: CatalogIntent
    structured_query_en: str | None = None
    sub_queries: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    structured: Requirement | None = None
    start_ev_index: int = 1


@dataclass
class RetrievalDiagnostics:
    """检索诊断元数据（供 ChatGraph v2、HarnessTrace 与评测使用）。"""

    pipeline_version: str = DEFAULT_PIPELINE_VERSION
    mode: RetrievalMode = "chat_fast"
    cache_key: str = ""
    cache_hit: bool = False
    rerank_degraded: bool = False
    vector_failed: bool = False
    degraded: bool = False
    took_ms: int = 0
    ev_ids: list[str] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    recall_stats: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "pipeline_version": self.pipeline_version,
            "mode": self.mode,
            "cache_key": self.cache_key,
            "cache_hit": self.cache_hit,
            "rerank_degraded": self.rerank_degraded,
            "vector_failed": self.vector_failed,
            "degraded": self.degraded,
            "took_ms": self.took_ms,
            "ev_ids": list(self.ev_ids),
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "recall_stats": dict(self.recall_stats),
        }


@dataclass
class RetrievalResult:
    """共享检索输出契约：候选列表 + 结构化需求 + 显式诊断字段。"""

    candidates: list[dict[str, Any]]
    requirement: Requirement
    pipeline_version: str = DEFAULT_PIPELINE_VERSION
    mode: RetrievalMode = "chat_fast"
    cache_key: str = ""
    cache_hit: bool = False
    rerank_degraded: bool = False
    took_ms: int = 0
    ev_ids: list[str] = field(default_factory=list)
    diagnostics: RetrievalDiagnostics = field(default_factory=RetrievalDiagnostics)

    def to_dict(self) -> dict[str, Any]:
        return {
            "candidates": self.candidates,
            "requirement": self.requirement.model_dump(),
            "pipeline_version": self.pipeline_version,
            "mode": self.mode,
            "cache_key": self.cache_key,
            "cache_hit": self.cache_hit,
            "rerank_degraded": self.rerank_degraded,
            "took_ms": self.took_ms,
            "ev_ids": list(self.ev_ids),
            "diagnostics": self.diagnostics.to_dict(),
        }


@dataclass
class _PipelineRawOutput:
    candidates: list[dict[str, Any]]
    requirement: Requirement
    rerank_degraded: bool = False
    vector_failed: bool = False
    tokens_in: int = 0
    tokens_out: int = 0
    recall_stats: dict[str, Any] = field(default_factory=dict)


PipelineHandler = Callable[[RetrievalRequest], Awaitable[RetrievalResult]]


def _assign_ev_ids(
    candidates: list[dict[str, Any]],
    *,
    start_index: int = 1,
    v4_requirement: Requirement | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """按候选与证据顺序分配稳定递增 ev_id（E1, E2, ...），不修改输入字典。"""
    next_idx = max(1, int(start_index))
    ev_ids: list[str] = []
    cloned: list[dict[str, Any]] = []
    for item in candidates:
        cand = copy.deepcopy(item)
        raw_evidence = cand.get("evidence")
        if isinstance(raw_evidence, list):
            enriched: list[dict[str, Any]] = []
            for ev in raw_evidence:
                if not isinstance(ev, Mapping):
                    continue
                # v4 aligns each candidate independently, including on cache replay.
                used = len(enriched) if v4_requirement is not None else len(ev_ids)
                if used >= _MAX_RETRIEVAL_EVIDENCE:
                    break
                ev_id = f"E{next_idx}"
                next_idx += 1
                ev_ids.append(ev_id)
                ev_dict = dict(ev)
                ev_dict["ev_id"] = ev_id
                ev_dict["evId"] = ev_id
                ev_dict.setdefault("chunk_type", str(ev_dict.get("chunkType") or "readme"))
                enriched.append(ev_dict)
            cand["evidence"] = enriched
        if v4_requirement is not None:
            checks = build_evidence_aligned_reasons(v4_requirement, cand, cand.get("evidence", []))
            cand["conditions"] = checks
            cand["reasons"] = [
                f"{c['key']}={c['value']} · {c['status']}"
                + (f" [{c['ev_id']}]" if c["ev_id"] else "")
                + (f" {c['snippet']}" if c["snippet"] else "")
                for c in checks
            ]
        cloned.append(cand)
    return cloned, ev_ids


def _enrich_chunk_types(candidate_dict: dict[str, Any], hits: list[VectorHit]) -> dict[str, Any]:
    """把原始 VectorHit 的 chunk_type 对齐回 Candidate 序列化证据项。"""
    raw_evidence = candidate_dict.get("evidence")
    if not isinstance(raw_evidence, list) or not raw_evidence:
        return candidate_dict

    hit_types: dict[tuple[str, str], str] = {}
    for hit in hits:
        section = hit.section or "README"
        prefix = hit.content[:60]
        hit_types.setdefault((section, prefix), hit.chunk_type or "readme")

    for ev in raw_evidence:
        if not isinstance(ev, dict):
            continue
        key = (str(ev.get("section") or "README"), str(ev.get("snippet") or "")[:60])
        chunk_type = hit_types.get(key, "readme")
        ev["chunk_type"] = chunk_type
    return candidate_dict


def _is_excluded_repo(
    full_name: str,
    repo: dict[str, Any],
    hits: list[VectorHit],
    excluded_lower: list[str],
) -> bool:
    blob = _repo_text(repo, hits)
    lowered_name = full_name.lower()
    repo_license = str(repo.get("license") or "").strip().lower()
    return any(
        word in blob or word in lowered_name or (repo_license and word == repo_license)
        for word in excluded_lower
    )


def _matches_explicit_filters(repo: Mapping[str, Any], filters: RetrievalFilters) -> bool:
    """Apply ChatPlan's explicit filters to hydrated records.

    The legacy match runner reports soft condition misses in its candidate list.
    ``chat_fast`` receives already-decided filters, so it must remove known
    mismatches before returning those candidates.
    """

    def values(*keys: str) -> list[str]:
        for key in keys:
            value = repo.get(key)
            if value is not None:
                return _as_str_list(value)
        return []

    def matches_any(expected: Sequence[str], *keys: str) -> bool:
        if not expected:
            return True
        actual = {item.lower() for item in values(*keys)}
        return not actual or any(item.lower() in actual for item in expected)

    if not matches_any(filters.language, "language", "languages"):
        return False
    if not matches_any(filters.platform, "platform", "platforms"):
        return False
    if not matches_any(filters.license, "license", "licenses"):
        return False
    if filters.category and not matches_any(filters.category, "category", "categories"):
        return False

    stars = _as_opt_int(repo.get("stars", repo.get("stargazersCount")))
    if filters.min_stars is not None and stars is not None and stars < filters.min_stars:
        return False
    if filters.has_docker_compose is not None:
        compose = repo.get("hasDockerCompose")
        if compose is None:
            compose = (repo.get("localSignals") or {}).get("hasDockerCompose")
        if compose is not None and bool(compose) != filters.has_docker_compose:
            return False
    if filters.active_within_days is not None:
        pushed = repo.get("pushedAt") or repo.get("updatedAt")
        if pushed:
            try:
                from datetime import UTC, datetime, timedelta

                stamp = str(pushed).replace("Z", "+00:00")
                parsed = datetime.fromisoformat(stamp)
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=UTC)
                cutoff = datetime.now(UTC) - timedelta(days=filters.active_within_days)
                if parsed < cutoff:
                    return False
            except (TypeError, ValueError):
                pass
    return True



@dataclass
class _V4Pool:
    rows: list[FusedRepo] = field(default_factory=list)
    repos: dict[str, dict[str, Any]] = field(default_factory=dict)
    hits: dict[str, list[VectorHit]] = field(default_factory=dict)
    failed: list[str] = field(default_factory=list)


def _v4_constraints(
    spec: QuerySpec,
    ctx: RetrievalRequest,
    degraded: bool,
) -> tuple[RetrievalFilters, Requirement]:
    base = ctx.structured or Requirement(goal=ctx.query[:500])
    values = {**spec.hard_filters.model_dump(), **spec.soft_prefs.model_dump()}
    values.update({c.key: c.value for c in [*base.should, *base.must] if c.key in values})
    for key, value in asdict(ctx.filters).items():
        if value is not None and value != ():
            values[key] = value
    for key in ("track", "pool_type", "has_docker_compose"):
        if values.get(key) is None:
            values[key] = getattr(ctx.catalog, key)
    exclude = _dedupe_strings([*ctx.filters.exclude, *base.exclude, *spec.exclude])
    filters = replace(RetrievalFilters.coerce(values), exclude=tuple(exclude))
    conditions = filters.to_must_conditions()
    for key in ("pool_type", "track", "has_docker_compose"):
        if (value := getattr(filters, key)) is not None:
            conditions.append(Condition(key=key, value=value))
    hard_keys = set(type(spec.hard_filters).model_fields)
    existing = {c.key for c in base.must + base.should}
    added = [c for c in conditions if c.key not in existing]
    requirement = base.model_copy(
        update={
            "search_query": spec.core_query_en,
            "sub_questions": spec.facet_queries_en,
            "keywords": spec.keywords_en,
            "exclude": list(filters.exclude)[:10],
            "must": [*base.must, *(c for c in added if c.key in hard_keys)][:10],
            "should": [*base.should, *(c for c in added if c.key not in hard_keys)][:10],
            "degraded": base.degraded or degraded,
        }
    )
    return filters, requirement


def _expand_query(spec: QuerySpec) -> str:
    aliases = {
        "monitoring": "observability",
        "alerting": "alerts",
        "backlinks": "bidirectional links",
        "ssh tunnel": "port forwarding",
        "restart containers": "container restart",
        "self-hosted": "on-premises",
        "notes": "note taking",
        "dashboard": "visualization",
    }
    text = " ".join([spec.core_query_en, *spec.keywords_en, *spec.facet_queries_en]).lower()
    extra = [syn for term, syn in aliases.items() if term in text]
    extra.extend(TERM_ALIASES[term] for term in spec.keywords_raw if term in TERM_ALIASES)
    return " ".join(dict.fromkeys([*extra, *spec.keywords_en, spec.core_query_en]))[:300]


class RetrievalEngine:
    """共享检索运行时：统一托管缓存键、chat_fast/match_full 双模式与 v3/v4 分派。"""

    def __init__(
        self,
        *,
        settings: Settings,
        backend: BackendClient,
        vector: VectorStore,
        embedding: EmbeddingService,
        llm: Any = None,
        cache: CacheClient | None = None,
        reranker: RerankClient | None = None,
        pipeline_version: str | None = None,
        pipelines: Mapping[str, PipelineHandler] | None = None,
    ) -> None:
        self._settings = settings
        self._backend = backend
        self._vector = vector
        self._embedding = embedding
        self._llm = llm
        self._cache = cache
        self._reranker = reranker
        configured_version = (
            pipeline_version
            or getattr(settings, "rag_pipeline_version", "v3")
            or DEFAULT_PIPELINE_VERSION
        )
        self._pipeline_version = str(configured_version).strip().lower()
        self.enable_anti_domain_penalty: bool = False
        self.budget: TurnBudget | None = None
        self._custom_pipelines: dict[str, PipelineHandler] = {
            str(ver).strip().lower(): handler for ver, handler in (pipelines or {}).items()
        }

    @property
    def pipeline_version(self) -> str:
        return self._pipeline_version

    def register_pipeline(self, version: str, handler: PipelineHandler) -> None:
        """注册自定义检索管线（供 Wave 4 RAG v4 或 A/B 实验注入）。"""
        key = version.strip().lower()
        if not key:
            raise ValueError("pipeline version cannot be empty")
        self._custom_pipelines[key] = handler

    def resolve_pipeline_version(self, override: str | None = None) -> str:
        if override and override.strip():
            return override.strip().lower()
        return self._pipeline_version

    async def retrieve(
        self,
        *,
        query: str = "",
        user_id: int = 0,
        mode: RetrievalMode = "chat_fast",
        structured_query_en: str | None = None,
        sub_queries: Sequence[str] | None = None,
        keywords: Sequence[str] | None = None,
        filters: RetrievalFilters | Mapping[str, Any] | None = None,
        structured: Requirement | None = None,
        catalog: CatalogIntent | None = None,
        limit: int | None = None,
        pipeline_version: str | None = None,
        start_ev_index: int = 1,
    ) -> RetrievalResult:
        if mode not in _VALID_MODES:
            raise ValueError(f"Unsupported retrieval mode: {mode!r}")

        started = time.perf_counter()
        effective_limit = max(1, min(int(limit or self._settings.match_limit_default), 10))
        effective_pipeline = self.resolve_pipeline_version(pipeline_version)
        resolved_filters = RetrievalFilters.coerce(filters)
        intent = self._resolve_catalog_intent(
            mode=mode,
            query=query,
            filters=resolved_filters,
            catalog=catalog,
        )

        cache_query = (
            (structured_query_en or query)
            if mode == "chat_fast"
            else (
                query
                or ((structured.search_query or structured.goal) if structured is not None else "")
            )
        )
        effective_subq = (
            tuple(str(item) for item in sub_queries if str(item).strip())
            if sub_queries is not None
            else (tuple(structured.sub_questions) if structured is not None else ())
        )
        builtin_v4 = effective_pipeline == "v4" and "v4" not in self._custom_pipelines
        if builtin_v4:
            cache_query = json.dumps(
                [cache_query, query, list(keywords or ()), self.enable_anti_domain_penalty],
                ensure_ascii=False,
            )
        cache_key = build_retrieval_cache_key(
            query=cache_query,
            user_id=user_id,
            filters=resolved_filters,
            sub_queries=effective_subq,
            limit=effective_limit,
            mode=mode,
            pipeline_version=effective_pipeline,
            cache_version=self._settings.match_cache_version,
            catalog=intent,
            structured=structured,
        )

        if self._cache is not None:
            cached = await self._cache.get_json(cache_key)
            if cached and isinstance(cached.get("candidates"), list):
                req_obj = Requirement.model_validate(cached.get("requirement") or {})
                if builtin_v4 and cached.get("recall_stats", {}).get("recovery") == "relax_soft":
                    intent = replace(intent, has_docker_compose=None)
                visible = [
                    item
                    for item in cached["candidates"]
                    if isinstance(item, dict) and intent.accepts(item.get("repo") or {})
                ][:effective_limit]
                numbered_candidates, ev_ids = _assign_ev_ids(
                    visible,
                    start_index=start_ev_index,
                    v4_requirement=req_obj if builtin_v4 else None,
                )
                took_ms = max(0, int((time.perf_counter() - started) * 1000))
                rerank_degraded = bool(cached.get("rerank_degraded"))
                degraded = bool(req_obj.degraded or rerank_degraded)
                diagnostics = RetrievalDiagnostics(
                    pipeline_version=effective_pipeline,
                    mode=mode,
                    cache_key=cache_key,
                    cache_hit=True,
                    rerank_degraded=rerank_degraded,
                    vector_failed=bool(cached.get("vector_failed")),
                    degraded=degraded,
                    took_ms=took_ms,
                    ev_ids=ev_ids,
                    tokens_in=0,
                    tokens_out=0,
                    recall_stats=dict(cached.get("recall_stats") or {}),
                )
                logger.info(
                    "retrieval_cache_hit",
                    pipeline_version=effective_pipeline,
                    mode=mode,
                    candidates=len(numbered_candidates),
                    rerank_degraded=rerank_degraded,
                    took_ms=took_ms,
                )
                return RetrievalResult(
                    candidates=numbered_candidates,
                    requirement=req_obj,
                    pipeline_version=effective_pipeline,
                    mode=mode,
                    cache_key=cache_key,
                    cache_hit=True,
                    rerank_degraded=rerank_degraded,
                    took_ms=took_ms,
                    ev_ids=ev_ids,
                    diagnostics=diagnostics,
                )

        req_ctx = RetrievalRequest(
            query=query.strip(),
            user_id=user_id,
            mode=mode,
            pipeline_version=effective_pipeline,
            limit=effective_limit,
            filters=resolved_filters,
            catalog=intent,
            structured_query_en=(structured_query_en.strip() if structured_query_en else None),
            sub_queries=effective_subq,
            keywords=tuple(str(item) for item in (keywords or ()) if str(item).strip()),
            structured=structured,
            start_ev_index=start_ev_index,
        )

        custom_handler = self._custom_pipelines.get(effective_pipeline)
        if custom_handler is not None:
            custom_res = await custom_handler(req_ctx)
            return await self._finalize_custom_result(
                custom_res,
                req_ctx=req_ctx,
                cache_key=cache_key,
                started=started,
            )

        if effective_pipeline == "v3":
            raw_out = await self._run_v3(req_ctx)
        elif effective_pipeline == "v4":
            raw_out = await self._run_v4(req_ctx)
        else:
            raise ValueError(f"Unknown RAG pipeline version: {effective_pipeline!r}")

        if (
            self._cache is not None
            and raw_out.candidates
            and not (builtin_v4 and raw_out.requirement.degraded)
        ):
            cache_payload: dict[str, Any] = {
                "requirement": raw_out.requirement.model_dump(),
                "candidates": raw_out.candidates,
                "pipeline_version": effective_pipeline,
                "mode": mode,
                "rerank_degraded": raw_out.rerank_degraded,
                "vector_failed": raw_out.vector_failed,
                "recall_stats": raw_out.recall_stats,
            }
            await self._cache.set_json(
                cache_key,
                cache_payload,
                self._settings.match_cache_ttl_seconds,
            )

        numbered_candidates, ev_ids = _assign_ev_ids(
            raw_out.candidates,
            start_index=start_ev_index,
            v4_requirement=raw_out.requirement if builtin_v4 else None,
        )
        took_ms = max(0, int((time.perf_counter() - started) * 1000))
        degraded = bool(raw_out.requirement.degraded or raw_out.rerank_degraded)
        diagnostics = RetrievalDiagnostics(
            pipeline_version=effective_pipeline,
            mode=mode,
            cache_key=cache_key,
            cache_hit=False,
            rerank_degraded=raw_out.rerank_degraded,
            vector_failed=raw_out.vector_failed,
            degraded=degraded,
            took_ms=took_ms,
            ev_ids=ev_ids,
            tokens_in=raw_out.tokens_in,
            tokens_out=raw_out.tokens_out,
            recall_stats=raw_out.recall_stats,
        )
        logger.info(
            "retrieval_completed",
            pipeline_version=effective_pipeline,
            mode=mode,
            cache_hit=False,
            candidates=len(numbered_candidates),
            ev_count=len(ev_ids),
            rerank_degraded=raw_out.rerank_degraded,
            took_ms=took_ms,
        )
        return RetrievalResult(
            candidates=numbered_candidates,
            requirement=raw_out.requirement,
            pipeline_version=effective_pipeline,
            mode=mode,
            cache_key=cache_key,
            cache_hit=False,
            rerank_degraded=raw_out.rerank_degraded,
            took_ms=took_ms,
            ev_ids=ev_ids,
            diagnostics=diagnostics,
        )

    def _resolve_catalog_intent(
        self,
        *,
        mode: RetrievalMode,
        query: str,
        filters: RetrievalFilters,
        catalog: CatalogIntent | None,
    ) -> CatalogIntent:
        if catalog is not None:
            return CatalogIntent(
                pool_type=filters.pool_type or catalog.pool_type,
                track=filters.track or catalog.track,
                difficulty=filters.difficulty or catalog.difficulty,
                has_docker_compose=(
                    filters.has_docker_compose
                    if filters.has_docker_compose is not None
                    else catalog.has_docker_compose
                ),
                in_catalog=(
                    filters.in_catalog if filters.in_catalog is not None else catalog.in_catalog
                ),
                rank_type=catalog.rank_type,
            )

        if mode == "chat_fast":
            # chat_fast 由上层 ChatPlan 单一权威路由控制，禁止 detect_intent 硬劫持为榜单
            return CatalogIntent(
                pool_type=filters.pool_type,
                track=filters.track,
                difficulty=filters.difficulty,
                has_docker_compose=filters.has_docker_compose,
                in_catalog=filters.in_catalog,
                rank_type=None,
            )

        detected = detect_intent(query)
        if not filters.has_catalog_overrides():
            return detected
        return CatalogIntent(
            pool_type=filters.pool_type or detected.pool_type,
            track=filters.track or detected.track,
            difficulty=filters.difficulty or detected.difficulty,
            has_docker_compose=(
                filters.has_docker_compose
                if filters.has_docker_compose is not None
                else detected.has_docker_compose
            ),
            in_catalog=(
                filters.in_catalog if filters.in_catalog is not None else detected.in_catalog
            ),
            rank_type=detected.rank_type,
        )

    def _build_chat_fast_requirement(self, req_ctx: RetrievalRequest) -> Requirement:
        """0-LLM 构造 Requirement：直接复用 ChatPlan 结构化英文查询与过滤参数。"""
        base = (
            normalize_requirement(req_ctx.structured, req_ctx.query)
            if req_ctx.structured is not None
            else Requirement(goal=req_ctx.query[:200])
        )
        search_query = normalize_search_query(req_ctx.structured_query_en or "")
        if not search_query and base.search_query:
            search_query = normalize_search_query(base.search_query)
        if not search_query and req_ctx.query:
            search_query = normalize_search_query(req_ctx.query)
        if not search_query and req_ctx.sub_queries:
            for item in req_ctx.sub_queries:
                candidate_q = normalize_search_query(item)
                if candidate_q and has_english(candidate_q):
                    search_query = candidate_q
                    break

        sub_questions = normalize_sub_questions(
            list(req_ctx.sub_queries) or list(base.sub_questions),
            search_query,
        )
        keywords = (
            normalize_keywords(list(req_ctx.keywords), limit=6)
            if req_ctx.keywords
            else list(base.keywords)
        )
        merged_must = _dedupe_conditions([*base.must, *req_ctx.filters.to_must_conditions()])
        merged_exclude = _dedupe_strings([*base.exclude, *req_ctx.filters.exclude])

        return base.model_copy(
            update={
                "search_query": search_query,
                "sub_questions": sub_questions,
                "keywords": keywords,
                "must": merged_must,
                "exclude": merged_exclude,
            }
        )

    async def _build_match_full_requirement(
        self, runner: MatchRunner, req_ctx: RetrievalRequest
    ) -> Requirement:
        """完整 MatchRunner 需求解析链路：parse -> merge filters -> rewrite_en -> split。"""
        text = req_ctx.query
        if req_ctx.structured is not None:
            requirement = normalize_requirement(req_ctx.structured, text)
        elif self._llm is not None and text:
            requirement = await parse_requirement(self._llm, text, usage=runner._usage)
        else:
            requirement = Requirement(goal=text[:200])

        # MatchRunner.retrieve_candidates appends its explicit arguments in this
        # historical order.  Keep that order so match_full remains byte-for-byte
        # compatible with the v3 requirement object.
        ordered_must: list[Condition] = []
        if req_ctx.filters.language:
            ordered_must.append(Condition(key="language", value=req_ctx.filters.language[0]))
        if req_ctx.filters.license:
            ordered_must.append(Condition(key="license", value=req_ctx.filters.license[0]))
        if req_ctx.filters.min_stars is not None:
            ordered_must.append(Condition(key="min_stars", value=req_ctx.filters.min_stars))
        if req_ctx.filters.platform:
            ordered_must.append(Condition(key="platform", value=req_ctx.filters.platform[0]))
        if req_ctx.filters.category:
            ordered_must.append(
                Condition(
                    key="category",
                    value=(
                        req_ctx.filters.category[0]
                        if len(req_ctx.filters.category) == 1
                        else list(req_ctx.filters.category)
                    ),
                )
            )
        if req_ctx.filters.active_within_days is not None:
            ordered_must.append(
                Condition(
                    key="active_within_days",
                    value=req_ctx.filters.active_within_days,
                )
            )
        if ordered_must:
            requirement = requirement.model_copy(
                update={"must": _dedupe_conditions([*requirement.must, *ordered_must])}
            )
        if req_ctx.filters.exclude:
            requirement = requirement.model_copy(
                update={
                    "exclude": _dedupe_strings([*requirement.exclude, *req_ctx.filters.exclude])
                }
            )
        if req_ctx.structured_query_en and not requirement.search_query:
            normalized_en = normalize_search_query(req_ctx.structured_query_en)
            if normalized_en:
                requirement = requirement.model_copy(update={"search_query": normalized_en})
        if req_ctx.sub_queries and not requirement.sub_questions:
            cleaned_sub = normalize_sub_questions(
                list(req_ctx.sub_queries), requirement.search_query
            )
            if cleaned_sub:
                requirement = requirement.model_copy(update={"sub_questions": cleaned_sub})
        if req_ctx.keywords and not requirement.keywords:
            requirement = requirement.model_copy(
                update={"keywords": normalize_keywords(list(req_ctx.keywords), limit=6)}
            )

        requirement = await runner._ensure_english_query(requirement, text)
        requirement = await runner._ensure_sub_questions(requirement)
        return requirement

    async def _run_v3(self, req_ctx: RetrievalRequest) -> _PipelineRawOutput:
        """v3 冻结召回与重排流水线：与 MatchRunner 保持 100% 排序一致。"""
        runner = MatchRunner(
            settings=self._settings,
            backend=self._backend,
            vector=self._vector,
            embedding=self._embedding,
            llm=self._llm if req_ctx.mode == "match_full" else None,
            cache=None,
            reranker=self._reranker,
        )
        if req_ctx.mode == "chat_fast":
            requirement = self._build_chat_fast_requirement(req_ctx)
            raw_for_recall = req_ctx.structured_query_en or req_ctx.query
        else:
            requirement = await self._build_match_full_requirement(runner, req_ctx)
            raw_for_recall = req_ctx.query

        hard_filters = collect_hard_filters(requirement)
        recall = await runner._recall(
            requirement,
            raw_for_recall,
            hard_filters,
            req_ctx.catalog,
        )
        candidates = recall.candidates
        if recall.vector_failed and not candidates:
            raise MatchError("向量检索不可用，且关键词检索无结果", code="backend_unavailable")

        excluded = [word.lower() for word in requirement.exclude if word.strip()]
        if excluded:
            candidates = {
                name: item
                for name, item in candidates.items()
                if not _is_excluded_repo(name, item[0], item[2], excluded)
            }

        if req_ctx.mode == "chat_fast":
            candidates = {
                name: item
                for name, item in candidates.items()
                if _matches_explicit_filters(item[0], req_ctx.filters)
            }

        preliminary = sorted(candidates.values(), key=lambda item: item[1], reverse=True)
        scored: list[tuple[float, Candidate, list[VectorHit]]] = []
        for repo, semantic, hits in preliminary:
            candidate = fit_candidate(
                repo=repo,
                semantic=semantic,
                requirement=requirement,
                evidence_hits=hits,
            )
            scored.append((_clamp(semantic), candidate, hits))
        scored.sort(key=lambda item: (item[0], item[1].breakdown.semantic), reverse=True)
        top_items = scored[: req_ctx.limit]

        runner._record_recall_stats(
            recall,
            pool_size=len(candidates),
            final_count=len(top_items),
        )

        payloads = [
            _enrich_chunk_types(candidate.model_dump(by_alias=True), hits)
            for _, candidate, hits in top_items
        ]
        return _PipelineRawOutput(
            candidates=payloads,
            requirement=requirement,
            rerank_degraded=recall.rerank_degraded,
            vector_failed=recall.vector_failed,
            tokens_in=runner.tokens_in,
            tokens_out=runner.tokens_out,
            recall_stats=dict(runner.recall_stats),
        )

    async def _v4_pool(
        self,
        ctx: RetrievalRequest,
        spec: QuerySpec,
        filters: RetrievalFilters,
        *,
        deep: bool = False,
    ) -> _V4Pool:
        pool = _V4Pool()
        intent = replace(
            ctx.catalog,
            pool_type=filters.pool_type,
            track=filters.track,
            has_docker_compose=filters.has_docker_compose,
        )
        catalog_only = self._settings.catalog_filter_in_catalog
        v2 = catalog_only or self._settings.qdrant_collection != "repo_chunks"
        params = intent.backend_params(catalog_only)
        for key in ("language", "platform", "license", "category"):
            values = getattr(filters, key)
            if len(values) == 1:
                params[key] = values[0]
        if filters.min_stars is not None:
            params["min_stars"] = filters.min_stars
        terms = [*spec.keywords_en, *spec.keywords_raw]
        queries = [spec.core_query_en, *spec.facet_queries_en]
        if deep:
            expanded = _expand_query(spec)
            terms.insert(0, expanded)
            if expanded not in queries:
                queries.append(expanded)
        names = re.findall(
            r"(?<![\w.-])([A-Za-z0-9][\w-]{0,38}/[A-Za-z0-9_.-]+)",
            " ".join([ctx.query, spec.core_query_en, *spec.keywords_raw]),
            re.ASCII,
        )
        names = list(dict.fromkeys(n.rstrip(".") for n in names))[:5]

        async def safe[T](channel: str, call: Awaitable[list[T]]) -> list[T]:
            try:
                return await call
            except Exception as exc:
                pool.failed.append(channel)
                logger.warning("v4_recall_failed", channel=channel, error=type(exc).__name__)
                return []

        async def dense() -> list[list[VectorGroup]]:
            runner = MatchRunner(
                settings=self._settings,
                backend=self._backend,
                vector=self._vector,
                embedding=self._embedding,
                llm=None,
            )
            vectors = dict(await runner._embed_queries(queries))
            if len(vectors) != len(set(queries)):
                pool.failed.append("embedding")

            async def search(query: str, summary: bool) -> list[VectorGroup]:
                if query not in vectors:
                    return []
                types = ["repo_summary"] if summary else ["readme", "manifest"]
                query_filter = build_filter(
                    languages=list(filters.language),
                    platforms=list(filters.platform),
                    licenses=list(filters.license),
                    min_stars=filters.min_stars,
                    category=params.get("category"),
                    chunk_types=types,
                    in_catalog_only=catalog_only,
                    **(intent.vector_params() if v2 else {}),
                )
                return await safe(
                    "summary" if summary else "chunks",
                    self._vector.search_groups(
                        vectors[query],
                        limit=60 if summary else (80 if deep else 40),
                        group_size=1 if summary else 2,
                        query_filter=query_filter,
                    ),
                )

            return await asyncio.gather(
                search(queries[0], True), *(search(q, False) for q in queries)
            )

        async def exact() -> list[dict[str, Any]]:
            if not names:
                return []
            return await safe("exact", self._backend.get_repos_batch(names))

        async def structured() -> list[dict[str, Any]]:
            if not params.keys() - {"in_catalog"}:
                return []
            return await safe("catalog", self._backend.search_repos(q=None, limit=60, **params))

        groups, lexical, direct, catalog = await asyncio.gather(
            dense(),
            safe(
                "bm25",
                self._backend.search_repos(
                    q=" ".join(_dedupe_strings(terms)) or spec.core_query_en,
                    limit=60,
                    **params,
                ),
            ),
            exact(),
            structured(),
        )
        by_name: dict[str, list[VectorHit]] = {}
        for channel in groups:
            for group in channel:
                by_name.setdefault(group.full_name, []).extend(group.hits)
        for name, hits in by_name.items():
            distinct = {}
            for hit in sorted(hits, key=lambda h: h.score, reverse=True):
                distinct.setdefault((hit.chunk_type, hit.section, hit.content), hit)
            pool.hits[name] = sorted(
                distinct.values(), key=lambda h: h.chunk_type == "repo_summary"
            )

        def accepted(repos: list[dict[str, Any]]) -> list[str]:
            return [r["fullName"] for r in repos if r.get("fullName") and intent.accepts(r)]

        summary, chunks, *facets = [[g.full_name for g in channel] for channel in groups]
        rows = facet_weighted_rrf(
            summary,
            facets,
            chunks,
            accepted(lexical),
            catalog=accepted(catalog),
            exact=[n for n in accepted(direct) if n in names],
        )
        pool.repos = {r["fullName"]: r for r in [*catalog, *lexical, *direct] if r.get("fullName")}
        # Hydrate only as far as needed, respecting the backend's 100-name cap.
        excluded = [term.lower() for term in filters.exclude]
        for start in range(0, len(rows), 100):
            batch = rows[start : start + 100]
            missing = [r.full_name for r in batch if r.full_name not in pool.repos]
            if missing:
                records = await safe("hydrate", self._backend.get_repos_batch(missing))
                pool.repos.update({r["fullName"]: r for r in records if r.get("fullName")})
            for row in batch:
                name = row.full_name
                repo = pool.repos.get(name)
                if (
                    not repo
                    or not intent.accepts(repo)
                    or not _matches_explicit_filters(repo, filters)
                    or _is_excluded_repo(name, repo, pool.hits.get(name, []), excluded)
                    or any(word in (repo.get("repoSummary") or "").lower() for word in excluded)
                ):
                    continue
                pool.rows.append(row)
                if len(pool.rows) >= self._settings.match_recall_limit:
                    return pool
        return pool

    async def _run_v4(self, req_ctx: RetrievalRequest) -> _PipelineRawOutput:
        ctx = req_ctx
        usage = UsageCollector()
        budget = self.budget or TurnBudget.from_seconds(
            self._settings.chat_retrieve_timeout_seconds
            if ctx.mode == "chat_fast"
            else self._settings.request_timeout_seconds
        )
        base = ctx.structured or Requirement()
        plan = {
            "query": ctx.query or base.goal,
            "structured_query_en": ctx.structured_query_en or base.search_query,
            "sub_queries": ctx.sub_queries,
            "keywords": ctx.keywords or base.keywords,
        }
        analysis_failed = False
        if ctx.mode == "chat_fast" or ctx.structured is not None:
            spec = query_spec_from_chat_plan(plan)
        else:
            try:
                spec = await analyze_query(
                    ctx.query, gateway=get_llm_gateway(self._settings), budget=budget, usage=usage
                )
            except (LlmGatewayError, LlmNotConfiguredError, ValueError):
                analysis_failed = True
                spec = query_spec_from_chat_plan(plan)
        filters, requirement = _v4_constraints(spec, ctx, analysis_failed)
        max_chars = getattr(self._settings, "rerank_doc_max_chars", 1000)

        async def run_once(active: RetrievalFilters, *, deep: bool = False):
            pool = await self._v4_pool(ctx, spec, active, deep=deep)
            docs = [
                build_summary_evidence_doc(
                    pool.repos[r.full_name], pool.hits.get(r.full_name, []), max_chars
                )
                for r in pool.rows
            ]
            result = await rerank_candidates(self._reranker, spec, pool.rows, docs)
            scores = list(result.scores)
            if not result.rerank_degraded:
                scores = [
                    apply_anti_domain_penalty(
                        score,
                        pool.repos[row.full_name],
                        spec.anti_domains,
                        enable_anti_domain_penalty=self.enable_anti_domain_penalty,
                    )
                    for row, score in zip(pool.rows, scores, strict=True)
                ]
            grade = grade_retrieval_results(
                scores,
                budget=budget,
                degraded=bool(requirement.degraded or pool.failed or result.failed_queries),
            )
            return pool, result, scores, grade

        pool, result, scores, grade = await run_once(filters)
        first_grade = grade.status
        recovery = "none"
        relaxed = replace(
            filters,
            license=(),
            category=(),
            min_stars=None,
            active_within_days=None,
            has_docker_compose=None,
        )
        if (
            grade.action == "expand_and_deepen"
            or (grade.action == "relax_soft" and relaxed != filters)
        ) and budget.consume_recovery():
            recovery = grade.action
            deep = recovery == "expand_and_deepen"
            try:
                async with asyncio.timeout(budget.remaining_seconds()):
                    retry = await run_once(filters if deep else relaxed, deep=deep)
            except TimeoutError:
                grade = grade_retrieval_results(scores, degraded=True)
            else:
                if not scores or (
                    not retry[3].degraded and max(retry[2], default=-1) >= max(scores)
                ):
                    pool, result, scores, grade = retry
        requirement = requirement.model_copy(update={"degraded": grade.degraded})
        ranked = sorted(zip(pool.rows, scores, strict=True), key=lambda item: item[1], reverse=True)
        candidates = []
        for row, score in ranked[: ctx.limit]:
            repo = pool.repos[row.full_name]
            hits = pool.hits.get(row.full_name, [])
            candidate = fit_candidate(
                repo=repo, semantic=score, requirement=requirement, evidence_hits=hits
            ).model_dump(by_alias=True)
            candidate.update(
                rrf_score=row.rrf_score,
                channel_hits=row.channel_hits,
                degraded=grade.degraded,
                rerank_degraded=result.rerank_degraded,
            )
            candidate["reasons"] = []
            candidate["evidence"] = [
                {
                    "section": h.section or h.chunk_type,
                    "snippet": h.content[:380],
                    "sourceUrl": h.source_url or None,
                    "chunk_type": h.chunk_type,
                }
                for h in hits[:2]
                if h.content
            ]
            if not candidate["evidence"]:
                summary = repo.get("repoSummary") or repo.get("description")
                if summary:
                    candidate["evidence"].append(
                        {
                            "section": "Catalog",
                            "snippet": summary[:380],
                            "chunk_type": "repo_summary"
                            if repo.get("repoSummary")
                            else "description",
                            "sourceUrl": repo.get("htmlUrl"),
                        }
                    )
            metadata = build_evidence_aligned_reasons(requirement, candidate, [])
            excerpts = list(dict.fromkeys(c["snippet"] for c in metadata if c["snippet"]))
            if excerpts:
                candidate["evidence"].append(
                    {
                        "section": "Catalog",
                        "snippet": "\n".join(excerpts),
                        "chunk_type": "catalog",
                        "sourceUrl": repo.get("htmlUrl"),
                    }
                )
            candidates.append(candidate)
        return _PipelineRawOutput(
            candidates=candidates,
            requirement=requirement,
            rerank_degraded=result.rerank_degraded,
            vector_failed=bool({"embedding", "summary", "chunks"} & set(pool.failed)),
            tokens_in=usage.tokens_in,
            tokens_out=usage.tokens_out,
            recall_stats={
                "grade": grade.status,
                "initial_grade": first_grade,
                "recovery": recovery,
                "failed_channels": pool.failed,
                "rerank_failed": result.failed_queries,
                "rerank_degraded": result.rerank_degraded,
                "pool_size": len(pool.rows),
                "pool_names": [r.full_name for r in pool.rows],
                "final_count": len(candidates),
            },
        )

    async def _finalize_custom_result(
        self,
        result: RetrievalResult,
        *,
        req_ctx: RetrievalRequest,
        cache_key: str,
        started: float,
    ) -> RetrievalResult:
        if self._cache is not None and result.candidates:
            await self._cache.set_json(
                cache_key,
                {
                    "requirement": result.requirement.model_dump(),
                    "candidates": result.candidates,
                    "pipeline_version": req_ctx.pipeline_version,
                    "mode": req_ctx.mode,
                    "rerank_degraded": result.rerank_degraded,
                    "vector_failed": result.diagnostics.vector_failed,
                    "recall_stats": result.diagnostics.recall_stats,
                },
                self._settings.match_cache_ttl_seconds,
            )
        numbered, ev_ids = _assign_ev_ids(result.candidates, start_index=req_ctx.start_ev_index)
        took_ms = max(0, int((time.perf_counter() - started) * 1000))
        diagnostics = RetrievalDiagnostics(
            pipeline_version=req_ctx.pipeline_version,
            mode=req_ctx.mode,
            cache_key=cache_key,
            cache_hit=False,
            rerank_degraded=result.rerank_degraded,
            vector_failed=result.diagnostics.vector_failed,
            degraded=bool(result.requirement.degraded or result.rerank_degraded),
            took_ms=took_ms,
            ev_ids=ev_ids,
            tokens_in=result.diagnostics.tokens_in,
            tokens_out=result.diagnostics.tokens_out,
            recall_stats=dict(result.diagnostics.recall_stats),
        )
        return RetrievalResult(
            candidates=numbered,
            requirement=result.requirement,
            pipeline_version=req_ctx.pipeline_version,
            mode=req_ctx.mode,
            cache_key=cache_key,
            cache_hit=False,
            rerank_degraded=result.rerank_degraded,
            took_ms=took_ms,
            ev_ids=ev_ids,
            diagnostics=diagnostics,
        )
