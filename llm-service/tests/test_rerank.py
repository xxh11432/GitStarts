from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
import respx

from app.clients import rerank as rerank_module
from app.clients.rerank import RerankClient, RerankError, aclose_rerank_client
from app.core.config import Settings

URL = "https://rerank.test/v1/rerank"


def _settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "environment": "test",
        "rerank_enabled": True,
        "rerank_base_url": "https://rerank.test/v1",
        "rerank_api_key": "test-key",
        "rerank_model": "BAAI/bge-reranker-v2-m3",
        "rerank_batch_size": 10,
    }
    base.update(overrides)
    return Settings(**base)


@pytest.fixture(autouse=True)
async def _reset_shared_client() -> AsyncIterator[None]:
    # pytest-asyncio 每个用例一个新 loop：用例前后都重置共享连接池，避免跨用例残留
    await aclose_rerank_client()
    yield
    await aclose_rerank_client()


def _uniform_responder(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    return httpx.Response(
        200,
        json={
            "results": [
                {"index": index, "relevance_score": 0.2} for index in range(len(body["documents"]))
            ]
        },
    )


@respx.mock
async def test_score_aligns_with_document_order() -> None:
    respx.post(URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {"index": 2, "relevance_score": 0.9},
                    {"index": 0, "relevance_score": 0.1},
                    {"index": 1, "relevance_score": 0.5},
                ]
            },
        )
    )
    client = RerankClient(_settings())
    scores = await client.score("知识库", ["a", "b", "c"])
    assert scores == pytest.approx([0.1, 0.5, 0.9])


@respx.mock
async def test_score_splits_batches() -> None:
    def responder(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "results": [
                    {"index": index, "relevance_score": 0.2}
                    for index in range(len(body["documents"]))
                ]
            },
        )

    route = respx.post(URL).mock(side_effect=responder)
    client = RerankClient(_settings(rerank_batch_size=2))
    scores = await client.score("知识库", ["a", "b", "c"])
    assert scores == pytest.approx([0.2, 0.2, 0.2])
    assert route.call_count == 2


@respx.mock
async def test_score_reuses_shared_client_across_instances() -> None:
    route = respx.post(URL).mock(side_effect=_uniform_responder)
    # match/chat 每个请求都 new RerankClient，连接池必须跨实例复用
    await RerankClient(_settings(rerank_batch_size=2)).score("q", ["a", "b", "c"])
    first = rerank_module._http_client
    assert first is not None and not first.is_closed

    await RerankClient(_settings()).score("q", ["d"])
    assert rerank_module._http_client is first
    assert not first.is_closed
    assert route.call_count == 3


@respx.mock
async def test_score_keeps_request_body_and_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    timeouts: list[Any] = []
    original_post = httpx.AsyncClient.post

    async def spy_post(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        timeouts.append(kwargs.get("timeout"))
        return await original_post(self, url, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "post", spy_post)
    route = respx.post(URL).mock(side_effect=_uniform_responder)
    client = RerankClient(_settings(rerank_timeout_seconds=7.5))
    await client.score("q" * 400, ["x" * 900])
    request = route.calls.last.request
    assert json.loads(request.content) == {
        "model": "BAAI/bge-reranker-v2-m3",
        "query": "q" * 300,
        "documents": ["x" * 800],
        "top_n": 1,
        "return_documents": False,
    }
    assert request.headers["Authorization"] == "Bearer test-key"
    assert timeouts == [7.5]


@respx.mock
async def test_aclose_rerank_client_is_idempotent_and_rebuilds() -> None:
    route = respx.post(URL).mock(side_effect=_uniform_responder)
    client = RerankClient(_settings())
    await client.score("q", ["a"])
    first = rerank_module._http_client
    assert first is not None

    await aclose_rerank_client()
    assert first.is_closed
    assert rerank_module._http_client is None
    await aclose_rerank_client()  # 幂等：重复关闭不报错

    assert await client.score("q", ["a"]) == pytest.approx([0.2])
    second = rerank_module._http_client
    assert second is not None and second is not first
    assert not second.is_closed
    assert route.call_count == 2


@respx.mock
async def test_shared_client_rebuilt_when_event_loop_changes() -> None:
    respx.post(URL).mock(side_effect=_uniform_responder)
    client = RerankClient(_settings())
    await client.score("q", ["a"])
    first = rerank_module._http_client
    assert first is not None

    # 模拟连接池由另一个（已关闭的）loop 创建：必须重建而不是跨 loop 复用
    stale_loop = asyncio.new_event_loop()
    stale_loop.close()
    rerank_module._http_client_loop = stale_loop
    second: httpx.AsyncClient | None = None
    try:
        assert await client.score("q", ["a"]) == pytest.approx([0.2])
        second = rerank_module._http_client
        assert second is not None and second is not first
        assert rerank_module._http_client_loop is asyncio.get_running_loop()

        # 跨 loop 调用 aclose 时安全丢弃引用，不触发跨 loop 关闭异常
        rerank_module._http_client_loop = stale_loop
        await aclose_rerank_client()
        assert rerank_module._http_client is None
        assert rerank_module._http_client_loop is None
        assert not second.is_closed
    finally:
        await first.aclose()
        if second is not None and not second.is_closed:
            await second.aclose()


@respx.mock
async def test_score_timeout_retries_then_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    delays: list[float] = []

    async def fake_sleep(delay: float) -> None:
        if delay > 0:
            delays.append(delay)

    monkeypatch.setattr(rerank_module.asyncio, "sleep", fake_sleep)
    route = respx.post(URL).mock(side_effect=httpx.ReadTimeout("timed out"))
    client = RerankClient(_settings())
    with pytest.raises(RerankError, match="ReadTimeout"):
        await client.score("q", ["a"])
    assert route.call_count == 3
    assert delays == [1.0, 2.0]
    # 错误路径不关闭共享连接池
    shared = rerank_module._http_client
    assert shared is not None and not shared.is_closed


async def test_score_requires_api_key() -> None:
    client = RerankClient(_settings(rerank_api_key="", embedding_api_key="", llm_api_key=""))
    assert client.enabled is False
    with pytest.raises(RerankError):
        await client.score("知识库", ["a"])


@respx.mock
async def test_score_raises_on_http_error() -> None:
    respx.post(URL).mock(return_value=httpx.Response(500, json={}))
    client = RerankClient(_settings())
    with pytest.raises(RerankError):
        await client.score("知识库", ["a"])
