"""Wave 0 (W0-3) 针对性回归单测：覆盖 4 项已确认隐患修复。"""

from __future__ import annotations

import json
from typing import Any

import pytest
import structlog
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
)
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.runnables import Runnable, RunnableBinding
from langgraph.checkpoint.memory import InMemorySaver

from app.api import chat as chat_api
from app.clients.rerank import RerankError
from app.clients.vector import VectorGroup
from app.core.config import Settings, get_settings
from app.graphs import react_executor as react_mod
from app.graphs.match_graph import (
    MatchRunner,
    normalize_rrf_scores,
    weighted_rrf_scores,
)
from app.graphs.react_executor import ReactChatExecutor, unwrap_chat_model
from app.schemas.match import LlmRequirement, MatchRequest, Requirement, SubQuestionList
from app.tools.doc_tools import DocToolExecutor, EvidenceHit
from app.tools.repo_tools import (
    DOCS_UNAVAILABLE_NOTE,
    TOOL_SCHEMAS,
    RepoToolExecutor,
    build_langchain_tools,
    build_tool_schemas,
)

USER_HEADER = {"X-User-Id": "7"}
CHAT_PATH = "/ai/chat/stream"


def _tool_chunk(
    name: str,
    args: dict[str, Any],
    *,
    call_id: str = "call_1",
    usage: dict[str, int] | None = None,
) -> AIMessageChunk:
    return AIMessageChunk(
        content="",
        tool_call_chunks=[
            {"name": name, "args": json.dumps(args), "id": call_id, "index": 0}
        ],
        usage_metadata=usage,
    )


def _parse_sse(body: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in body.strip().split("\n\n"):
        if not block.strip():
            continue
        name = ""
        data = ""
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line.removeprefix("event: ")
            elif line.startswith("data: "):
                data = line.removeprefix("data: ")
        events.append((name, json.loads(data)))
    return events


class _RealBindChatModel(BaseChatModel):
    """复刻 ChatOpenAI.bind_tools 返回 RunnableBinding 的标准模型替身。"""

    scripts: list[list[Any]] = []
    bound_kwargs_seen: list[dict[str, Any]] = []
    structured_schemas_seen: list[str] = []

    @property
    def _llm_type(self) -> str:
        return "real_bind_fake"

    def bind_tools(
        self, tools: Any, **kwargs: Any
    ) -> Runnable[Any, AIMessage]:
        return self.bind(tools=list(tools), **kwargs)

    def with_structured_output(
        self, schema: Any, *, method: str = "json_schema", **kwargs: Any
    ) -> Runnable[Any, Any]:
        outer = self

        class _StructuredRunnable(Runnable[Any, Any]):
            def invoke(self, input: Any, config: Any = None, **kw: Any) -> Any:
                raise NotImplementedError

            async def ainvoke(
                self, input: Any, config: Any = None, **kw: Any
            ) -> Any:
                outer.structured_schemas_seen.append(getattr(schema, "__name__", str(schema)))
                if schema is SubQuestionList:
                    return SubQuestionList(sub_questions=["self-hosted rag engine"])
                return LlmRequirement(
                    search_query="self-hosted rag knowledge base",
                    keywords=["rag", "knowledge base"],
                )

        return _StructuredRunnable()

    def _generate(self, messages: list[BaseMessage], **kwargs: Any) -> ChatResult:
        raise NotImplementedError

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: Any = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.bound_kwargs_seen.append(dict(kwargs))
        if not self.scripts:
            return ChatResult(
                generations=[
                    ChatGeneration(
                        message=AIMessage(content="self-hosted rag knowledge base")
                    )
                ]
            )
        merged: AIMessageChunk | None = None
        for item in self.scripts.pop(0):
            if isinstance(item, BaseException):
                raise item
            merged = item if merged is None else merged + item
        if merged is None:
            msg = AIMessage(content="")
        else:
            msg = AIMessage(
                content=merged.content,
                tool_calls=list(getattr(merged, "tool_calls", None) or []),
                usage_metadata=getattr(merged, "usage_metadata", None),
            )
        return ChatResult(generations=[ChatGeneration(message=msg)])

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: Any = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> Any:
        self.bound_kwargs_seen.append(dict(kwargs))
        for item in self.scripts.pop(0):
            if isinstance(item, BaseException):
                raise item
            if run_manager and isinstance(item.content, str) and item.content:
                await run_manager.on_llm_new_token(item.content)
            yield ChatGenerationChunk(message=item)


class _StubChatBackend:
    def __init__(self, repos: list[dict[str, Any]] | None = None) -> None:
        self.repos = repos or [
            {
                "id": 42,
                "fullName": "langgenius/dify",
                "description": "LLM app platform",
                "language": "TypeScript",
                "license": "Apache-2.0",
                "stars": 50000,
                "category": "AI",
                "platform": "linux",
                "pushedAt": "2026-01-01T00:00:00Z",
                "topics": ["llm", "rag"],
            }
        ]
        self.github_calls = 0

    async def reserve_chat_quota(self, user_id: int, **kwargs: Any) -> dict[str, Any]:
        return {
            "allowed": True,
            "used": 1,
            "limit": 30,
            "remaining": 29,
            "idemKey": "idem-w0",
            "replayed": False,
        }

    async def commit_quota(self, **kwargs: Any) -> bool:
        return True

    async def release_quota(self, **kwargs: Any) -> bool:
        return True

    async def record_ai_metric(self, **kwargs: Any) -> None:
        return None

    async def get_conversation(
        self, conversation_id: int, *, user_id: int
    ) -> dict[str, Any]:
        return {"id": conversation_id, "userId": user_id}

    async def create_conversation(self, **kwargs: Any) -> int:
        return 301

    async def append_message(self, **kwargs: Any) -> int:
        return 1

    async def search_repos(self, **kwargs: Any) -> list[dict[str, Any]]:
        return list(self.repos)

    async def get_repo(self, full_name: str) -> dict[str, Any]:
        for repo in self.repos:
            if repo["fullName"] == full_name:
                return repo
        return {"id": 42, "fullName": full_name, "stars": 100}

    async def get_repos_batch(self, full_names: list[str]) -> list[dict[str, Any]]:
        wanted = set(full_names)
        return [repo for repo in self.repos if repo["fullName"] in wanted]

    async def get_rank(self, **kwargs: Any) -> list[dict[str, Any]]:
        return list(self.repos)

    async def search_github(
        self, *, query: str, limit: int = 6
    ) -> list[dict[str, Any]]:
        self.github_calls += 1
        return []

    async def create_idea(self, **kwargs: Any) -> int:
        return 501

    async def update_idea(
        self, idea_id: int, structured: dict[str, Any]
    ) -> dict[str, Any]:
        return {"id": idea_id, "structured": structured}


# ============================================================================
# 1. api/chat.py: 传给 RepoToolExecutor / MatchRunner 的 llm 必须先解绑 tools
# ============================================================================


async def test_w0_1_tool_free_llm_unwraps_runnable_binding_for_match_runner() -> None:
    raw_model = _RealBindChatModel(scripts=[], bound_kwargs_seen=[])
    bound_llm = raw_model.bind_tools(TOOL_SCHEMAS)
    assert isinstance(bound_llm, RunnableBinding)
    assert "tools" in bound_llm.kwargs

    unwrapped = chat_api.tool_free_llm(bound_llm)
    assert unwrapped is raw_model
    assert unwrap_chat_model(bound_llm) is raw_model

    # 即使调用方绕过 chat_api.tool_free_llm 直接把 bound_llm 传给 RepoToolExecutor，
    # RepoToolExecutor 也会防御性剥离 tools 绑定，确保 MatchRunner 拿到未绑定原始模型。
    settings = Settings(
        environment="test",
        qdrant_url="http://127.0.0.1:9",
        backend_url="http://127.0.0.1:9",
        checkpoint_redis_url="redis://127.0.0.1:9/0",
        rerank_enabled=False,
    )
    backend = _StubChatBackend()

    class _StubVector:
        async def search_groups(
            self, vector: list[float], **kwargs: Any
        ) -> list[VectorGroup]:
            return [
                VectorGroup(
                    repo_id=42,
                    full_name="langgenius/dify",
                    best_score=0.88,
                    hits=[],
                )
            ]

    class _StubEmbedding:
        async def embed_query(self, text: str) -> list[float]:
            return [0.1, 0.2, 0.3]

    executor = RepoToolExecutor(
        backend,  # type: ignore[arg-type]
        settings=settings,
        vector=_StubVector(),  # type: ignore[arg-type]
        embedding=_StubEmbedding(),  # type: ignore[arg-type]
        llm=bound_llm,
    )
    assert executor._llm is raw_model

    outcome = await executor.execute("retrieve_repos", {"q": "需要一个可私有部署的开源知识库"})
    assert outcome.ok is True
    assert "LlmRequirement" in raw_model.structured_schemas_seen
    # 改写/结构化调用过程中绝不能携带外层预绑定的 tools
    assert all("tools" not in kw for kw in raw_model.bound_kwargs_seen)


def test_w0_1_chat_stream_passes_unbound_llm_to_tool_executor(
    client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw_model = _RealBindChatModel(
        scripts=[[AIMessageChunk(content="已解绑工具模型测试通过")]],
        bound_kwargs_seen=[],
    )
    monkeypatch.setattr(chat_api, "build_chat_model", lambda settings: raw_model)
    monkeypatch.setattr(chat_api, "build_backend", lambda settings: _StubChatBackend())

    captured_llms: list[Any] = []
    orig_init = RepoToolExecutor.__init__

    def _spy_init(self: RepoToolExecutor, *args: Any, **kwargs: Any) -> None:
        captured_llms.append(kwargs.get("llm"))
        orig_init(self, *args, **kwargs)

    monkeypatch.setattr(RepoToolExecutor, "__init__", _spy_init)

    res = client.post(
        CHAT_PATH,
        headers=USER_HEADER,
        json={"messages": [{"role": "user", "content": "你好"}]},
    )
    assert res.status_code == 200
    assert captured_llms == [raw_model]
    assert not isinstance(captured_llms[0], RunnableBinding)


# ============================================================================
# 2. react_executor.py: fallback StateGraph 同步 tokens_in/tokens_out & rounds 统计
# ============================================================================


async def test_w0_2_fallback_stategraph_syncs_tokens_across_checkpoint_resume(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _force_fallback(*args: Any, **kwargs: Any) -> Any:
        raise TypeError("force _build_stategraph_fallback")

    monkeypatch.setattr(react_mod, "create_react_agent", _force_fallback)

    settings = Settings(
        environment="test",
        chat_tool_round_limit=3,
        llm_max_retries=0,
    )
    saver = InMemorySaver()
    backend = _StubChatBackend()
    tool_exec = RepoToolExecutor(backend, settings=settings)  # type: ignore[arg-type]
    lc_tools = build_langchain_tools(tool_exec, settings)

    # 第 1 次执行：完成第 1 轮工具调用（12 in / 4 out）后在第 2 轮抛错中断
    first_model = _RealBindChatModel(
        scripts=[
            [
                _tool_chunk(
                    "search_repos",
                    {"q": "dify"},
                    call_id="tc_fb_1",
                    usage={"input_tokens": 12, "output_tokens": 4, "total_tokens": 16},
                )
            ],
            [RuntimeError("simulated drop after tools")],
        ],
        bound_kwargs_seen=[],
    )
    exec1 = ReactChatExecutor(
        raw_llm=first_model,
        tools=lc_tools,
        settings=settings,
        checkpointer=saver,
        retries=0,
    )
    _ = [
        ev
        async for ev in exec1.run(
            history=[HumanMessage(content="搜一下 dify")],
            thread_id="thread-fb-1",
            turn_id="turn-fb-1",
        )
    ]

    saved = await saver.aget_tuple({"configurable": {"thread_id": "thread-fb-1"}})
    assert saved is not None
    values = (saved.checkpoint or {}).get("channel_values") or {}
    assert values.get("tokens_in") == 12
    assert values.get("tokens_out") == 4
    assert values.get("emitted_rounds") == 1

    # 第 2 次执行：从断点恢复完成最终回答（20 in / 6 out），累计应为 32 in / 10 out，共 2 轮
    second_model = _RealBindChatModel(
        scripts=[
            [
                AIMessageChunk(
                    content="恢复完成：推荐 langgenius/dify。",
                    usage_metadata={
                        "input_tokens": 20,
                        "output_tokens": 6,
                        "total_tokens": 26,
                    },
                )
            ]
        ],
        bound_kwargs_seen=[],
    )
    exec2 = ReactChatExecutor(
        raw_llm=second_model,
        tools=lc_tools,
        settings=settings,
        checkpointer=saver,
        retries=0,
    )
    resumed, replay, resume_state = await exec2.prepare_resume(
        thread_id="thread-fb-1", turn_id="turn-fb-1"
    )
    assert resumed is True
    assert replay is True
    _ = [
        ev
        async for ev in exec2.run(
            history=[HumanMessage(content="搜一下 dify")],
            thread_id="thread-fb-1",
            turn_id="turn-fb-1",
            resume_state=resume_state,
        )
    ]
    assert exec2.tokens_in == 32
    assert exec2.tokens_out == 10
    assert exec2.rounds == 2


async def test_w0_2_react_executor_rounds_counts_actual_llm_rounds() -> None:
    settings = Settings(
        environment="test",
        chat_tool_round_limit=1,
        llm_max_retries=1,
    )
    backend = _StubChatBackend()
    tool_exec = RepoToolExecutor(backend, settings=settings)  # type: ignore[arg-type]
    lc_tools = build_langchain_tools(tool_exec, settings)

    # 第 1 次尝试抛错重试，重试后：第 1 轮调工具 -> 第 2 轮再调工具触发预算上限
    # -> 图外兜底第 3 轮生成
    model = _RealBindChatModel(
        scripts=[
            [RuntimeError("transient error on attempt 0")],
            [_tool_chunk("search_repos", {"q": "rag"}, call_id="c1")],
            [_tool_chunk("get_rank", {"type": "total"}, call_id="c2")],
            [AIMessageChunk(content="预算耗尽兜底回答。")],
        ],
        bound_kwargs_seen=[],
    )
    executor = ReactChatExecutor(
        raw_llm=model,
        tools=lc_tools,
        settings=settings,
        checkpointer=None,
        retries=1,
    )
    events = [
        ev
        async for ev in executor.run(
            history=[HumanMessage(content="推荐开源 RAG")],
            thread_id="thread-rounds",
            turn_id="turn-rounds",
        )
    ]
    assert any(ev.name == "delta" for ev in events)
    assert executor.answer == "预算耗尽兜底回答。"
    # 仅统计成功完成的 LLM 生成轮次：2 轮图内 agent + 1 轮预算耗尽无工具生成 = 3
    assert executor.rounds == 3


# ============================================================================
# 3. match_graph.py: rerank 全败保留归一化 RRF 保序并标记 rerank_degraded=True
# ============================================================================


def test_w0_3_normalize_rrf_scores_boundaries_and_ordering() -> None:
    assert normalize_rrf_scores([], {}) == {}
    assert normalize_rrf_scores(["a/one", "b/two"], {"a/one": 0.0, "b/two": -1.0}) == {
        "a/one": 0.0,
        "b/two": 0.0,
    }
    assert normalize_rrf_scores(["only/one"], {"only/one": 0.015}) == {
        "only/one": pytest.approx(1.0)
    }

    rrf = weighted_rrf_scores(
        [["lowstar/exact", "megastar/weak"], ["lowstar/exact"]],
        [0.8, 0.2],
    )
    normed = normalize_rrf_scores(["lowstar/exact", "megastar/weak"], rrf)
    assert normed["lowstar/exact"] == pytest.approx(1.0)
    assert 0.0 < normed["megastar/weak"] < 1.0
    assert normed["lowstar/exact"] > normed["megastar/weak"]


async def test_w0_3_rerank_all_failed_preserves_rrf_order_and_skips_false_web_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        environment="test",
        qdrant_url="http://127.0.0.1:9",
        backend_url="http://127.0.0.1:9",
        checkpoint_redis_url="redis://127.0.0.1:9/0",
        rerank_enabled=True,
        rerank_api_key="dummy-key",
        chat_web_fallback_enabled=True,
        chat_web_fallback_min_results=3,
        chat_web_fallback_semantic_min=0.35,
    )
    # lowstar/exact 在向量+关键词两路均排第 1，但 star 极少；
    # megastar/weak 排最后，但有 10 万 star。rerank 全败时不得退化为按体量压过语义顺序。
    repos = [
        {
            "id": 1,
            "fullName": "lowstar/exact",
            "description": "Exact match niche project",
            "language": "Python",
            "license": "MIT",
            "stars": 30,
            "pushedAt": "2026-02-01T00:00:00Z",
            "topics": ["rag"],
        },
        {
            "id": 2,
            "fullName": "midstar/second",
            "description": "Second RRF candidate",
            "language": "Python",
            "license": "MIT",
            "stars": 500,
            "pushedAt": "2026-02-01T00:00:00Z",
            "topics": ["rag"],
        },
        {
            "id": 3,
            "fullName": "megastar/weak",
            "description": "Huge stars but lower RRF rank",
            "language": "Python",
            "license": "MIT",
            "stars": 120000,
            "pushedAt": "2026-02-01T00:00:00Z",
            "topics": ["ai"],
        },
    ]
    backend = _StubChatBackend(repos=repos)

    class _OrderedVector:
        async def search_groups(
            self, vector: list[float], **kwargs: Any
        ) -> list[VectorGroup]:
            return [
                VectorGroup(repo_id=1, full_name="lowstar/exact", best_score=0.92, hits=[]),
                VectorGroup(repo_id=2, full_name="midstar/second", best_score=0.81, hits=[]),
                VectorGroup(repo_id=3, full_name="megastar/weak", best_score=0.65, hits=[]),
            ]

    class _StubEmbedding:
        async def embed_query(self, text: str) -> list[float]:
            return [0.1, 0.2, 0.3]

    class _AllFailReranker:
        enabled = True

        async def score(self, query: str, documents: list[str]) -> list[float]:
            raise RerankError("upstream 503")

    class _NoopLlm:
        def with_structured_output(self, schema: Any, **kwargs: Any) -> Any:
            class _R:
                async def ainvoke(self, *a: Any, **kw: Any) -> Any:
                    if schema is SubQuestionList:
                        return SubQuestionList(sub_questions=[])
                    return LlmRequirement(search_query="self-hosted rag", keywords=["rag"])

            return _R()

        async def ainvoke(self, *a: Any, **kw: Any) -> Any:
            return AIMessage(content="self-hosted rag")

    runner = MatchRunner(
        settings=settings,
        backend=backend,  # type: ignore[arg-type]
        vector=_OrderedVector(),  # type: ignore[arg-type]
        embedding=_StubEmbedding(),  # type: ignore[arg-type]
        llm=_NoopLlm(),
        reranker=_AllFailReranker(),  # type: ignore[arg-type]
    )

    secret_raw_text = "SENSITIVE_USER_IDEA_DO_NOT_LOG self-hosted rag"
    # TestClient 重建 app 时会替换 processors，旧的缓存 logger 不再受 capture_logs 控制。
    monkeypatch.setattr("app.graphs.match_graph.logger", structlog.get_logger("match_graph"))
    with structlog.testing.capture_logs() as cap_logs:
        events = [
            ev
            async for ev in runner.run(
                MatchRequest(
                    raw_text=secret_raw_text,
                    structured=Requirement(
                        search_query="self-hosted rag",
                        keywords=["rag"],
                    ),
                ),
                user_id=7,
            )
        ]

    assert runner.rerank_degraded is True
    assert runner.recall_stats["rerank_degraded"] is True

    candidates = [ev.data for ev in events if ev.name == "candidate"]
    assert [c["repo"]["fullName"] for c in candidates] == [
        "lowstar/exact",
        "midstar/second",
        "megastar/weak",
    ]
    sems = [c["breakdown"]["semantic"] for c in candidates]
    assert sems[0] == pytest.approx(1.0)
    assert sems[0] > sems[1] > sems[2] > 0.0
    # AGENT.md §6.4：降级后列表位置即 rank，严格按归一化 RRF 语义分保序。
    # fit 仅展示，高星仓库的体量分可以反超。三个分值分别舍入至三位小数。
    for candidate in candidates:
        scores = candidate["breakdown"]
        assert 0 < scores["semantic"] <= 1
        expected = 0.8 * scores["semantic"] + 0.2 * scores["volume"]
        assert candidate["fit"] == pytest.approx(expected, abs=0.001)

    done_ev = next(ev.data for ev in events if ev.name == "done")
    assert done_ev.get("rerank_degraded") is True

    degraded_logs = [log for log in cap_logs if log.get("event") == "rerank_degraded"]
    assert len(degraded_logs) == 1
    assert degraded_logs[0].get("rerank_degraded") is True
    # 脱敏检查：日志中不得出现用户需求原文
    assert secret_raw_text not in json.dumps(cap_logs, ensure_ascii=False)

    # Chat retrieve_repos 路径：3 条本地候选归一化 RRF 分均 >= 0.35，不应误触发 GitHub 联网补充
    tool_exec = RepoToolExecutor(
        backend,  # type: ignore[arg-type]
        settings=settings,
        vector=_OrderedVector(),  # type: ignore[arg-type]
        embedding=_StubEmbedding(),  # type: ignore[arg-type]
        reranker=_AllFailReranker(),  # type: ignore[arg-type]
        llm=_NoopLlm(),
    )
    outcome = await tool_exec.execute("retrieve_repos", {"q": "self-hosted rag", "limit": 3})
    assert outcome.ok is True
    assert backend.github_calls == 0
    assert '"rerank_degraded": true' in outcome.content


# ============================================================================
# 4. legacy 模式 TOOL_SCHEMAS / build_tool_schemas 补齐 search_repo_docs 与降级策略
# ============================================================================


def test_w0_4_tool_schemas_align_with_langchain_tools_and_flags() -> None:
    default_settings = Settings(environment="test")
    lc_names = {
        t.name
        for t in build_langchain_tools(
            RepoToolExecutor(_StubChatBackend()),  # type: ignore[arg-type]
            default_settings,
        )
    }
    schema_names = {t["function"]["name"] for t in TOOL_SCHEMAS}
    assert "search_repo_docs" in schema_names
    assert schema_names == lc_names

    no_docs = Settings(environment="test", chat_doc_tool_enabled=False)
    assert "search_repo_docs" not in {
        t["function"]["name"] for t in build_tool_schemas(no_docs)
    }

    no_retrieve = Settings(environment="test", chat_retrieve_enabled=False)
    assert "retrieve_repos" not in {
        t["function"]["name"] for t in build_tool_schemas(no_retrieve)
    }


async def test_w0_4_legacy_engine_executes_search_repo_docs_and_degrades_cleanly(
    client: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 未注入 vector/embedding 时，直接调用 search_repo_docs 仍优雅返回空结果与说明，不抛异常
    bare_executor = RepoToolExecutor(_StubChatBackend())  # type: ignore[arg-type]
    degraded = await bare_executor.execute(
        "search_repo_docs", {"fullName": "langgenius/dify", "query": "docker compose"}
    )
    assert degraded.ok is True
    assert DOCS_UNAVAILABLE_NOTE in degraded.content

    # legacy 引擎端到端流式调用 search_repo_docs
    monkeypatch.setenv("CHAT_GRAPH_ENGINE", "legacy")
    get_settings.cache_clear()

    async def _fake_search_docs(
        self: DocToolExecutor, *, repo_id: int, query: str, top_k: int = 4
    ) -> list[EvidenceHit]:
        return [
            EvidenceHit(
                section="Docker Compose",
                snippet="cd docker && docker compose up -d",
                source_url="https://github.com/langgenius/dify/blob/main/README.md#deploy",
                chunk_type="readme",
                score=0.93,
            )
        ]

    monkeypatch.setattr(DocToolExecutor, "search_repo_docs", _fake_search_docs)

    class _LegacyScriptLlm:
        def __init__(self) -> None:
            self.calls: list[list[Any]] = []
            self._scripts = [
                [
                    _tool_chunk(
                        "search_repo_docs",
                        {"fullName": "langgenius/dify", "query": "docker 部署"},
                        call_id="legacy_doc_1",
                    )
                ],
                [AIMessageChunk(content="可使用 docker compose up -d 启动。")],
            ]

        async def astream(self, messages: list[Any]) -> Any:
            self.calls.append(list(messages))
            for ch in self._scripts.pop(0):
                yield ch

    llm = _LegacyScriptLlm()
    monkeypatch.setattr(chat_api, "build_llm", lambda settings: llm)
    monkeypatch.setattr(chat_api, "build_backend", lambda settings: _StubChatBackend())

    res = client.post(
        CHAT_PATH,
        headers=USER_HEADER,
        json={"messages": [{"role": "user", "content": "langgenius/dify 怎么用 docker 部署？"}]},
    )
    assert res.status_code == 200
    events = _parse_sse(res.text)
    assert [name for name, _ in events] == [
        "meta",
        "status",
        "status",
        "tool",
        "status",
        "delta",
        "done",
    ]
    tool_ev = next(data for name, data in events if name == "tool")
    assert tool_ev["name"] == "search_repo_docs"
    assert tool_ev["ok"] is True
    assert "docker compose up -d" in str(llm.calls[1][-1].content)
