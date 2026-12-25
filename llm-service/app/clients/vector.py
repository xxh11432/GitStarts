from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

import structlog
from qdrant_client import AsyncQdrantClient, models

from app.core.config import Settings

logger = structlog.get_logger("vector")

_NAMESPACE = uuid.UUID("2c47b0fa-5cb1-4e0a-9d63-0f1f2f0f6a11")

PAYLOAD_INDEXES: dict[str, models.PayloadSchemaType] = {
    "repo_id": models.PayloadSchemaType.INTEGER,
    "language": models.PayloadSchemaType.KEYWORD,
    "category": models.PayloadSchemaType.KEYWORD,
    "license": models.PayloadSchemaType.KEYWORD,
    "platform": models.PayloadSchemaType.KEYWORD,
    "full_name": models.PayloadSchemaType.KEYWORD,
    "chunk_type": models.PayloadSchemaType.KEYWORD,
    "stars": models.PayloadSchemaType.INTEGER,
    "pool_type": models.PayloadSchemaType.KEYWORD,
    "track": models.PayloadSchemaType.KEYWORD,
    "difficulty": models.PayloadSchemaType.KEYWORD,
    "skill_kind": models.PayloadSchemaType.KEYWORD,
    "has_docker_compose": models.PayloadSchemaType.BOOL,
    "learn_score": models.PayloadSchemaType.INTEGER,
    "in_catalog": models.PayloadSchemaType.BOOL,
}


@dataclass(frozen=True)
class ChunkPoint:
    repo_id: int
    full_name: str
    section: str
    content: str
    chunk_hash: str
    source_url: str
    sha: str
    vector: list[float]
    payload: dict[str, Any]

    @property
    def point_id(self) -> str:
        return str(uuid.uuid5(_NAMESPACE, f"{self.full_name}:{self.chunk_hash}"))


@dataclass(frozen=True)
class VectorHit:
    repo_id: int
    full_name: str
    score: float
    section: str
    content: str
    source_url: str
    chunk_type: str = "readme"


@dataclass(frozen=True)
class VectorGroup:
    """按仓库分组的召回结果：limit 表示仓库数，hits 保留该仓库的最佳证据。"""

    repo_id: int
    full_name: str
    best_score: float
    hits: list[VectorHit]


def build_filter(
    *,
    languages: list[str] | None = None,
    licenses: list[str] | None = None,
    category: str | None = None,
    platforms: list[str] | None = None,
    min_stars: int | None = None,
    repo_id: int | None = None,
    chunk_types: list[str] | None = None,
    pool_types: list[str] | None = None,
    tracks: list[str] | None = None,
    difficulties: list[str] | None = None,
    skill_kinds: list[str] | None = None,
    has_docker_compose: bool | None = None,
    min_learn_score: int | None = None,
    in_catalog_only: bool = False,
) -> models.Filter | None:
    must: list[models.Condition] = []
    if languages:
        must.append(_match_any("language", _case_variants(languages)))
    if platforms:
        must.append(_match_any("platform", _case_variants(platforms)))
    if category:
        must.append(models.FieldCondition(key="category", match=models.MatchValue(value=category)))
    if licenses:
        must.append(
            models.FieldCondition(
                key="license", match=models.MatchAny(any=_case_variants(licenses))
            )
        )
    if min_stars:
        must.append(models.FieldCondition(key="stars", range=models.Range(gte=min_stars)))
    if repo_id:
        must.append(models.FieldCondition(key="repo_id", match=models.MatchValue(value=repo_id)))
    if chunk_types:
        must.append(_match_any("chunk_type", chunk_types))
    for key, values in (
        ("pool_type", pool_types),
        ("track", tracks),
        ("difficulty", difficulties),
        ("skill_kind", skill_kinds),
    ):
        if values:
            must.append(_match_any(key, values))
    if has_docker_compose is not None:
        must.append(
            models.FieldCondition(
                key="has_docker_compose", match=models.MatchValue(value=has_docker_compose)
            )
        )
    if min_learn_score is not None:
        must.append(
            models.FieldCondition(key="learn_score", range=models.Range(gte=min_learn_score))
        )
    if in_catalog_only:
        must.append(models.FieldCondition(key="in_catalog", match=models.MatchValue(value=True)))
    return models.Filter(must=must) if must else None


def _match_any(key: str, values: list[str]) -> models.FieldCondition:
    if len(values) == 1:
        return models.FieldCondition(key=key, match=models.MatchValue(value=values[0]))
    return models.FieldCondition(key=key, match=models.MatchAny(any=values))


def _case_variants(values: list[str]) -> list[str]:
    """Qdrant keyword 匹配大小写敏感；同时尝试常见写法，避免 Python/python、MIT/mit 漏召。"""
    expanded: list[str] = []
    for value in values:
        for variant in (value, value.lower(), value.upper(), value.title()):
            if variant and variant not in expanded:
                expanded.append(variant)
    return expanded


def _to_hit(point: Any) -> VectorHit:
    payload = getattr(point, "payload", None) or {}
    return VectorHit(
        repo_id=int(payload.get("repo_id") or 0),
        full_name=str(payload.get("full_name") or ""),
        score=float(point.score),
        section=str(payload.get("section") or ""),
        content=str(payload.get("content") or ""),
        source_url=str(payload.get("source_url") or ""),
        chunk_type=str(payload.get("chunk_type") or "readme"),
    )


class VectorStore:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: AsyncQdrantClient | None = None

    @property
    def collection(self) -> str:
        return self._settings.qdrant_collection

    def _connect(self) -> AsyncQdrantClient:
        if self._client is None:
            self._client = AsyncQdrantClient(
                url=self._settings.qdrant_url,
                api_key=self._settings.qdrant_api_key or None,
                timeout=self._settings.github_timeout_seconds,
            )
        return self._client

    async def ensure_collection(self) -> bool:
        """幂等创建集合与 payload 索引；返回是否新建。"""
        client = self._connect()
        created = False
        exists = await client.collection_exists(self.collection)
        if not exists:
            quantization = None
            if self._settings.qdrant_quantization_enabled:
                quantization = models.ScalarQuantization(
                    scalar=models.ScalarQuantizationConfig(
                        type=models.ScalarType.INT8,
                        quantile=self._settings.qdrant_quantization_quantile,
                        memory=models.Memory(self._settings.qdrant_quantization_memory),
                    )
                )
            await client.create_collection(
                collection_name=self.collection,
                vectors_config=models.VectorParams(
                    size=self._settings.llm_embedding_dim,
                    distance=models.Distance.COSINE,
                    # 低内存部署：向量落盘（mmap），避免集合常驻内存随规模增长
                    on_disk=self._settings.qdrant_on_disk,
                ),
                # HNSW 图常驻内存，避免查询时逐跳读盘
                hnsw_config=models.HnswConfigDiff(
                    memory=models.Memory(self._settings.qdrant_hnsw_memory),
                ),
                quantization_config=quantization,
            )
            created = True
            logger.info("collection_created", collection=self.collection)

        for field, schema in PAYLOAD_INDEXES.items():
            try:
                await client.create_payload_index(
                    collection_name=self.collection,
                    field_name=field,
                    field_schema=schema,
                )
            except Exception as exc:  # 索引已存在时也走这里，不影响主流程
                logger.debug("payload_index_skipped", field=field, error=type(exc).__name__)
        return created

    def _search_params(self) -> models.SearchParams | None:
        if not self._settings.qdrant_quantization_enabled:
            return None
        return models.SearchParams(
            quantization=models.QuantizationSearchParams(
                rescore=self._settings.qdrant_quantization_rescore,
                oversampling=self._settings.qdrant_quantization_oversampling,
            )
        )

    async def search(
        self,
        vector: list[float],
        *,
        limit: int,
        query_filter: models.Filter | None = None,
    ) -> list[VectorHit]:
        client = self._connect()
        if not await client.collection_exists(self.collection):
            return []
        response = await client.query_points(
            collection_name=self.collection,
            query=vector,
            limit=max(1, limit),
            query_filter=query_filter,
            search_params=self._search_params(),
            with_payload=True,
        )
        return [
            _to_hit(p) for p in response.points if (p.payload or {}).get("in_catalog") is not False
        ]

    async def search_groups(
        self,
        vector: list[float],
        *,
        limit: int,
        group_size: int = 2,
        query_filter: models.Filter | None = None,
    ) -> list[VectorGroup]:
        """仓库级召回：group_by=repo_id，limit 表示最多返回多少个仓库。

        repo_id 已有 payload 索引，因此不需要重建集合；分组失败由调用方降级到 search()。
        """
        client = self._connect()
        if not await client.collection_exists(self.collection):
            return []
        response = await client.query_points_groups(
            collection_name=self.collection,
            query=vector,
            group_by="repo_id",
            group_size=max(1, group_size),
            limit=max(1, limit),
            query_filter=query_filter,
            search_params=self._search_params(),
            with_payload=[
                "repo_id",
                "full_name",
                "section",
                "content",
                "source_url",
                "chunk_type",
                "in_catalog",
            ],
        )
        groups: list[VectorGroup] = []
        for group in response.groups:
            hits = [
                _to_hit(p) for p in group.hits if (p.payload or {}).get("in_catalog") is not False
            ]
            hits = [hit for hit in hits if hit.full_name and hit.repo_id]
            if not hits:
                continue
            groups.append(
                VectorGroup(
                    repo_id=hits[0].repo_id,
                    full_name=hits[0].full_name,
                    best_score=max(hit.score for hit in hits),
                    hits=hits,
                )
            )
        groups.sort(key=lambda item: item.best_score, reverse=True)
        return groups

    async def has_chunks(self, repo_id: int, chunk_type: str) -> bool:
        """判断某个仓库是否已有指定类型的向量块，供摘要补索引使用。"""
        client = self._connect()
        if not await client.collection_exists(self.collection):
            return False
        result = await client.count(
            collection_name=self.collection,
            count_filter=build_filter(repo_id=repo_id, chunk_types=[chunk_type]),
            exact=False,
        )
        return result.count > 0

    async def upsert_chunks(self, points: list[ChunkPoint]) -> int:
        if not points:
            return 0
        client = self._connect()
        batch = max(1, self._settings.embedding_batch_size * 2)
        for start in range(0, len(points), batch):
            group = points[start : start + batch]
            await client.upsert(
                collection_name=self.collection,
                points=[
                    models.PointStruct(
                        id=point.point_id,
                        vector=point.vector,
                        payload=point.payload,
                    )
                    for point in group
                ],
                wait=False,
            )
        return len(points)

    async def delete_repo(self, repo_id: int, *, chunk_type: str | None = None) -> None:
        client = self._connect()
        conditions: list[models.Condition] = [
            models.FieldCondition(key="repo_id", match=models.MatchValue(value=repo_id))
        ]
        if chunk_type:
            conditions.append(
                models.FieldCondition(key="chunk_type", match=models.MatchValue(value=chunk_type))
            )
        await client.delete(
            collection_name=self.collection,
            points_selector=models.FilterSelector(filter=models.Filter(must=conditions)),
            wait=False,
        )

    async def count(self) -> int:
        client = self._connect()
        if not await client.collection_exists(self.collection):
            return 0
        result = await client.count(collection_name=self.collection, exact=False)
        return int(result.count)

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None
