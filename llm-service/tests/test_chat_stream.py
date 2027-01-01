import asyncio
import json
import time
from typing import Any

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    ToolMessage,
)
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langgraph.checkpoint.memory import InMemorySaver

from app.api import chat
from app.clients.backend import BackendError, QuotaExceededError
from app.clients.llm import LlmNotConfiguredError
from app.core.config import Settings, get_settings
from app.graphs.memory import RedisCheckpointSaver
from app.graphs.react_executor import should_rewrite_query, trim_chat_history
from app.tools.doc_tools import EvidenceHit
from app.tools.repo_tools import RepoToolExecutor

USER_HEADER = {"X-User-Id": "7"}
CHAT_PATH = "/ai/chat/stream"


class FakeLlm:
    """按脚本流式返回 chunk；脚本元素为 Exception 时抛出。"""

    def __init__(self, scripts: list[list[Any]]) -> None:
        self._scripts = scripts
        self.calls: list[list[Any]] = []

    async def astream(self, messages: list[Any]):
        self.calls.append(list(messages))
        for item in self._scripts.pop(0):
            if isinstance(item, BaseException):
                raise item
            yield item


class FakeBaseChatModel(BaseChatModel):
    """标准 BaseChatModel 替身：支持 ainvoke（改写）与 astream（主生成/兜底）。"""

    scripts: list[list[Any]]
    rewrite_response: str | None = None
    calls: list[list[Any]] = []
    rewrite_calls: list[list[Any]] = []

    @property
    def _llm_type(self) -> str:
        return "fake_base_chat"

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self

    def _generate(self, messages: list[BaseMessage], **kwargs: Any) -> ChatResult:
        raise NotImplementedError

    async def _agenerate(
        self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kwargs: Any
    ) -> ChatResult:
        if self.rewrite_response is not None and any(
            "指代改写助手" in str(m.content) for m in messages
        ):
            self.rewrite_calls.append(list(messages))
            return ChatResult(
                generations=[ChatGeneration(message=AIMessage(content=self.rewrite_response))]
            )
        self.calls.append(list(messages))
        merged: AIMessageChunk | None = None
        for item in self.scripts.pop(0):
            if isinstance(item, BaseException):
                raise item
            merged = item if merged is None else merged + item
        if merged is None:
            return ChatResult(generations=[ChatGeneration(message=AIMessage(content=""))])
        msg = AIMessage(
            content=merged.content,
            tool_calls=list(getattr(merged, "tool_calls", None) or []),
            usage_metadata=getattr(merged, "usage_metadata", None),
        )
        return ChatResult(generations=[ChatGeneration(message=msg)])

    async def _astream(
        self, messages: list[BaseMessage], stop: Any = None, run_manager: Any = None, **kwargs: Any
    ):
        if self.rewrite_response is not None and any(
            "指代改写助手" in str(m.content) for m in messages
        ):
            self.rewrite_calls.append(list(messages))
            if run_manager and self.rewrite_response:
                await run_manager.on_llm_new_token(self.rewrite_response)
            yield ChatGenerationChunk(message=AIMessageChunk(content=self.rewrite_response))
            return
        self.calls.append(list(messages))
        for item in self.scripts.pop(0):
            if isinstance(item, BaseException):
                raise item
            if run_manager and isinstance(item.content, str) and item.content:
                await run_manager.on_llm_new_token(item.content)
            yield ChatGenerationChunk(message=item)


class FakeBackend:
    def __init__(
        self,
        *,
        quota_error: QuotaExceededError | None = None,
        conversation_error: BackendError | None = None,
    ) -> None:
        self.quota_error = quota_error
        self.conversation_error = conversation_error
        self.conversations: list[dict[str, Any]] = []
        self.messages: list[dict[str, Any]] = []
        self._dedup: dict[tuple[int, str], int] = {}
        self.reserves: list[dict[str, Any]] = []
        self.commits: list[dict[str, Any]] = []
        self.releases: list[dict[str, Any]] = []
        self.metrics: list[dict[str, Any]] = []
        self.github_results: list[dict[str, Any]] = []

    async def reserve_chat_quota(
        self,
        user_id: int,
        *,
        client_key: str,
        fingerprint: str,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if self.quota_error is not None:
            raise self.quota_error
        self.reserves.append(
            {
                "user_id": user_id,
                "client_key": client_key,
                "fingerprint": fingerprint,
                "request_id": request_id,
            }
        )
        return {
            "allowed": True,
            "used": 1,
            "limit": 30,
            "remaining": 29,
            "idemKey": f"key-{client_key[:8]}",
            "replayed": False,
        }

    async def commit_quota(self, **kwargs: Any) -> bool:
        self.commits.append(kwargs)
        return True

    async def release_quota(self, **kwargs: Any) -> bool:
        self.releases.append(kwargs)
        return True

    async def record_ai_metric(self, **kwargs: Any) -> None:
        self.metrics.append(kwargs)

    async def get_conversation(self, conversation_id: int, *, user_id: int) -> dict[str, Any]:
        if self.conversation_error is not None:
            raise self.conversation_error
        return {"id": conversation_id, "userId": user_id}

    async def create_conversation(self, **kwargs: Any) -> int:
        self.conversations.append(kwargs)
        return 101

    async def append_message(self, **kwargs: Any) -> int:
        dedup_key = kwargs.get("dedup_key")
        conv_id = int(kwargs["conversation_id"])
        if dedup_key:
            key = (conv_id, str(dedup_key))
            if key in self._dedup:
                return self._dedup[key]
            msg_id = len(self.messages) + 1
            self._dedup[key] = msg_id
            self.messages.append(kwargs)
            return msg_id
        self.messages.append(kwargs)
        return len(self.messages)

    async def search_repos(self, **kwargs: Any) -> list[dict[str, Any]]:
        return [
            {
                "id": 42,
                "fullName": "langgenius/dify",
                "description": "LLM 应用开发平台",
                "language": "TypeScript",
                "license": "Apache-2.0",
                "stars": 50000,
                "category": "ai",
                "platform": "other",
                "pushedAt": "2025-01-01T00:00:00",
                "topics": ["llm"],
            }
        ]

    async def get_repo(self, full_name: str) -> dict[str, Any]:
        return {"id": 42, "fullName": full_name, "stars": 100}

    async def get_rank(self, **kwargs: Any) -> list[dict[str, Any]]:
        return [{"id": 99, "fullName": "vercel/next.js", "stars": 100}]

    async def search_github(self, *, query: str, limit: int = 6) -> list[dict[str, Any]]:
        return self.github_results[:limit]


def _tool_call_chunk(
    name: str,
    args: dict[str, Any],
    call_id: str = "call_1",
    index: int = 0,
    usage: dict[str, int] | None = None,
) -> AIMessageChunk:
    return AIMessageChunk(
        content="",
        tool_call_chunks=[
            {"name": name, "args": json.dumps(args), "id": call_id, "index": index}
        ],
        usage_metadata=usage,
    )


def _parse(body: str) -> list[tuple[str, dict[str, Any]]]:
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


def _install(monkeypatch: pytest.MonkeyPatch, llm: Any, backend: FakeBackend) -> None:
    monkeypatch.setattr(chat, "build_llm", lambda settings: llm)
    monkeypatch.setattr(chat, "build_backend", lambda settings: backend)


def test_chat_stream_event_order_tool_and_persistence(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    llm = FakeLlm(
        [
            [_tool_call_chunk("search_repos", {"q": "知识库"})],
            [AIMessageChunk(content="推荐 "), AIMessageChunk(content="dify。")],
        ]
    )
    backend = FakeBackend()
    _install(monkeypatch, llm, backend)

    with client.stream(
        "POST",
        CHAT_PATH,
        headers=USER_HEADER,
        json={
            "turnId": "turn-123",
            "messages": [{"role": "user", "content": "有没有自托管知识库"}],
        },
    ) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        body = response.read().decode("utf-8")

    events = _parse(body)
    names = [name for name, _ in events]
    assert names == [
        "meta",
        "status",
        "status",
        "tool",
        "repos",
        "status",
        "delta",
        "delta",
        "done",
    ]
    assert events[0][1]["conversationId"] == 101
    assert events[3][1]["name"] == "search_repos"
    assert events[3][1]["ok"] is True
    assert events[4][1]["items"][0]["fullName"] == "langgenius/dify"
    assert events[-1][1]["conversationId"] == 101

    tool_messages = [m for m in llm.calls[1] if isinstance(m, ToolMessage)]
    assert len(tool_messages) == 1
    assert "[TOOL_DATA]" in tool_messages[0].content
    assert "[/TOOL_DATA]" in tool_messages[0].content

    assert backend.conversations[0]["user_id"] == 7
    assert [m["role"] for m in backend.messages] == ["user", "assistant"]
    assert backend.messages[1]["content"] == "推荐 dify。"
    assert backend.messages[1]["refs"][0]["fullName"] == "langgenius/dify"

    assert backend.reserves[0]["client_key"] == "turn-123"
    assert backend.commits
    assert backend.commits[0]["idem_key"] == "key-turn-123"
    assert not backend.releases


def test_invalid_conversation_does_not_charge(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    llm = FakeLlm([[AIMessageChunk(content="ok")]])
    backend = FakeBackend(conversation_error=BackendError("会话不存在或无权访问", status=404))
    _install(monkeypatch, llm, backend)

    response = client.post(
        CHAT_PATH,
        headers=USER_HEADER,
        json={
            "turnId": "turn-bad",
            "conversationId": 999,
            "messages": [{"role": "user", "content": "继续"}],
        },
    )

    assert response.status_code == 404
    assert response.json()["code"] == "conversation_not_found"
    assert backend.reserves == []
    assert backend.commits == []
    assert backend.releases == []
    assert not llm.calls


def test_chat_stream_requires_login(client) -> None:
    response = client.post(
        CHAT_PATH,
        json={"messages": [{"role": "user", "content": "hi"}]},
    )
    assert response.status_code == 401
    assert response.json()["code"] == "unauthorized"


def test_chat_stream_quota_exceeded(client, monkeypatch: pytest.MonkeyPatch) -> None:
    llm = FakeLlm([[AIMessageChunk(content="不会执行")]])
    backend = FakeBackend(
        quota_error=QuotaExceededError(
            "今日 AI 对话额度已用完",
            used=30,
            limit=30,
            reset_at="2026-01-02T00:00:00+08:00",
        )
    )
    _install(monkeypatch, llm, backend)

    response = client.post(
        CHAT_PATH,
        headers=USER_HEADER,
        json={"messages": [{"role": "user", "content": "hi"}]},
    )
    assert response.status_code == 429
    body = response.json()
    assert body["code"] == "quota_exceeded"
    assert body["limit"] == 30
    assert not llm.calls


def test_chat_stream_llm_not_configured(client, monkeypatch: pytest.MonkeyPatch) -> None:
    def _raise(settings: Any) -> Any:
        raise LlmNotConfiguredError("missing")

    monkeypatch.setattr(chat, "build_llm", _raise)
    monkeypatch.setattr(chat, "build_backend", lambda settings: FakeBackend())

    response = client.post(
        CHAT_PATH,
        headers=USER_HEADER,
        json={"messages": [{"role": "user", "content": "hi"}]},
    )
    assert response.status_code == 503
    assert response.json()["code"] == "llm_not_configured"
    assert "LLM_API_KEY" not in response.text


def test_chat_stream_trims_history_by_char_budget(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CHAT_HISTORY_CHAR_BUDGET", "500")
    get_settings.cache_clear()

    llm = FakeLlm([[AIMessageChunk(content="ok")]])
    backend = FakeBackend()
    _install(monkeypatch, llm, backend)

    messages = [
        {
            "role": "user" if index % 2 == 0 else "assistant",
            "content": f"第 {index} 条 " + ("x" * 90),
        }
        for index in range(10)
    ]
    messages.append({"role": "user", "content": "最后一个问题是什么开源项目最好"})
    response = client.post(CHAT_PATH, headers=USER_HEADER, json={"messages": messages})
    assert response.status_code == 200
    response.read()

    first_call = llm.calls[0]
    # system + 被裁剪后的最近若干轮（总字符 <= 预算，远小于 11 条）
    assert len(first_call) < 11
    assert first_call[-1].content == "最后一个问题是什么开源项目最好"


def test_trim_chat_history_preserves_tool_pairs() -> None:
    msgs: list[BaseMessage] = [
        HumanMessage(content="第一轮老问题" + ("a" * 300)),
        AIMessage(content="第一轮老回答" + ("b" * 300)),
        HumanMessage(content="第二轮问题"),
        AIMessage(
            content="",
            tool_calls=[{"name": "search_repos", "args": {"q": "rag"}, "id": "tc1"}],
        ),
        ToolMessage(content="[TOOL_DATA]{}[/TOOL_DATA]", tool_call_id="tc1", name="search_repos"),
    ]
    trimmed = trim_chat_history(msgs, char_budget=250)
    # 必须从 HumanMessage 起头，保证 AI(tool_calls) 与 ToolMessage 成对不被拆散
    assert isinstance(trimmed[0], HumanMessage)
    assert trimmed[0].content == "第二轮问题"
    assert isinstance(trimmed[1], AIMessage)
    assert isinstance(trimmed[2], ToolMessage)


def test_chat_stream_retries_once_then_falls_back(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    llm = FakeLlm(
        [
            [RuntimeError("first failure")],
            [RuntimeError("second failure")],
        ]
    )
    backend = FakeBackend()
    _install(monkeypatch, llm, backend)

    with client.stream(
        "POST",
        CHAT_PATH,
        headers=USER_HEADER,
        json={"messages": [{"role": "user", "content": "hi"}]},
    ) as response:
        body = response.read().decode("utf-8")

    events = _parse(body)
    names = [name for name, _ in events]
    assert names == ["meta", "status", "delta", "done"]
    assert "暂时不可用" in events[2][1]["text"]
    assert len(llm.calls) == 2


def test_chat_stream_parallel_tool_calls(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 同一轮模型并发发起两个 tool_call：验证工具确实并发而非串行等待
    active = 0
    max_active = 0

    class SlowBackend(FakeBackend):
        async def get_repo(self, full_name: str) -> dict[str, Any]:
            nonlocal active, max_active
            active += 1
            max_active = max(max_active, active)
            await asyncio.sleep(0.05)
            active -= 1
            return {"id": 1, "fullName": full_name, "stars": 123}

    chunk = AIMessageChunk(
        content="",
        tool_call_chunks=[
            {"name": "get_repo", "args": json.dumps({"fullName": "a/one"}), "id": "c1", "index": 0},
            {"name": "get_repo", "args": json.dumps({"fullName": "b/two"}), "id": "c2", "index": 1},
        ],
    )
    llm = FakeLlm([[chunk], [AIMessageChunk(content="对比入口在这里")]])
    backend = SlowBackend()
    _install(monkeypatch, llm, backend)

    response = client.post(
        CHAT_PATH,
        headers=USER_HEADER,
        json={"messages": [{"role": "user", "content": "查一下 a/one 和 b/two"}]},
    )
    assert response.status_code == 200
    events = _parse(response.text)
    tool_events = [e for e in events if e[0] == "tool"]
    assert len(tool_events) == 2
    assert max_active == 2
    repos_events = [e for e in events if e[0] == "repos"]
    assert {r["fullName"] for r in repos_events[-1][1]["items"]} == {"a/one", "b/two"}


def test_chat_stream_budget_exhausted_triggers_unbound_fallback(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CHAT_TOOL_ROUND_LIMIT", "1")
    get_settings.cache_clear()

    # 第 1 轮调用工具，第 2 轮仍尝试调用工具（触发预算上限）→ 剥离并走图外无工具兜底
    llm = FakeLlm(
        [
            [_tool_call_chunk("search_repos", {"q": "rag"}, call_id="c1")],
            [_tool_call_chunk("get_rank", {"type": "total"}, call_id="c2")],
            [AIMessageChunk(content="基于已查到的 langgenius/dify 给出最终建议。")],
        ]
    )
    backend = FakeBackend()
    _install(monkeypatch, llm, backend)

    response = client.post(
        CHAT_PATH,
        headers=USER_HEADER,
        json={"messages": [{"role": "user", "content": "推荐 RAG 项目"}]},
    )
    assert response.status_code == 200
    events = _parse(response.text)
    tool_events = [e for e in events if e[0] == "tool"]
    # 只执行了 1 轮工具，第 2 次工具请求被 post_model_hook 拦截
    assert len(tool_events) == 1
    deltas = "".join(e[1]["text"] for e in events if e[0] == "delta")
    assert "langgenius/dify" in deltas


def test_chat_stream_conditional_query_rewrite(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert not should_rewrite_query([HumanMessage(content="帮我找一个可自托管的开源知识库")])
    assert should_rewrite_query(
        [
            HumanMessage(content="RAGFlow 怎么部署"),
            AIMessage(content="可用 Docker Compose"),
            HumanMessage(content="那 Go 的呢？"),
        ]
    )

    llm = FakeBaseChatModel(
        scripts=[[AIMessageChunk(content="推荐基于 Go 的项目。")]],
        rewrite_response='{"standaloneQuery": "推荐一个 Go 语言实现的 RAG 项目"}',
        calls=[],
        rewrite_calls=[],
    )
    backend = FakeBackend()
    _install(monkeypatch, llm, backend)

    response = client.post(
        CHAT_PATH,
        headers=USER_HEADER,
        json={
            "messages": [
                {"role": "user", "content": "RAGFlow 怎么部署"},
                {"role": "assistant", "content": "支持 Docker 部署。"},
                {"role": "user", "content": "那 Go 的呢？"},
            ]
        },
    )
    assert response.status_code == 200
    events = _parse(response.text)
    deltas = "".join(e[1]["text"] for e in events if e[0] == "delta")
    # 改写模型的 JSON 不得泄漏到 delta，只包含主回答文本
    assert "standaloneQuery" not in deltas
    assert deltas == "推荐基于 Go 的项目。"
    assert len(llm.rewrite_calls) == 1
    assert any(
        "推荐一个 Go 语言实现的 RAG 项目" in str(m.content) for m in llm.calls[0]
    )


async def test_chat_stream_resume_from_checkpoint_idempotent(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    saver = InMemorySaver()
    monkeypatch.setattr(chat, "create_checkpointer", lambda settings: saver)

    # 先模拟一次在 tools 节点完成后中断的断点（同一 turnId）
    class InterruptAfterToolLlm(FakeBaseChatModel):
        async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
            self.calls.append(list(messages))
            script = self.scripts.pop(0)
            for item in script:
                if isinstance(item, BaseException):
                    raise item
                yield ChatGenerationChunk(message=item)

    first_llm = InterruptAfterToolLlm(
        scripts=[
            [
                _tool_call_chunk(
                    "search_repos",
                    {"q": "知识库"},
                    call_id="c1",
                    usage={"input_tokens": 10, "output_tokens": 2, "total_tokens": 12},
                )
            ],
            [RuntimeError("network drop")],
            [RuntimeError("network drop again")],
        ],
        calls=[],
    )
    backend = FakeBackend()
    _install(monkeypatch, first_llm, backend)

    res1 = client.post(
        CHAT_PATH,
        headers=USER_HEADER,
        json={
            "turnId": "turn-resume-1",
            "conversationId": 101,
            "messages": [{"role": "user", "content": "找个知识库"}],
        },
    )
    assert res1.status_code == 200
    events1 = _parse(res1.text)
    assert any(e[0] == "tool" for e in events1)

    # 重连：携带同一 turnId，从最后完成节点（tools 后）直接进入回答阶段，不再重跑工具
    second_llm = InterruptAfterToolLlm(
        scripts=[
            [
                AIMessageChunk(
                    content="断点恢复后的完整回答。",
                    usage_metadata={
                        "input_tokens": 20,
                        "output_tokens": 5,
                        "total_tokens": 25,
                    },
                )
            ]
        ],
        calls=[],
    )
    _install(monkeypatch, second_llm, backend)
    res2 = client.post(
        CHAT_PATH,
        headers=USER_HEADER,
        json={
            "turnId": "turn-resume-1",
            "conversationId": 101,
            "persistUser": False,
            "messages": [{"role": "user", "content": "找个知识库"}],
        },
    )
    assert res2.status_code == 200
    events2 = _parse(res2.text)
    meta2 = events2[0][1]
    assert meta2.get("resumed") is True
    assert meta2.get("replay") is True
    # 已完成的 search_repos 工具没有重跑
    assert not any(e[0] == "tool" for e in events2)
    assert "".join(e[1]["text"] for e in events2 if e[0] == "delta") == "断点恢复后的完整回答。"
    # 恢复后的 done 累计断点前的 token，而不是从 0 重算
    done2 = next(data for name, data in events2 if name == "done")
    assert done2["tokensIn"] == 30
    assert done2["tokensOut"] == 7
    # 用户消息按 turnId+role 去重不重复落库
    user_msgs = [m for m in backend.messages if m["role"] == "user"]
    assert len(user_msgs) == 1


def test_chat_stream_checkpoint_degrades_gracefully(
    client, monkeypatch: pytest.MonkeyPatch
) -> None:
    broken_saver = RedisCheckpointSaver("redis://127.0.0.1:9/1")
    monkeypatch.setattr(chat, "create_checkpointer", lambda settings: broken_saver)

    llm = FakeLlm([[AIMessageChunk(content="降级仍可完成")]])
    backend = FakeBackend()
    _install(monkeypatch, llm, backend)

    started = time.perf_counter()
    response = client.post(
        CHAT_PATH,
        headers=USER_HEADER,
        json={"messages": [{"role": "user", "content": "你好"}]},
    )
    elapsed = time.perf_counter() - started
    assert response.status_code == 200
    events = _parse(response.text)
    assert "".join(e[1]["text"] for e in events if e[0] == "delta") == "降级仍可完成"
    assert elapsed < 3.0


async def test_retrieve_repos_web_fallback_and_doc_tools(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = Settings(
        chat_web_fallback_enabled=True,
        chat_web_fallback_min_results=6,
        chat_web_fallback_max_items=3,
        rerank_enabled=True,
        rerank_api_key="dummy-key",
    )
    backend = FakeBackend()
    backend.github_results = [
        {
            "fullName": "langgenius/dify",  # 与本地重复，应去重
            "description": "dup",
            "stars": 50000,
            "topics": [],
            "readmeSnippet": "dup",
        },
        {
            "fullName": "infiniflow/ragflow",
            "description": "RAG engine",
            "language": "Python",
            "license": "Apache-2.0",
            "stars": 30000,
            "topics": ["rag"],
            "readmeSnippet": "docker compose up -d",
        },
    ]

    class FakeReranker:
        enabled = True

        async def score(self, query: str, docs: list[str]) -> list[float]:
            return [0.82 for _ in docs]

    class FakeMatchRunner:
        def __init__(self, **kwargs: Any) -> None:
            pass

        async def retrieve_candidates(self, **kwargs: Any) -> tuple[list[dict[str, Any]], Any]:
            from app.schemas.match import Requirement

            return (
                [
                    {
                        "repo": {"id": 42, "fullName": "langgenius/dify", "stars": 50000},
                        "fit": 0.9,
                        "breakdown": {"semantic": 0.88},
                        "reasons": ["高相关"],
                        "risks": [],
                        "conditions": [],
                        "evidence": [
                            {
                                "section": "Deploy",
                                "snippet": "docker compose up",
                                "sourceUrl": "https://github.com/langgenius/dify",
                            }
                        ],
                    }
                ],
                Requirement(goal="rag", search_query="rag engine", keywords=["rag"]),
            )

    import app.graphs.match_graph as match_graph_mod

    monkeypatch.setattr(match_graph_mod, "MatchRunner", FakeMatchRunner)

    executor = RepoToolExecutor(
        backend,  # type: ignore[arg-type]
        settings=settings,
        vector=object(),  # type: ignore[arg-type]
        embedding=object(),  # type: ignore[arg-type]
        reranker=FakeReranker(),  # type: ignore[arg-type]
        user_id=7,
    )

    # 1. retrieve_repos：本地不足 6 条，触发联网补充，去重后补上 infiniflow/ragflow 且带 web 标记
    outcome = await executor.execute("retrieve_repos", {"q": "开源 RAG"})
    assert outcome.ok is True
    by_name = {r["fullName"]: r for r in outcome.refs}
    assert by_name["langgenius/dify"]["source"] == "index"
    assert by_name["langgenius/dify"]["indexed"] is True
    assert by_name["infiniflow/ragflow"]["source"] == "web"
    assert by_name["infiniflow/ragflow"]["indexed"] is False

    # 2. search_repo_docs：返回 evidence + sourceUrl，且不把证据塞进 refs
    class FakeDocs:
        async def search_repo_docs(self, **kwargs: Any) -> list[EvidenceHit]:
            return [
                EvidenceHit(
                    section="Deployment",
                    snippet="docker compose up -d",
                    source_url="https://github.com/langgenius/dify/blob/main/README.md",
                    chunk_type="readme",
                    score=0.91,
                )
            ]

    executor._docs = FakeDocs()  # type: ignore[assignment]
    doc_outcome = await executor.execute(
        "search_repo_docs", {"fullName": "langgenius/dify", "query": "怎么部署"}
    )
    assert doc_outcome.ok is True
    assert [ref["fullName"] for ref in doc_outcome.refs] == ["langgenius/dify"]
    assert "snippet" not in doc_outcome.refs[0]
    assert "sourceUrl" in doc_outcome.content
    assert "https://github.com/langgenius/dify/blob/main/README.md" in doc_outcome.content

    # 3. 单工具超时返回 ok=false，不抛异常
    async def slow_repo(full_name: str) -> dict[str, Any]:
        await asyncio.sleep(0.3)
        return {"fullName": full_name}

    executor._settings = Settings(chat_tool_timeout_seconds=0.05)
    monkeypatch.setattr(backend, "get_repo", slow_repo)
    # _timeout_for 至少 1s，通过覆盖 _timeout_for 测试超时分支
    monkeypatch.setattr(executor, "_timeout_for", lambda name: 0.05)
    timeout_outcome = await executor.execute("get_repo", {"fullName": "a/b"})
    assert timeout_outcome.ok is False
    assert "超时" in timeout_outcome.content


def test_chat_stream_legacy_engine(client, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHAT_GRAPH_ENGINE", "legacy")
    get_settings.cache_clear()

    llm = FakeLlm([[AIMessageChunk(content="legacy ok")]])
    backend = FakeBackend()
    _install(monkeypatch, llm, backend)

    response = client.post(
        CHAT_PATH,
        headers=USER_HEADER,
        json={"messages": [{"role": "user", "content": "hi"}]},
    )
    assert response.status_code == 200
    events = _parse(response.text)
    assert "".join(e[1]["text"] for e in events if e[0] == "delta") == "legacy ok"
