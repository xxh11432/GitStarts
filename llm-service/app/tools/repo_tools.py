from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass, field
from typing import Any

import structlog
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.clients.backend import BackendClient, BackendError
from app.clients.redis import CacheClient
from app.clients.rerank import RerankClient
from app.clients.vector import VectorStore
from app.core.config import Settings
from app.services.embedding import EmbeddingService
from app.tools.doc_tools import DocToolExecutor

logger = structlog.get_logger("tools")

TOOL_DATA_OPEN = "[TOOL_DATA]"
TOOL_DATA_CLOSE = "[/TOOL_DATA]"
TOOL_CONTENT_MAX_CHARS = 4000

_REPO_REF_FIELDS = (
    "fullName",
    "description",
    "language",
    "license",
    "stars",
    "category",
    "platform",
    "pushedAt",
    "topics",
    "source",
    "indexed",
)


def _object(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "search_repos",
            "description": (
                "在 GitStars 仓库库中按关键词与硬条件检索开源项目。"
                "适合明确语言/许可/star 等条件、且不需要语义排序的列表查询。"
            ),
            "parameters": _object(
                {
                    "q": {"type": "string", "description": "关键词，可为中文；空串表示不限"},
                    "language": {
                        "type": "string",
                        "description": "主语言，如 Python / Go / TypeScript",
                    },
                    "category": {"type": "string", "description": "分类 slug，如 ai、devtools"},
                    "license": {"type": "string", "description": "许可证，如 MIT、Apache-2.0"},
                    "minStars": {"type": "integer", "description": "最低 star 数"},
                    "sort": {"type": "string", "enum": ["stars", "pushedAt"]},
                    "limit": {
                        "type": "integer",
                        "description": "返回条数，最多 10",
                        "minimum": 1,
                        "maximum": 10,
                    },
                },
                ["q"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_repo",
            "description": "按 fullName（owner/repo）获取单个仓库的详情。",
            "parameters": _object(
                {"fullName": {"type": "string", "description": "owner/repo"}},
                ["fullName"],
            ),
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_rank",
            "description": (
                "获取排行榜：total=按 star，weekly=最近一周活跃，"
                "monthly=最近一月活跃，new=最新创建。"
            ),
            "parameters": _object(
                {
                    "type": {"type": "string", "enum": ["total", "weekly", "monthly", "new"]},
                    "language": {"type": "string"},
                    "limit": {
                        "type": "integer",
                        "description": "返回条数，最多 10",
                        "minimum": 1,
                        "maximum": 10,
                    },
                },
                ["type"],
            ),
        },
    },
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
    return {key: repo.get(key) for key in _REPO_REF_FIELDS if repo.get(key) is not None}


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
        items = await self._backend.search_repos(
            q=q,
            language=_text(arguments.get("language")),
            category=_text(arguments.get("category")),
            license=_text(arguments.get("license")),
            min_stars=_int(arguments.get("minStars")),
            sort="pushedAt" if arguments.get("sort") == "pushedAt" else "stars",
            limit=limit,
        )
        return [repo_ref({**item, "source": "index", "indexed": True}) for item in items]

    async def _get_repo(self, arguments: dict[str, Any]) -> list[dict[str, Any]]:
        full_name = _text(arguments.get("fullName"))
        if not full_name:
            raise BackendError("fullName 不能为空")
        repo = await self._backend.get_repo(full_name)
        return [repo_ref({**repo, "source": "index", "indexed": True})]

    async def _rank(self, arguments: dict[str, Any]) -> list[dict[str, Any]]:
        rank_type = _text(arguments.get("type")) or "total"
        if rank_type not in {"total", "weekly", "monthly", "new"}:
            rank_type = "total"
        items = await self._backend.get_rank(
            rank_type=rank_type,
            language=_text(arguments.get("language")),
            limit=_clamp(arguments.get("limit"), self._max_items),
        )
        return [repo_ref({**item, "source": "index", "indexed": True}) for item in items]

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

        # 语义基础设施不可用时，优雅降级到关键词检索
        if self._settings is None or self._vector is None or self._embedding is None:
            fallback_refs = await self._search(
                {
                    "q": q,
                    "language": language,
                    "license": license_val,
                    "minStars": min_stars,
                    "limit": limit,
                }
            )
            return {
                "items": [
                    {
                        "repo": r,
                        "fit": 0.5,
                        "reasons": [],
                        "risks": ["语义检索不可用，已降级为关键词检索"],
                        "evidence": [],
                    }
                    for r in fallback_refs
                ],
                "degraded": True,
            }, fallback_refs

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
                user_id=self._user_id,
                language=language,
                license=license_val,
                min_stars=min_stars,
                platform=platform,
                limit=limit,
            )
        except Exception as exc:
            logger.warning("retrieve_repos_degraded", error=type(exc).__name__)
            fallback_refs = await self._search(
                {
                    "q": q,
                    "language": language,
                    "license": license_val,
                    "minStars": min_stars,
                    "limit": limit,
                }
            )
            return {
                "items": [
                    {
                        "repo": r,
                        "fit": 0.5,
                        "reasons": [],
                        "risks": ["语义检索不可用，已降级为关键词检索"],
                        "evidence": [],
                    }
                    for r in fallback_refs
                ],
                "degraded": True,
            }, fallback_refs

        normalized_items: list[dict[str, Any]] = []
        for item in local_items:
            repo = dict(item.get("repo") or {})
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
            and self._reranker is not None
            and self._reranker.enabled
            and (need > 0 or high_quality < 3)
        ):
            web_items = await self._supplement_from_github(
                q=requirement.search_query or q,
                keywords=requirement.keywords,
                existing_names={
                    str(item["repo"].get("fullName") or "").lower()
                    for item in normalized_items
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
            if not name or name.lower() in seen:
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


class _SearchReposArgs(BaseModel):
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
    type: str = Field(description="榜单类型：total / weekly / monthly / new")
    language: str | None = Field(default=None, description="按主语言筛选")
    limit: int | None = Field(default=None, ge=1, le=10, description="返回条数，最多 10")


class _RetrieveReposArgs(BaseModel):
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


def build_langchain_tools(
    executor: RepoToolExecutor, settings: Settings
) -> list[StructuredTool]:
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

    tools: list[StructuredTool] = []
    if settings.chat_retrieve_enabled:
        tools.append(
            _wrap(
                "retrieve_repos",
                "按自然语言需求语义检索开源仓库；本地库不足时会自动联网补充。",
                _RetrieveReposArgs,
            )
        )
    if settings.chat_doc_tool_enabled:
        tools.append(
            _wrap(
                "search_repo_docs",
                "检索指定仓库 README 或 manifest 中的证据片段，用于回答部署、功能、许可证等问题。",
                _SearchRepoDocsArgs,
            )
        )
    tools.extend(
        [
            _wrap(
                "search_repos",
                "在 GitStars 仓库库中按关键词与硬条件检索开源项目。"
                "适合明确语言/许可/star 条件查询。",
                _SearchReposArgs,
            ),
            _wrap(
                "get_repo",
                "按 fullName（owner/repo）获取单个仓库的详情。",
                _GetRepoArgs,
            ),
            _wrap(
                "get_rank",
                "获取排行榜：total=按 star，weekly=最近一周活跃，"
                "monthly=最近一月活跃，new=最新创建。",
                _GetRankArgs,
            ),
        ]
    )
    return tools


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
