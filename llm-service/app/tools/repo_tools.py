from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any, Literal, get_args

import structlog
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.clients.backend import BackendClient, BackendError
from app.clients.redis import CacheClient
from app.clients.rerank import RerankClient
from app.clients.vector import VectorStore
from app.core.config import Settings
from app.services.embedding import EmbeddingService
from app.services.intent_routing import CatalogIntent, detect_intent, docker_compose
from app.tools.doc_tools import DocToolExecutor

logger = structlog.get_logger("tools")

TOOL_DATA_OPEN = "[TOOL_DATA]"
TOOL_DATA_CLOSE = "[/TOOL_DATA]"
TOOL_CONTENT_MAX_CHARS = 4000

_REPO_REF_FIELDS = (
    "fullName",
    "description",
    "descriptionZh",
    "language",
    "license",
    "stars",
    "category",
    "platform",
    "pushedAt",
    "topics",
    "source",
    "indexed",
    "poolType",
    "track",
    "difficulty",
    "deployMode",
    "learnScore",
    "skillKind",
    "starDelta7d",
    "deltaSource",
    "hasDockerCompose",
)

RankType = Literal[
    "total",
    "weekly",
    "monthly",
    "active",
    "new",
    "learn_agent",
    "learn_backend",
    "learn_fullstack",
    "skill_hot",
    "trending_weekly",
    "trending_monthly",
    "frontier",
    "frontier_growth",
]


@dataclass
class ToolOutcome:
    name: str
    ok: bool
    content: str
    refs: list[dict[str, Any]] = field(default_factory=list)
    took_ms: int = 0


def wrap_tool_data(payload: Any, *, max_chars: int = TOOL_CONTENT_MAX_CHARS) -> str:
    """工具结果视为不可信数据：显式包裹并截断长度，防止 prompt 与 checkpoint 膨胀。"""
    body = json.dumps(payload, ensure_ascii=False)
    if len(body) > max_chars:
        body = body[: max_chars - 12] + "...(已截断)"
    return f"{TOOL_DATA_OPEN}\n{body}\n{TOOL_DATA_CLOSE}"


def repo_ref(repo: dict[str, Any]) -> dict[str, Any]:
    ref = {key: repo.get(key) for key in _REPO_REF_FIELDS if repo.get(key) is not None}
    compose = docker_compose(repo)
    if compose is not None:
        ref["hasDockerCompose"] = compose
    return ref


class RepoToolExecutor:
    """执行模型发起的工具调用；所有数据都经 backend / 现有向量与文档服务获取。"""

    def __init__(
        self,
        backend: BackendClient,
        *,
        settings: Settings | None = None,
        vector: VectorStore | None = None,
        embedding: EmbeddingService | None = None,
        reranker: RerankClient | None = None,
        cache: CacheClient | None = None,
        llm: Any = None,
        user_id: int = 0,
        user_query: str = "",
        max_items: int = 10,
    ) -> None:
        self._backend = backend
        self._settings = settings
        self._vector = vector
        self._embedding = embedding
        self._reranker = reranker
        self._cache = cache
        self._llm = llm
        self._user_id = user_id
        self._intent = detect_intent(user_query)
        self._max_items = max_items
        self._docs = (
            DocToolExecutor(settings=settings, vector=vector, embedding=embedding)
            if settings is not None and vector is not None and embedding is not None
            else None
        )

    def _timeout_for(self, name: str) -> float:
        if self._settings is None:
            return 12.0 if name == "retrieve_repos" else 5.0
        if name == "retrieve_repos":
            return max(1.0, float(self._settings.chat_retrieve_timeout_seconds))
        return max(1.0, float(self._settings.chat_tool_timeout_seconds))

    async def execute(self, name: str, arguments: dict[str, Any]) -> ToolOutcome:
        started = time.perf_counter()
        if name in {"search_repos", "retrieve_repos", "get_rank"}:
            # The model can condense the original question to a single keyword.
            arguments = dict(arguments)
            if self._intent.pool_type and not arguments.get("poolType"):
                arguments["poolType"] = self._intent.pool_type
            if self._intent.track and not arguments.get("track"):
                arguments["track"] = self._intent.track
            intent = detect_intent(str(arguments.get("q") or ""), arguments)
            rank = self._intent.rank_type or intent.rank_type
            if rank:
                name = "get_rank"
                arguments["type"] = rank
        timeout = self._timeout_for(name)
        try:
            async with asyncio.timeout(timeout):
                if name == "search_repos":
                    refs = await self._search(arguments)
                    payload: Any = {"items": refs}
                elif name == "get_repo":
                    refs = await self._get_repo(arguments)
                    payload = {"repo": refs[0]} if refs else {"items": []}
                elif name == "get_rank":
                    refs = await self._rank(arguments)
                    payload = {"items": refs}
                elif name == "retrieve_repos":
                    payload, refs = await self._retrieve_repos(arguments)
                elif name == "search_repo_docs":
                    payload = await self._search_repo_docs(arguments)
                    refs = []
                else:
                    return self._failure(name, started, f"未知工具：{name}")
        except TimeoutError:
            logger.warning("tool_timeout", tool=name, timeout_s=timeout)
            return self._failure(name, started, f"工具 {name} 检索超时")
        except BackendError as exc:
            logger.warning("tool_failed", tool=name, error=str(exc))
            return self._failure(name, started, f"仓库数据暂时不可用：{exc}")
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # 工具失败不能拖垮整轮对话
            logger.warning("tool_crashed", tool=name, error=type(exc).__name__)
            return self._failure(name, started, "仓库数据暂时不可用")

        content = wrap_tool_data(payload)
        return ToolOutcome(
            name=name,
            ok=True,
            content=content,
            refs=refs,
            took_ms=int((time.perf_counter() - started) * 1000),
        )

    async def _search(self, arguments: dict[str, Any]) -> list[dict[str, Any]]:
        q = str(arguments.get("q") or "").strip()
        limit = _clamp(arguments.get("limit"), self._max_items)
        intent = detect_intent(q, arguments)
        catalog_only = bool(self._settings and self._settings.catalog_filter_in_catalog)
        items = await self._backend.search_repos(
            **intent.backend_params(catalog_only),
            q=q,
            language=_text(arguments.get("language")),
            category=_text(arguments.get("category")),
            license=_text(arguments.get("license")),
            min_stars=_int(arguments.get("minStars")),
            sort="pushedAt" if arguments.get("sort") == "pushedAt" else "stars",
            limit=limit,
        )
        return [
            repo_ref({**item, "source": "index", "indexed": True})
            for item in items
            if intent.accepts(item)
        ]

    async def _get_repo(self, arguments: dict[str, Any]) -> list[dict[str, Any]]:
        full_name = _text(arguments.get("fullName"))
        if not full_name:
            raise BackendError("fullName 不能为空")
        repo = await self._backend.get_repo(full_name)
        if not CatalogIntent().accepts(repo):
            return []
        return [repo_ref({**repo, "source": "index", "indexed": True})]

    async def _rank(self, arguments: dict[str, Any]) -> list[dict[str, Any]]:
        rank_type = _text(arguments.get("type")) or "total"
        if rank_type not in get_args(RankType):
            rank_type = "total"
        if rank_type == "skill_hot":
            arguments = {**arguments, "poolType": "skill"}
        elif rank_type in ("frontier", "frontier_growth"):
            arguments = {**arguments, "poolType": "frontier", "track": None}
        elif rank_type.startswith("learn_"):
            arguments = {**arguments, "poolType": "learnable", "track": rank_type[6:]}
        intent = detect_intent("", arguments)
        items = await self._backend.get_rank(
            rank_type=rank_type,
            language=_text(arguments.get("language")),
            limit=_clamp(arguments.get("limit"), self._max_items),
        )
        return [
            repo_ref({**item, "source": "index", "indexed": True})
            for item in items
            if intent.accepts(item)
        ]

    async def _retrieve_repos(
        self, arguments: dict[str, Any]
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        q = str(arguments.get("q") or "").strip()
        if not q:
            return {"items": []}, []

        default_limit = self._settings.chat_retrieve_limit if self._settings else 6
        limit = _clamp(arguments.get("limit"), self._max_items, default=default_limit)
        language = _text(arguments.get("language"))
        license_val = _text(arguments.get("license"))
        min_stars = _int(arguments.get("minStars"))
        platform = _text(arguments.get("platform"))

        intent = detect_intent(q, arguments)

        async def fallback() -> tuple[dict[str, Any], list[dict[str, Any]]]:
            refs = await self._search({**arguments, "limit": limit})
            return {
                "items": [
                    {
                        "repo": r,
                        "fit": 0.5,
                        "reasons": [],
                        "risks": ["语义检索不可用，已降级为关键词检索"],
                        "evidence": [],
                    }
                    for r in refs
                ],
                "degraded": True,
            }, refs

        if self._settings is None or self._vector is None or self._embedding is None:
            return await fallback()

        from app.graphs.match_graph import MatchRunner

        runner = MatchRunner(
            settings=self._settings,
            backend=self._backend,
            vector=self._vector,
            embedding=self._embedding,
            llm=self._llm,
            cache=self._cache,
            reranker=self._reranker,
        )
        try:
            local_items, requirement = await runner.retrieve_candidates(
                raw_text=q,
                catalog=intent,
                user_id=self._user_id,
                language=language,
                license=license_val,
                min_stars=min_stars,
                platform=platform,
                limit=limit,
            )
        except Exception as exc:
            logger.warning("retrieve_repos_degraded", error=type(exc).__name__)
            return await fallback()

        normalized_items: list[dict[str, Any]] = []
        for item in local_items:
            repo = dict(item.get("repo") or {})
            if not intent.accepts(repo):
                continue
            repo["source"] = "index"
            repo["indexed"] = True
            normalized_items.append(
                {
                    "repo": repo_ref(repo),
                    "fit": item.get("fit"),
                    "breakdown": item.get("breakdown"),
                    "reasons": (item.get("reasons") or [])[:3],
                    "risks": (item.get("risks") or [])[:2],
                    "conditions": item.get("conditions") or [],
                    "evidence": [
                        {
                            "section": ev.get("section"),
                            "snippet": str(ev.get("snippet") or "")[:360],
                            "sourceUrl": ev.get("sourceUrl"),
                        }
                        for ev in (item.get("evidence") or [])[:2]
                    ],
                }
            )

        # 联网补充判定（代码阈值控制，不交给模型决策）
        min_results = self._settings.chat_web_fallback_min_results
        semantic_min = self._settings.chat_web_fallback_semantic_min
        need = min(limit, min_results) - len(normalized_items)
        high_quality = sum(
            1
            for item in normalized_items
            if float((item.get("breakdown") or {}).get("semantic") or 0.0) >= semantic_min
        )
        web_supplemented = False
        if (
            self._settings.chat_web_fallback_enabled
            # Web results cannot satisfy explicit catalog filters.
            and not self._settings.catalog_filter_in_catalog
            and not intent.backend_params(False)
            and self._reranker is not None
            and self._reranker.enabled
            and (need > 0 or high_quality < 3)
        ):
            web_items = await self._supplement_from_github(
                q=requirement.search_query or q,
                keywords=requirement.keywords,
                existing_names={
                    str(item["repo"].get("fullName") or "").lower() for item in normalized_items
                },
                language=language,
            )
            if web_items:
                web_supplemented = True
                normalized_items.extend(web_items)

        normalized_items.sort(
            key=lambda item: (
                float((item.get("breakdown") or {}).get("semantic") or 0.0),
                float(item.get("fit") or 0.0),
            ),
            reverse=True,
        )
        final_items = normalized_items[:limit]
        refs = [item["repo"] for item in final_items if item.get("repo")]
        return {"items": final_items, "webSupplemented": web_supplemented}, refs

    async def _supplement_from_github(
        self,
        *,
        q: str,
        keywords: list[str],
        existing_names: set[str],
        language: str | None,
    ) -> list[dict[str, Any]]:
        if self._settings is None or self._reranker is None or not self._reranker.enabled:
            return []
        terms = " ".join(keywords[:3])
        search_q = f"{q} {terms}".strip()
        if language:
            search_q = f"{search_q} language:{language}"
        timeout = max(0.5, float(self._settings.chat_web_fallback_timeout_seconds))
        try:
            async with asyncio.timeout(timeout):
                raw_items = await self._backend.search_github(query=search_q[:200], limit=6)
        except Exception as exc:
            logger.warning("web_fallback_search_failed", error=type(exc).__name__)
            return []

        deduped: list[dict[str, Any]] = []
        seen = set(existing_names)
        for item in raw_items:
            name = str(item.get("fullName") or "").strip()
            if not name or name.lower() in seen or not CatalogIntent().accepts(item):
                continue
            seen.add(name.lower())
            deduped.append(item)
        if not deduped:
            return []

        docs = [
            " ".join(
                part
                for part in (
                    str(item.get("description") or ""),
                    " ".join(str(t) for t in (item.get("topics") or [])[:6]),
                    str(item.get("readmeSnippet") or "")[:800],
                )
                if part
            )
            for item in deduped
        ]
        try:
            scores = await self._reranker.score(q, docs)
        except Exception as exc:
            logger.warning("web_fallback_rerank_failed", error=type(exc).__name__)
            return []

        penalty = float(self._settings.chat_web_fallback_score_penalty)
        max_items = max(1, int(self._settings.chat_web_fallback_max_items))
        scored_rows: list[tuple[float, dict[str, Any]]] = []
        for item, score in zip(deduped, scores, strict=False):
            adjusted = max(0.0, round(float(score) - penalty, 3))
            repo = repo_ref({**item, "source": "web", "indexed": False})
            scored_rows.append(
                (
                    adjusted,
                    {
                        "repo": repo,
                        "fit": adjusted,
                        "breakdown": {"semantic": adjusted},
                        "reasons": ["GitHub 实时检索补充候选"],
                        "risks": ["联网补充候选（未入库，暂不可直接发起对比）"],
                        "conditions": [],
                        "evidence": (
                            [
                                {
                                    "section": "README",
                                    "snippet": str(item.get("readmeSnippet") or "")[:360],
                                    "sourceUrl": f"https://github.com/{item['fullName']}",
                                }
                            ]
                            if item.get("readmeSnippet")
                            else []
                        ),
                    },
                )
            )
        scored_rows.sort(key=lambda pair: pair[0], reverse=True)
        return [row for _, row in scored_rows[:max_items]]

    async def _search_repo_docs(self, arguments: dict[str, Any]) -> dict[str, Any]:
        full_name = _text(arguments.get("fullName"))
        query = _text(arguments.get("query"))
        if not full_name or not query:
            return {"items": []}
        top_k = _clamp(arguments.get("topK"), 6, default=4)
        if self._docs is None:
            return {"items": [], "note": "文档检索服务未初始化"}
        try:
            repo = await self._backend.get_repo(full_name)
        except BackendError:
            return {"items": []}
        if repo.get("inCatalog") is False:
            return {"items": []}
        repo_id = _int(repo.get("id"))
        if not repo_id:
            return {"items": []}
        hits = await self._docs.search_repo_docs(repo_id=repo_id, query=query, top_k=top_k)
        return {"items": [hit.as_dict() for hit in hits]}

    def _failure(self, name: str, started: float, message: str) -> ToolOutcome:
        return ToolOutcome(
            name=name,
            ok=False,
            content=wrap_tool_data({"error": message}),
            refs=[],
            took_ms=int((time.perf_counter() - started) * 1000),
        )


class _CatalogArgs(BaseModel):
    poolType: Literal["learnable", "skill", "trending", "frontier"] | None = None
    track: Literal["agent", "backend", "fullstack"] | None = None
    difficulty: Literal["beginner", "intermediate", "advanced"] | None = None
    hasDockerCompose: bool | None = None
    inCatalog: bool | None = None


class _SearchReposArgs(_CatalogArgs):
    q: str = Field(description="关键词，可为中文；空串表示不限")
    language: str | None = Field(default=None, description="主语言，如 Python / Go / TypeScript")
    category: str | None = Field(default=None, description="分类 slug，如 ai、devtools")
    license: str | None = Field(default=None, description="许可证，如 MIT、Apache-2.0")
    minStars: int | None = Field(default=None, description="最低 star 数")
    sort: str | None = Field(default=None, description="排序方式：stars 或 pushedAt")
    limit: int | None = Field(default=None, ge=1, le=10, description="返回条数，最多 10")


class _GetRepoArgs(BaseModel):
    fullName: str = Field(description="owner/repo")


class _GetRankArgs(BaseModel):
    type: RankType = Field(description="榜单类型")
    language: str | None = Field(default=None, description="按主语言筛选")
    limit: int | None = Field(default=None, ge=1, le=10, description="返回条数，最多 10")


class _RetrieveReposArgs(_CatalogArgs):
    q: str = Field(description="自然语言需求描述，可为中文")
    language: str | None = Field(default=None, description="主语言，如 Python / Go / TypeScript")
    license: str | None = Field(default=None, description="许可证，如 MIT、Apache-2.0")
    minStars: int | None = Field(default=None, description="最低 star 数")
    platform: str | None = Field(default=None, description="运行平台，如 linux / mac / windows")
    limit: int | None = Field(default=None, ge=1, le=10, description="返回条数，最多 10")


class _SearchRepoDocsArgs(BaseModel):
    fullName: str = Field(description="owner/repo")
    query: str = Field(description="检索问题或关键短语")
    topK: int | None = Field(default=None, ge=1, le=6, description="返回证据条数，最多 6")


_TOOL_DEFINITIONS = {
    "retrieve_repos": ("按自然语言需求语义检索开源仓库。", _RetrieveReposArgs),
    "search_repo_docs": ("检索指定仓库 README 或 manifest 中的证据片段。", _SearchRepoDocsArgs),
    "search_repos": ("按关键词与硬条件检索开源项目。", _SearchReposArgs),
    "get_repo": ("按 fullName（owner/repo）获取仓库详情。", _GetRepoArgs),
    "get_rank": (
        "获取排行榜，learn_* 为可学习赛道，skill_hot 为热门技能，trending_* 为周/月热榜，"
        "frontier 为前沿高星，frontier_growth 为前沿增速。",
        _GetRankArgs,
    ),
}

# Keep legacy chat and LangGraph argument types in sync.
TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {**schema.model_json_schema(), "additionalProperties": False},
        },
    }
    for name, (description, schema) in _TOOL_DEFINITIONS.items()
    if name != "search_repo_docs"
]


def build_langchain_tools(executor: RepoToolExecutor, settings: Settings) -> list[StructuredTool]:
    """把 RepoToolExecutor 封装为 LangGraph 可并行调度的 StructuredTool 列表。"""

    def _wrap(name: str, description: str, schema: type[BaseModel]) -> StructuredTool:
        async def _run(**kwargs: Any) -> tuple[str, dict[str, Any]]:
            outcome = await executor.execute(name, kwargs)
            artifact = {
                "name": outcome.name,
                "ok": outcome.ok,
                "tookMs": outcome.took_ms,
                "refs": outcome.refs,
            }
            return outcome.content, artifact

        return StructuredTool.from_function(
            coroutine=_run,
            name=name,
            description=description,
            args_schema=schema,
            response_format="content_and_artifact",
        )

    return [
        _wrap(name, description, schema)
        for name, (description, schema) in _TOOL_DEFINITIONS.items()
        if (name != "retrieve_repos" or settings.chat_retrieve_enabled)
        and (name != "search_repo_docs" or settings.chat_doc_tool_enabled)
    ]


def _clamp(value: Any, maximum: int, *, default: int = 6) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return min(default, maximum)
    return max(1, min(number, maximum))


def _int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
