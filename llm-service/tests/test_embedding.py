import json
from typing import Any

import httpx
import pytest
import respx

from app.core.config import Settings
from app.services.embedding import EmbeddingInputError, EmbeddingService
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
