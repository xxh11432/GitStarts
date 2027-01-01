from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest
import respx

from app.core.config import Settings
from app.services import embedding as embedding_module
from app.services.embedding import (
    EmbeddingError,
    EmbeddingInputError,
    EmbeddingService,
    aclose_embedding_client,
)
from worker.chunk import Chunk
from worker.embed import EmbeddingCache

URL = "https://embed.test/v1/embeddings"


def _settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "environment": "test",
        "embedding_provider": "api",
        "embedding_base_url": "https://embed.test/v1",
        "embedding_api_key": "test-key",
        "llm_embedding_dim": 2,
        "embedding_batch_size": 4,
        "request_timeout_seconds": 5,
    }
    base.update(overrides)
    return Settings(**base)


@pytest.fixture(autouse=True)
async def _reset_shared_client() -> AsyncIterator[None]:
    # pytest-asyncio 每个用例一个新 loop：用例前后都重置共享连接池，避免跨用例残留
    await aclose_embedding_client()
    yield
    await aclose_embedding_client()


def _ok_responder(request: httpx.Request) -> httpx.Response:
    body = json.loads(request.content)
    return httpx.Response(
        200,
        json={
            "data": [
                {"index": index, "embedding": [0.1, 0.2]} for index in range(len(body["input"]))
            ]
        },
    )


@respx.mock
async def test_embed_api_reuses_shared_client() -> None:
    route = respx.post(URL).mock(side_effect=_ok_responder)
    service = EmbeddingService(_settings())
    assert await service.embed_query("a") == [0.1, 0.2]
    first = embedding_module._http_client
    assert first is not None and not first.is_closed

    assert await service.embed_documents(["b", "c"]) == [[0.1, 0.2], [0.1, 0.2]]
    # 不同实例（如 worker 各自 new 的 EmbeddingService）也共享同一连接池
    other = EmbeddingService(_settings())
    assert await other.embed_queries(["d"]) == [[0.1, 0.2]]
    assert embedding_module._http_client is first
    assert not first.is_closed
    assert route.call_count == 3


@respx.mock
async def test_embed_api_keeps_request_body_and_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    timeouts: list[Any] = []
    original_post = httpx.AsyncClient.post

    async def spy_post(self: httpx.AsyncClient, url: str, **kwargs: Any) -> httpx.Response:
        timeouts.append(kwargs.get("timeout"))
        return await original_post(self, url, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "post", spy_post)
    route = respx.post(URL).mock(side_effect=_ok_responder)
    service = EmbeddingService(_settings(request_timeout_seconds=7))
    await service.embed_query("hello")
    request = route.calls.last.request
    assert json.loads(request.content) == {
        "model": service._settings.llm_embedding_model,
        "input": [service._query("hello")],
    }
    assert request.headers["Authorization"] == "Bearer test-key"
    # 共享客户端下每次请求仍使用 settings 中的超时
    assert timeouts == [7.0]


@respx.mock
async def test_aclose_embedding_client_is_idempotent_and_rebuilds() -> None:
    route = respx.post(URL).mock(side_effect=_ok_responder)
    service = EmbeddingService(_settings())
    await service.embed_query("a")
    first = embedding_module._http_client
    assert first is not None

    await aclose_embedding_client()
    assert first.is_closed
    assert embedding_module._http_client is None
    await aclose_embedding_client()  # 幂等：重复关闭不报错

    assert await service.embed_query("b") == [0.1, 0.2]
    second = embedding_module._http_client
    assert second is not None and second is not first
    assert not second.is_closed
    assert route.call_count == 2


@respx.mock
async def test_shared_client_rebuilt_when_event_loop_changes() -> None:
    respx.post(URL).mock(side_effect=_ok_responder)
    service = EmbeddingService(_settings())
    await service.embed_query("a")
    first = embedding_module._http_client
    assert first is not None

    # 模拟连接池由另一个（已关闭的）loop 创建：必须重建而不是跨 loop 复用
    stale_loop = asyncio.new_event_loop()
    stale_loop.close()
    embedding_module._http_client_loop = stale_loop
    second: httpx.AsyncClient | None = None
    try:
        assert await service.embed_query("b") == [0.1, 0.2]
        second = embedding_module._http_client
        assert second is not None and second is not first
        assert embedding_module._http_client_loop is asyncio.get_running_loop()

        # 跨 loop 调用 aclose 时安全丢弃引用，不触发跨 loop 关闭异常
        embedding_module._http_client_loop = stale_loop
        await aclose_embedding_client()
        assert embedding_module._http_client is None
        assert embedding_module._http_client_loop is None
        assert not second.is_closed
    finally:
        await first.aclose()
        if second is not None and not second.is_closed:
            await second.aclose()


@respx.mock
async def test_embed_api_server_error_retries_then_raises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    delays: list[float] = []

    async def fake_sleep(delay: float) -> None:
        if delay > 0:
            delays.append(delay)

    monkeypatch.setattr(embedding_module.asyncio, "sleep", fake_sleep)
    route = respx.post(URL).mock(return_value=httpx.Response(503, text="busy"))
    service = EmbeddingService(_settings())
    with pytest.raises(EmbeddingError, match="503"):
        await service.embed_query("a")
    assert route.call_count == 3
    assert delays == [1.0, 2.0]
    # 错误路径不关闭共享连接池
    client = embedding_module._http_client
    assert client is not None and not client.is_closed


@respx.mock
async def test_embed_api_timeout_propagates_unchanged() -> None:
    route = respx.post(URL).mock(side_effect=httpx.ReadTimeout("timed out"))
    service = EmbeddingService(_settings())
    with pytest.raises(httpx.ReadTimeout):
        await service.embed_query("a")
    assert route.call_count == 1
    client = embedding_module._http_client
    assert client is not None and not client.is_closed


@respx.mock
async def test_embed_api_bisects_rejected_batch() -> None:
    def responder(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if any("bad" in text for text in body["input"]):
            return httpx.Response(400, json={"code": 20015, "message": "invalid"})
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": index, "embedding": [0.1, 0.2]}
                    for index in range(len(body["input"]))
                ]
            },
        )

    route = respx.post(URL).mock(side_effect=responder)
    service = EmbeddingService(_settings())
    with pytest.raises(EmbeddingInputError):
        await service.embed_documents(["good-a", "bad-chunk", "good-b"])
    # 批量被拒后二分定位，而不是整批直接失败
    assert route.call_count >= 2


class _RejectingService:
    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if len(texts) > 1:
            raise EmbeddingInputError("batch rejected")
        if texts[0].startswith("bad"):
            raise EmbeddingInputError("bad input")
        return [[0.1, 0.2]]


async def test_embedding_cache_skips_only_rejected_chunk() -> None:
    cache = EmbeddingCache(_RejectingService(), max_items=10)  # type: ignore[arg-type]
    chunks = [
        Chunk(section="README", content="good-one", token_count=1, chunk_hash="h1"),
        Chunk(section="README", content="bad-one", token_count=1, chunk_hash="h2"),
        Chunk(section="README", content="good-two", token_count=1, chunk_hash="h3"),
    ]
    vectors = await cache.embed(chunks)
    assert set(vectors) == {"h1", "h3"}
    assert vectors["h1"] == [0.1, 0.2]
