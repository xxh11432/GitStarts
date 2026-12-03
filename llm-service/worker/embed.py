"""Chunk embedding：按 hash 去重，批量编码，避免重复计算。"""

from __future__ import annotations

from collections import OrderedDict

import structlog

from app.services.embedding import EmbeddingInputError, EmbeddingService
from worker.chunk import Chunk

logger = structlog.get_logger("embed")

# 1024 维向量以 Python float 列表缓存约 32 MB 上限；增量轮次重复内容很少，
# 把上限从 8192 收紧，避免全量重建时 worker 常驻内存持续上涨。
_MAX_CACHE = 1024


class EmbeddingCache:
    def __init__(self, service: EmbeddingService, *, max_items: int = _MAX_CACHE) -> None:
        self._service = service
        self._cache: OrderedDict[str, list[float]] = OrderedDict()
        self._max_items = max_items

    async def embed(self, chunks: list[Chunk]) -> dict[str, list[float]]:
        """返回 chunk_hash → 向量；同一 hash 只编码一次。"""
        pending: dict[str, str] = {}
        result: dict[str, list[float]] = {}
        for chunk in chunks:
            if chunk.chunk_hash in self._cache:
                self._cache.move_to_end(chunk.chunk_hash)
                result[chunk.chunk_hash] = self._cache[chunk.chunk_hash]
            else:
                pending.setdefault(chunk.chunk_hash, chunk.content)

        if pending:
            hashes = list(pending)
            texts = [pending[key] for key in hashes]
            try:
                vectors = await self._service.embed_documents(texts)
            except EmbeddingInputError as exc:
                logger.warning(
                    "chunk_batch_rejected",
                    chunks=len(texts),
                    detail=str(exc)[:300],
                )
                vectors = await self._embed_each(hashes, pending)
            embedded = 0
            for key, vector in zip(hashes, vectors, strict=True):
                if vector is None:
                    continue
                result[key] = vector
                self._cache[key] = vector
                self._cache.move_to_end(key)
                embedded += 1
            while len(self._cache) > self._max_items:
                self._cache.popitem(last=False)

            logger.info("chunks_embedded", unique=embedded, total=len(chunks))
        return result

    async def _embed_each(
        self, hashes: list[str], pending: dict[str, str]
    ) -> list[list[float] | None]:
        """批量被供应商拒绝时逐条重试：坏 chunk 只跳过自己，不拖垮整个仓库。"""
        vectors: list[list[float] | None] = []
        skipped = 0
        for key in hashes:
            text = pending[key]
            try:
                vector = await self._service.embed_documents([text])
            except EmbeddingInputError as exc:
                skipped += 1
                logger.warning(
                    "chunk_embedding_skipped",
                    chars=len(text),
                    detail=str(exc)[:300],
                )
                vectors.append(None)
                continue
            vectors.append(vector[0] if vector else None)
        if skipped:
            logger.warning("chunks_skipped", skipped=skipped, total=len(hashes))
        return vectors

    def clear(self) -> None:
        self._cache.clear()
