"""W2-2 tests for WorkingMemory schema and persistence behavior."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
import structlog
from redis.exceptions import WatchError

from app.graphs.working_memory import (
    DEFAULT_MEMORY_TTL_SECONDS,
    ActiveCandidate,
    ActiveConstraints,
    WorkingMemory,
    WorkingMemoryStore,
    apply_constraint_patch,
    load,
    memory_key,
    register_evidence,
    resolve_candidate_reference,
    resolve_candidate_references,
    save,
)


class _LuaFakeRedis:
    """模拟 Redis 7 EVAL 原子乐观锁行为的内存替身。"""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.ttls: dict[str, int] = {}
        self.eval_calls = 0

    async def get(self, key: str) -> str | None:
        await asyncio.sleep(0)
        return self.data.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        await asyncio.sleep(0)
        self.data[key] = value
        if ex is not None:
            self.ttls[key] = int(ex)
        return True

    async def delete(self, key: str) -> int:
        return 1 if self.data.pop(key, None) is not None else 0

    async def eval(
        self,
        script: str,
        numkeys: int,
        key: str,
        mode: str,
        bound_str: str,
        payload_json: str,
        ttl_str: str,
    ) -> int:
        self.eval_calls += 1
        raw = self.data.get(key)
        current_seq = 0
        if raw:
            decoded = json.loads(raw)
            if isinstance(decoded, dict) and isinstance(decoded.get("turn_seq"), int):
                current_seq = decoded["turn_seq"]
        bound = int(bound_str)
        if mode == "eq":
            if current_seq != bound:
                return 0
        elif current_seq >= bound:
            return 0
        self.data[key] = payload_json
        self.ttls[key] = int(ttl_str)
        return 1


class _WatchPipelineFakeRedis:
    """不支持 EVAL、仅支持 WATCH/MULTI/EXEC 事务管道的 mock Redis。"""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.ttls: dict[str, int] = {}
        self.versions: dict[str, int] = {}
        self.pipeline_calls = 0
        self.inject_concurrent_bump_once = False

    async def get(self, key: str) -> str | None:
        return self.data.get(key)

    async def eval(self, *args: Any, **kwargs: Any) -> Any:
        raise NotImplementedError("EVAL disabled in mock")

    def pipeline(self, transaction: bool = True) -> Any:
        outer = self
        outer.pipeline_calls += 1

        class _Pipe:
            def __init__(self) -> None:
                self._watched: dict[str, int] = {}
                self._commands: list[tuple[str, str, int | None]] = []

            async def __aenter__(self) -> _Pipe:
                return self

            async def __aexit__(self, *exc: Any) -> None:
                return None

            async def watch(self, key: str) -> None:
                self._watched[key] = outer.versions.get(key, 0)

            async def get(self, key: str) -> str | None:
                return outer.data.get(key)

            async def unwatch(self) -> None:
                self._watched.clear()

            def multi(self) -> None:
                if outer.inject_concurrent_bump_once:
                    outer.inject_concurrent_bump_once = False
                    for k in self._watched:
                        outer.versions[k] = outer.versions.get(k, 0) + 1

            def set(self, key: str, value: str, ex: int | None = None) -> _Pipe:
                self._commands.append((key, value, ex))
                return self

            async def execute(self) -> list[bool]:
                for k, ver in self._watched.items():
                    if outer.versions.get(k, 0) != ver:
                        raise WatchError("watched key modified concurrently")
                for key, value, ex in self._commands:
                    outer.data[key] = value
                    outer.versions[key] = outer.versions.get(key, 0) + 1
                    if ex is not None:
                        outer.ttls[key] = int(ex)
                return [True for _ in self._commands]

        return _Pipe()


class _MinimalDictRedis:
    """最简 get/set mock Redis（无 eval、无 pipeline，中间带让出调度模拟并发窗口）。"""

    def __init__(self) -> None:
        self.data: dict[str, str] = {}
        self.ttls: dict[str, int] = {}

    async def get(self, key: str) -> str | None:
        await asyncio.sleep(0)
        return self.data.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        await asyncio.sleep(0)
        self.data[key] = value
        if ex is not None:
            self.ttls[key] = int(ex)


class _BrokenRedis:
    async def get(self, key: str) -> str | None:
        raise ConnectionError("redis://:super_secret_redis_pass@10.0.0.8:6379 refused")

    async def eval(self, *args: Any, **kwargs: Any) -> int:
        raise ConnectionError("redis://:super_secret_redis_pass@10.0.0.8:6379 refused")


def test_working_memory_schema_matches_section_4_2() -> None:
    assert memory_key(42) == "chat:mem:42"

    mem = WorkingMemory(
        turn_seq=4,
        active_intent="discover",
        active_constraints=ActiveConstraints(
            language=["Go"],
            platform=[],
            license=["MIT"],
            pool_type=None,
            track=None,
            exclude=["AGPL-3.0"],
        ),
        active_query_en="self-hosted lightweight server monitoring alerting",
        active_candidates=[
            ActiveCandidate(
                idx=1,
                repo_id=101,
                full_name="henrygd/beszel",
                license="MIT",
                source="index",
                indexed=True,
            )
        ],
    )
    register_evidence(
        mem,
        "henrygd/beszel",
        [
            {
                "section": "Features",
                "snippet": "Docker stats and alerts",
                "source_url": "https://github.com/henrygd/beszel",
                "chunk_type": "readme",
            }
        ],
    )

    dumped = mem.model_dump()
    assert set(dumped.keys()) == {
        "turn_seq",
        "active_intent",
        "active_constraints",
        "active_query_en",
        "active_candidates",
        "evidence_bank",
        "rolling_summary",
    }
    assert dumped["evidence_bank"]["henrygd/beszel"][0]["ev_id"] == "E1"


def test_apply_constraint_patch_is_pure_and_supports_overwrite_delete_and_append() -> None:
    original = ActiveConstraints(
        language=["Go"],
        platform=["linux"],
        license=["MIT"],
        pool_type="learnable",
        track="backend",
        exclude=["AGPL-3.0"],
    )
    patch = {
        "language": ["Python", "Rust"],
        "license": None,
        "track": "",
        "exclude": ["GPL-3.0", "agpl-3.0"],
    }

    updated = apply_constraint_patch(original, patch)

    # 纯函数：原对象与入参不可被原地改动
    assert original.language == ["Go"]
    assert original.license == ["MIT"]
    assert original.track == "backend"
    assert original.exclude == ["AGPL-3.0"]

    # 增量覆盖 + 置空删除 + 排除项追加去重
    assert updated.language == ["Python", "Rust"]
    assert updated.platform == ["linux"]
    assert updated.license == []
    assert updated.pool_type == "learnable"
    assert updated.track is None
    assert updated.exclude == ["AGPL-3.0", "GPL-3.0"]

    # 按项删除与显式清空 exclude
    step2 = apply_constraint_patch(
        updated,
        {
            "remove_language": ["python"],
            "remove_exclude": ["agpl-3.0"],
            "clear": ["pool_type"],
        },
    )
    assert step2.language == ["Rust"]
    assert step2.pool_type is None
    assert step2.exclude == ["GPL-3.0"]

    step3 = apply_constraint_patch(step2, {"exclude": []})
    assert step3.exclude == []


def test_resolve_candidate_reference_zero_llm_cases() -> None:
    mem = WorkingMemory(
        active_candidates=[
            ActiveCandidate(idx=1, repo_id=101, full_name="henrygd/beszel", license="MIT"),
            ActiveCandidate(idx=2, repo_id=102, full_name="louislam/uptime-kuma", license="MIT"),
            ActiveCandidate(
                idx=3,
                repo_id=103,
                full_name="infiniflow/ragflow",
                license="Apache-2.0",
                source="web",
                indexed=False,
            ),
        ]
    )

    assert (
        resolve_candidate_reference(mem, "第 2 个怎么用 Docker 部署？") == mem.active_candidates[1]
    )
    assert resolve_candidate_reference(mem, "第二个支持邮件告警吗") == mem.active_candidates[1]
    assert resolve_candidate_reference(mem, "帮我看看倒数第二个的文档") == mem.active_candidates[1]
    assert resolve_candidate_reference(mem, "最后一个为什么未入库") == mem.active_candidates[2]
    assert resolve_candidate_reference(mem, "上一个项目的许可证是什么") == mem.active_candidates[0]
    assert (
        resolve_candidate_reference(mem, "How do I deploy the third one?")
        == mem.active_candidates[2]
    )
    assert resolve_candidate_reference(mem, "ragflow 需要多少内存") == mem.active_candidates[2]
    assert (
        resolve_candidate_reference(mem, "展开讲讲 louislam/uptime-kuma")
        == mem.active_candidates[1]
    )

    # 越界与含“那/这”的非指代新问句不得误匹配（规避 C5）
    assert resolve_candidate_reference(mem, "第 9 个怎么样") is None
    assert resolve_candidate_reference(mem, "那有没有 Rust 写的同类方案？") is None

    # 多指代批量提取（供对比路由使用）
    pair = resolve_candidate_references(mem, "把第一个和第 3 个做个对比")
    assert [c.full_name for c in pair] == ["henrygd/beszel", "infiniflow/ragflow"]

    # 单候选时“这个项目/它”可安全解引用
    single = WorkingMemory(
        active_candidates=[
            ActiveCandidate(idx=1, repo_id=101, full_name="henrygd/beszel", license="MIT")
        ]
    )
    assert (
        resolve_candidate_reference(single, "它支持多节点监控吗？") == single.active_candidates[0]
    )


def test_register_evidence_monotonic_ev_id_and_capacity_trimming() -> None:
    mem = WorkingMemory()

    batch1 = register_evidence(
        mem,
        "henrygd/beszel",
        [
            {"ev_id": "E1", "section": "Intro", "snippet": "A" * 500, "chunk_type": "readme"},
            {"ev_id": "E2", "section": "Deploy", "snippet": "docker compose up"},
        ],
        max_snippet_chars=80,
    )
    assert [item.ev_id for item in batch1] == ["E1", "E2"]
    assert len(batch1[0].snippet) == 80

    # 重复证据复用既有 ev_id，不膨胀
    dup = register_evidence(
        mem,
        "henrygd/beszel",
        [{"section": "Deploy", "snippet": "docker compose up"}],
    )
    assert [item.ev_id for item in dup] == ["E2"]
    assert len(mem.evidence_bank["henrygd/beszel"]) == 2

    # 新一轮检索若自带冲突的 E1，必须顺延分配 E3 而非覆盖/冲突
    batch2 = register_evidence(
        mem,
        "louislam/uptime-kuma",
        [{"ev_id": "E1", "section": "Install", "snippet": "npm run setup"}],
    )
    assert [item.ev_id for item in batch2] == ["E3"]

    # JSON 序列化往返后仍保持最大序号水位线
    reloaded = WorkingMemory.model_validate(json.loads(mem.model_dump_json()))
    batch3 = register_evidence(
        reloaded,
        "netdata/netdata",
        [
            {"section": "S1", "snippet": "s1"},
            {"section": "S2", "snippet": "s2"},
            {"section": "S3", "snippet": "s3"},
        ],
        max_per_repo=2,
        max_repos=2,
        max_total_items=3,
    )
    assert [item.ev_id for item in batch3] == ["E4", "E5", "E6"]
    assert len(reloaded.evidence_bank) <= 2
    assert sum(len(v) for v in reloaded.evidence_bank.values()) <= 3
    assert [ev.ev_id for ev in reloaded.evidence_bank["netdata/netdata"]] == ["E5", "E6"]


async def test_load_and_save_optimistic_lock_with_lua_redis() -> None:
    fake_redis = _LuaFakeRedis()
    store = WorkingMemoryStore(fake_redis)
    assert store.ttl_seconds == DEFAULT_MEMORY_TTL_SECONDS

    assert await store.load(77) is None

    # 并发首次写入：仅一个成功，另一个因 turn_seq 乐观锁冲突返回 False
    m_a = WorkingMemory(active_intent="discover", active_query_en="query A")
    m_b = WorkingMemory(active_intent="rank", active_query_en="query B")
    ok_a, ok_b = await asyncio.gather(
        store.save(77, m_a, expected_turn_seq=0),
        store.save(77, m_b, expected_turn_seq=0),
    )
    assert sorted([ok_a, ok_b]) == [False, True]
    assert fake_redis.ttls["chat:mem:77"] == 86400
    assert fake_redis.eval_calls == 2

    current = await store.load(77)
    assert current is not None
    assert current.turn_seq == 1

    # 两个并发请求同时读到 turn_seq=1，先后写回：第二个必须被乐观锁拦截
    reader_1 = await store.load(77)
    reader_2 = await store.load(77)
    assert reader_1 is not None and reader_2 is not None

    reader_1.active_query_en = "refined by reader 1"
    reader_2.active_query_en = "stale overwrite by reader 2"

    assert await store.save(77, reader_1) is True
    assert reader_1.turn_seq == 2
    assert await store.save(77, reader_2) is False

    final = await store.load(77)
    assert final is not None
    assert final.turn_seq == 2
    assert final.active_query_en == "refined by reader 1"


async def test_optimistic_lock_via_watch_pipeline_and_minimal_mock_redis() -> None:
    # 1. WATCH / MULTI / EXEC 回退路径
    watch_redis = _WatchPipelineFakeRedis()
    watch_store = WorkingMemoryStore(watch_redis, ttl_seconds=3600)

    assert await watch_store.save(88, WorkingMemory(active_intent="discover"), expected_turn_seq=0)
    assert watch_redis.pipeline_calls >= 1
    assert watch_redis.ttls["chat:mem:88"] == 3600

    # 模拟 WATCH 与 EXEC 之间被其它连接并发篡改 -> WatchError -> 返回 False
    watch_redis.inject_concurrent_bump_once = True
    assert (
        await watch_store.save(88, WorkingMemory(active_intent="inspect_repo"), expected_turn_seq=1)
        is False
    )
    # 过期 expected_turn_seq=0 也必须被拒绝
    assert (
        await watch_store.save(88, WorkingMemory(active_intent="rank"), expected_turn_seq=0)
        is False
    )

    # 2. 最简 dict mock Redis + 模块级便捷函数并发 CAS
    dict_redis = _MinimalDictRedis()
    results = await asyncio.gather(
        save(99, WorkingMemory(active_query_en="w1"), expected_turn_seq=0, redis=dict_redis),
        save(99, WorkingMemory(active_query_en="w2"), expected_turn_seq=0, redis=dict_redis),
    )
    assert sorted(results) == [False, True]
    loaded = await load(99, redis=dict_redis)
    assert loaded is not None
    assert loaded.turn_seq == 1


async def test_redis_unavailable_degrades_gracefully_with_redacted_logs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # TestClient 重建 app 时会替换 processors，旧的缓存 logger 不再受 capture_logs 控制。
    monkeypatch.setattr("app.graphs.working_memory.logger", structlog.get_logger("working_memory"))
    store = WorkingMemoryStore(_BrokenRedis())
    secret_memory = WorkingMemory(
        active_query_en="my ultra confidential user requirement text",
    )

    with structlog.testing.capture_logs() as captured:
        loaded = await store.load(501)
        fallback_mem = await store.load_or_empty(501)
        saved = await store.save(501, secret_memory, expected_turn_seq=0)

    assert loaded is None
    assert fallback_mem.turn_seq == 0
    assert saved is False

    events = [entry.get("event") for entry in captured]
    assert "working_memory_load_failed" in events
    assert "working_memory_save_failed" in events

    serialized_logs = json.dumps(captured, ensure_ascii=False)
    assert "super_secret_redis_pass" not in serialized_logs
    assert "ultra confidential user requirement" not in serialized_logs
