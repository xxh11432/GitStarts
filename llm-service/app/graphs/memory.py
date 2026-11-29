"""对话断点持久化：基于标准 Redis 7 实现 LangGraph BaseCheckpointSaver。

设计原则：
1. 不依赖 RedisSearch / RedisJSON 模块，直接复用现有 Redis 7（AOF）即可运行；
2. checkpoint 按 superstep 落盘，单 thread 保留最近 N 个版本，带 TTL 自动淘汰；
3. Redis 不可用时降级为无断点运行并记录告警，绝不阻塞对话主链路。
"""

from __future__ import annotations

import base64
import json
import time
from collections.abc import AsyncIterator, Iterator, Sequence
from typing import Any

import structlog
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    WRITES_IDX_MAP,
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    get_checkpoint_id,
    get_checkpoint_metadata,
)
from redis.asyncio import Redis

from app.core.config import Settings

logger = structlog.get_logger("memory")


def _encode_typed(typed: tuple[str, bytes]) -> list[str]:
    kind, raw = typed
    return [kind, base64.b64encode(raw).decode("ascii")]


def _decode_typed(encoded: Any) -> tuple[str, bytes]:
    if not isinstance(encoded, list) or len(encoded) != 2:
        return "empty", b""
    kind, b64 = encoded
    return str(kind), base64.b64decode(str(b64).encode("ascii"))


def thread_id_for(conversation_id: int | None, *, user_id: int, turn_id: str) -> str:
    if conversation_id is not None:
        return f"chat:{conversation_id}"
    return f"chat:anon:{user_id}:{turn_id}"


class RedisCheckpointSaver(BaseCheckpointSaver[str]):
    """异步 Redis Checkpointer（TTL + 单 thread 版本上限 + 失败降级）。"""

    def __init__(
        self,
        redis_url: str,
        *,
        ttl_seconds: int = 86400,
        max_versions: int = 20,
    ) -> None:
        super().__init__()
        self._url = redis_url
        self._ttl = max(60, ttl_seconds)
        self._max_versions = max(1, max_versions)
        self._redis: Redis | None = None
        self._degraded_until: float = 0.0

    def _connect(self) -> Redis | None:
        if time.monotonic() < self._degraded_until:
            return None
        if self._redis is None:
            self._redis = Redis.from_url(
                self._url,
                decode_responses=True,
                socket_connect_timeout=0.5,
                socket_timeout=1.0,
                retry_on_timeout=False,
            )
        return self._redis

    def _trip_circuit(self) -> None:
        self._degraded_until = time.monotonic() + 30.0

    def _prefix(self, thread_id: str, checkpoint_ns: str) -> str:
        ns = checkpoint_ns or "_"
        return f"chat:ckpt:{thread_id}:{ns}"

    def _versions_key(self, thread_id: str, checkpoint_ns: str) -> str:
        return f"{self._prefix(thread_id, checkpoint_ns)}:versions"

    def _cp_key(self, thread_id: str, checkpoint_ns: str, checkpoint_id: str) -> str:
        return f"{self._prefix(thread_id, checkpoint_ns)}:cp:{checkpoint_id}"

    def _blobs_key(self, thread_id: str, checkpoint_ns: str) -> str:
        return f"{self._prefix(thread_id, checkpoint_ns)}:blobs"

    def _writes_key(self, thread_id: str, checkpoint_ns: str, checkpoint_id: str) -> str:
        return f"{self._prefix(thread_id, checkpoint_ns)}:writes:{checkpoint_id}"

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        configurable = config.get("configurable") or {}
        thread_id = str(configurable.get("thread_id") or "")
        if not thread_id:
            return None
        checkpoint_ns = str(configurable.get("checkpoint_ns") or "")
        checkpoint_id = get_checkpoint_id(config)

        try:
            client = self._connect()
            if client is None:
                return None
            if not checkpoint_id:
                latest = await client.zrevrange(self._versions_key(thread_id, checkpoint_ns), 0, 0)
                if not latest:
                    return None
                checkpoint_id = str(latest[0])

            raw_cp = await client.get(self._cp_key(thread_id, checkpoint_ns, checkpoint_id))
            if not raw_cp:
                return None

            payload = json.loads(raw_cp)
            checkpoint_obj: Checkpoint = self.serde.loads_typed(
                _decode_typed(payload["checkpoint"])
            )
            metadata_obj: CheckpointMetadata = self.serde.loads_typed(
                _decode_typed(payload["metadata"])
            )
            parent_id = payload.get("parent_checkpoint_id")

            blobs = await self._load_blobs(
                client,
                thread_id,
                checkpoint_ns,
                checkpoint_obj.get("channel_versions") or {},
            )
            pending_writes = await self._load_writes(
                client, thread_id, checkpoint_ns, checkpoint_id
            )

            resolved_config: RunnableConfig = {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": checkpoint_id,
                }
            }
            parent_config: RunnableConfig | None = (
                {
                    "configurable": {
                        "thread_id": thread_id,
                        "checkpoint_ns": checkpoint_ns,
                        "checkpoint_id": str(parent_id),
                    }
                }
                if parent_id
                else None
            )
            return CheckpointTuple(
                config=resolved_config,
                checkpoint={**checkpoint_obj, "channel_values": blobs},
                metadata=metadata_obj,
                parent_config=parent_config,
                pending_writes=pending_writes,
            )
        except Exception as exc:
            self._trip_circuit()
            logger.warning("checkpoint_get_failed", thread_id=thread_id, error=type(exc).__name__)
            return None

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        configurable = config.get("configurable") or {}
        thread_id = str(configurable.get("thread_id") or "")
        checkpoint_ns = str(configurable.get("checkpoint_ns") or "")
        checkpoint_id = str(checkpoint["id"])
        parent_id = configurable.get("checkpoint_id")

        copy = checkpoint.copy()
        values: dict[str, Any] = copy.pop("channel_values")  # type: ignore[misc]
        next_config: RunnableConfig = {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint_id,
            }
        }
        if not thread_id:
            return next_config

        try:
            client = self._connect()
            if client is None:
                return next_config
            blobs_key = self._blobs_key(thread_id, checkpoint_ns)
            blob_updates: dict[str, str] = {}
            for channel, version in new_versions.items():
                typed = (
                    self.serde.dumps_typed(values[channel])
                    if channel in values
                    else ("empty", b"")
                )
                blob_updates[f"{channel}:{version}"] = json.dumps(_encode_typed(typed))
            if blob_updates:
                await client.hset(blobs_key, mapping=blob_updates)
                await client.expire(blobs_key, self._ttl)

            cp_payload = {
                "checkpoint": _encode_typed(self.serde.dumps_typed(copy)),
                "metadata": _encode_typed(
                    self.serde.dumps_typed(get_checkpoint_metadata(config, metadata))
                ),
                "parent_checkpoint_id": parent_id,
            }
            cp_key = self._cp_key(thread_id, checkpoint_ns, checkpoint_id)
            await client.set(cp_key, json.dumps(cp_payload), ex=self._ttl)

            versions_key = self._versions_key(thread_id, checkpoint_ns)
            await client.zadd(versions_key, {checkpoint_id: time.time()})
            await client.expire(versions_key, self._ttl)

            # 超出单 thread 版本上限时按时间淘汰最旧版本
            count = await client.zcard(versions_key)
            if count > self._max_versions:
                stale = await client.zrange(versions_key, 0, count - self._max_versions - 1)
                if stale:
                    await client.zrem(versions_key, *stale)
                    stale_keys = [
                        key
                        for cid in stale
                        for key in (
                            self._cp_key(thread_id, checkpoint_ns, str(cid)),
                            self._writes_key(thread_id, checkpoint_ns, str(cid)),
                        )
                    ]
                    if stale_keys:
                        await client.delete(*stale_keys)
        except Exception as exc:
            self._trip_circuit()
            logger.warning("checkpoint_put_failed", thread_id=thread_id, error=type(exc).__name__)

        return next_config

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        configurable = config.get("configurable") or {}
        thread_id = str(configurable.get("thread_id") or "")
        checkpoint_ns = str(configurable.get("checkpoint_ns") or "")
        checkpoint_id = str(configurable.get("checkpoint_id") or "")
        if not thread_id or not checkpoint_id:
            return

        try:
            client = self._connect()
            if client is None:
                return
            key = self._writes_key(thread_id, checkpoint_ns, checkpoint_id)
            mapping: dict[str, str] = {}
            for idx, (channel, value) in enumerate(writes):
                mapped_idx = WRITES_IDX_MAP.get(channel, idx)
                field = f"{task_id}:{mapped_idx}"
                if mapped_idx >= 0 and await client.hexists(key, field):
                    continue
                mapping[field] = json.dumps(
                    {
                        "task_id": task_id,
                        "channel": channel,
                        "value": _encode_typed(self.serde.dumps_typed(value)),
                        "idx": mapped_idx,
                    }
                )
            if mapping:
                await client.hset(key, mapping=mapping)
                await client.expire(key, self._ttl)
        except Exception as exc:
            self._trip_circuit()
            logger.warning(
                "checkpoint_writes_failed", thread_id=thread_id, error=type(exc).__name__
            )

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        if config is None:
            return
        configurable = config.get("configurable") or {}
        thread_id = str(configurable.get("thread_id") or "")
        if not thread_id:
            return
        checkpoint_ns = str(configurable.get("checkpoint_ns") or "")
        try:
            client = self._connect()
            if client is None:
                return
            versions = await client.zrevrange(
                self._versions_key(thread_id, checkpoint_ns),
                0,
                (limit - 1) if limit else -1,
            )
        except Exception as exc:
            self._trip_circuit()
            logger.warning("checkpoint_list_failed", thread_id=thread_id, error=type(exc).__name__)
            return

        before_id = get_checkpoint_id(before) if before else None
        yielded = 0
        for cid in versions:
            cid_str = str(cid)
            if before_id and cid_str >= before_id:
                continue
            item = await self.aget_tuple(
                {
                    "configurable": {
                        "thread_id": thread_id,
                        "checkpoint_ns": checkpoint_ns,
                        "checkpoint_id": cid_str,
                    }
                }
            )
            if item is None:
                continue
            if filter and not all(
                item.metadata.get(k) == v for k, v in filter.items()
            ):
                continue
            yield item
            yielded += 1
            if limit and yielded >= limit:
                break

    async def _load_blobs(
        self,
        client: Redis,
        thread_id: str,
        checkpoint_ns: str,
        versions: ChannelVersions,
    ) -> dict[str, Any]:
        if not versions:
            return {}
        blobs_key = self._blobs_key(thread_id, checkpoint_ns)
        fields = [f"{channel}:{version}" for channel, version in versions.items()]
        raw_values = await client.hmget(blobs_key, fields)
        result: dict[str, Any] = {}
        for (channel, _version), raw in zip(versions.items(), raw_values, strict=False):
            if not raw:
                continue
            kind, data = _decode_typed(json.loads(raw))
            if kind != "empty":
                result[channel] = self.serde.loads_typed((kind, data))
        return result

    async def _load_writes(
        self,
        client: Redis,
        thread_id: str,
        checkpoint_ns: str,
        checkpoint_id: str,
    ) -> list[tuple[str, str, Any]]:
        raw_map = await client.hgetall(self._writes_key(thread_id, checkpoint_ns, checkpoint_id))
        if not raw_map:
            return []
        entries = [json.loads(val) for val in raw_map.values()]
        entries.sort(key=lambda item: int(item.get("idx", 0)))
        return [
            (
                str(entry["task_id"]),
                str(entry["channel"]),
                self.serde.loads_typed(_decode_typed(entry["value"])),
            )
            for entry in entries
        ]

    # 同步接口兜底：本服务全链路使用 async，保留实现满足抽象契约
    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        return None

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        return iter(())

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return config

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        return None

    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()
            self._redis = None


def create_checkpointer(settings: Settings) -> RedisCheckpointSaver | None:
    if not settings.chat_checkpoint_enabled or not settings.checkpoint_redis_url:
        return None
    return RedisCheckpointSaver(
        settings.checkpoint_redis_url,
        ttl_seconds=settings.chat_checkpoint_ttl_seconds,
        max_versions=settings.chat_checkpoint_max_versions,
    )
