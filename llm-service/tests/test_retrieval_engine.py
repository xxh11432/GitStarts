"""W2-1 单元测试：RetrievalEngine 双模式、C9 完整缓存键、MatchRunner 对齐与 v4 分派钩子。"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.clients.rerank import RerankError
from app.clients.vector import VectorGroup, VectorHit
from app.core.config import Settings
from app.graphs.match_graph import MatchRunner
from app.retrieval import (
    RetrievalDiagnostics,
    RetrievalEngine,
    RetrievalFilters,
    RetrievalRequest,
    RetrievalResult,
    build_retrieval_cache_key,
)
from app.schemas.match import LlmRequirement, Requirement, SubQuestionList


class _ScriptedLlm:
    def __init__(
        self,
        *,
        requirement: LlmRequirement,
        sub_questions: list[str],
        rewrite: str = "self-hosted server monitoring alerting",
    ) -> None:
        self._requirement = requirement
        self._sub_questions = sub_questions
        self._rewrite = rewrite
        self.structured_calls = 0
        self.rewrite_calls = 0

    def with_structured_output(self, schema: type, method: str | None = None) -> Any:
        outer = self

        class _Runner:
            async def ainvoke(self, messages: list[Any], config: Any = None) -> Any:
                outer.structured_calls += 1
                if schema is SubQuestionList:
                    return SubQuestionList(sub_questions=outer._sub_questions)
                return outer._requirement

        return _Runner()

    async def ainvoke(self, messages: list[Any], config: Any = None) -> Any:
        self.rewrite_calls += 1
        return SimpleNamespace(content=self._rewrite)


class _ForbiddenLlm:
    """断言 chat_fast 模式 0 次 LLM 调用。"""

    def with_structured_output(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("chat_fast must not call with_structured_output")

    async def ainvoke(self, *args: Any, **kwargs: Any) -> Any:
        raise AssertionError("chat_fast must not call llm.ainvoke")


class _StubBackend:
    def __init__(self, repos: list[dict[str, Any]] | None = None) -> None:
        self.repos = repos or [
            {
                "id": 101,
                "fullName": "henrygd/beszel",
                "repoSummary": "Lightweight server monitoring hub with Docker support",
                "description": "Lightweight server monitoring hub with historical data and alerts",
                "language": "Go",
                "license": "MIT",
                "category": "DevOps",
                "platform": "linux",
                "stars": 12000,
                "forks": 400,
                "pushedAt": "2026-11-01T00:00:00Z",
                "topics": ["monitoring", "docker", "self-hosted"],
                "poolType": "learnable",
                "track": "backend",
                "hasDockerCompose": True,
                "inCatalog": True,
            },
            {
                "id": 102,
                "fullName": "louislam/uptime-kuma",
                "repoSummary": "Self-hosted uptime monitoring tool",
                "description": "A fancy self-hosted monitoring tool",
                "language": "JavaScript",
                "license": "MIT",
                "category": "DevOps",
                "platform": "linux",
                "stars": 58000,
                "forks": 5200,
                "pushedAt": "2026-10-15T00:00:00Z",
                "topics": ["monitoring", "uptime"],
                "poolType": "frontier",
                "hasDockerCompose": True,
                "inCatalog": True,
            },
            {
                "id": 103,
                "fullName": "grafana/grafana",
                "repoSummary": "Observability and data visualization platform",
                "description": "The open and composable observability platform",
                "language": "Go",
                "license": "AGPL-3.0",
                "category": "DevOps",
                "platform": "linux",
                "stars": 65000,
                "forks": 12000,
                "pushedAt": "2026-12-01T00:00:00Z",
                "topics": ["monitoring", "observability"],
                "poolType": "frontier",
                "hasDockerCompose": False,
                "inCatalog": True,
            },
        ]
        self.search_calls = 0
        self.batch_calls = 0
        self.rank_calls = 0

    async def search_repos(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.search_calls += 1
        lang = kwargs.get("language")
        items = self.repos
        if lang:
            items = [r for r in items if str(r.get("language")).lower() == str(lang).lower()]
        return list(items)

    async def get_repos_batch(self, full_names: list[str]) -> list[dict[str, Any]]:
        self.batch_calls += 1
        wanted = set(full_names)
        return [repo for repo in self.repos if repo["fullName"] in wanted]

    async def get_rank(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.rank_calls += 1
        return list(self.repos)


class _StubGroupVector:
    def __init__(self, groups: list[VectorGroup] | None = None) -> None:
        self._groups = groups or [
            VectorGroup(
                repo_id=101,
                full_name="henrygd/beszel",
                best_score=0.91,
                hits=[
                    VectorHit(
                        repo_id=101,
                        full_name="henrygd/beszel",
                        score=0.91,
                        section="Features",
                        content="Docker stats, alerts, multi-user, OAuth, lightweight agent.",
                        source_url="https://github.com/henrygd/beszel#features",
                        chunk_type="readme",
                    ),
                    VectorHit(
                        repo_id=101,
                        full_name="henrygd/beszel",
                        score=0.87,
                        section="docker-compose.yml",
                        content="services: beszel: image: henrygd/beszel",
                        source_url="https://github.com/henrygd/beszel/blob/main/docker-compose.yml",
                        chunk_type="manifest",
                    ),
                ],
            ),
            VectorGroup(
                repo_id=103,
                full_name="grafana/grafana",
                best_score=0.84,
                hits=[
                    VectorHit(
                        repo_id=103,
                        full_name="grafana/grafana",
                        score=0.84,
                        section="Overview",
                        content="Dashboards, alerting and plugins.",
                        source_url="https://github.com/grafana/grafana#overview",
                        chunk_type="readme",
                    )
                ],
            ),
            VectorGroup(
                repo_id=102,
                full_name="louislam/uptime-kuma",
                best_score=0.82,
                hits=[
                    VectorHit(
                        repo_id=102,
                        full_name="louislam/uptime-kuma",
                        score=0.82,
                        section="How to Run",
                        content="docker run -d -p 3001:3001 louislam/uptime-kuma",
                        source_url="https://github.com/louislam/uptime-kuma#how-to-run",
                        chunk_type="readme",
                    )
                ],
            ),
        ]
        self.calls = 0

    async def search_groups(
        self,
        vector: list[float],
        *,
        limit: int,
        group_size: int = 2,
        query_filter: Any = None,
    ) -> list[VectorGroup]:
        self.calls += 1
        return list(self._groups)


class _StubEmbedding:
    def __init__(self) -> None:
        self.calls = 0

    async def embed_query(self, text: str) -> list[float]:
        self.calls += 1
        return [0.2, 0.4, 0.6]

    async def embed_queries(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        return [[0.2, 0.4, 0.6] for _ in texts]


class _StubReranker:
    def __init__(
        self, scores_by_name: dict[str, float] | None = None, *, fail: bool = False
    ) -> None:
        self.enabled = True
        self._scores = scores_by_name or {
            "Lightweight server monitoring hub": 0.94,
            "Observability and data visualization": 0.86,
            "Self-hosted uptime monitoring": 0.81,
        }
        self._fail = fail
        self.calls = 0

    async def score(self, query: str, documents: list[str]) -> list[float]:
        self.calls += 1
        if self._fail:
            raise RerankError("upstream reranker 503")
        output: list[float] = []
        for doc in documents:
            matched = next(
                (val for prefix, val in self._scores.items() if prefix in doc),
                0.5,
            )
            output.append(matched)
        return output


class _MemoryCache:
    def __init__(self) -> None:
        self.store: dict[str, dict[str, Any]] = {}
        self.ttls: dict[str, int] = {}

    async def get_json(self, key: str) -> dict[str, Any] | None:
        return self.store.get(key)

    async def set_json(self, key: str, value: dict[str, Any], ttl: int) -> None:
        self.store[key] = value
        self.ttls[key] = ttl


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        environment="test",
        qdrant_url="http://127.0.0.1:9",
        backend_url="http://127.0.0.1:9",
        checkpoint_redis_url="redis://127.0.0.1:9/1",
        match_cache_version="v7",
        match_cache_ttl_seconds=600,
    )


def test_build_retrieval_cache_key_encodes_all_explicit_filters_stably() -> None:
    # 同一语义的不同顺序/大小写/别名应归一到同一 cache_key
    key_a = build_retrieval_cache_key(
        query="  Self-Hosted   Server Monitoring  ",
        user_id=7,
        filters={
            "language": ["Python", "Go"],
            "platform": ["macOS", "Linux"],
            "license": ["MIT", "Apache-2.0"],
            "pool_type": "Learnable",
            "track": "Backend",
            "category": ["DevOps", "AI"],
            "min_stars": 500,
            "active_within_days": 180,
            "has_docker_compose": True,
            "exclude": ["AGPL-3.0", "SaaS"],
        },
        sub_queries=["docker monitoring", "lightweight server alert"],
        limit=6,
        mode="chat_fast",
        pipeline_version="v3",
        cache_version="v7",
    )
    key_b = build_retrieval_cache_key(
        query="self-hosted server monitoring",
        user_id=7,
        language=["golang", "py"],
        platform=["linux", "mac"],
        license=["apache-2.0", "mit"],
        pool_type="learnable",
        track="backend",
        category=["ai", "devops"],
        min_stars=500,
        active_within_days=180,
        has_docker_compose=True,
        exclude=["saas", "agpl-3.0"],
        sub_queries=["Lightweight Server Alert", "docker monitoring"],
        limit=6,
        mode="chat_fast",
        pipeline_version="V3",
        cache_version="v7",
    )
    assert key_a == key_b
    assert key_a.startswith("retrieval:v3:v7:chat_fast:7:")

    # 任意单一过滤维度或版本/模式变化，必须产出不同 cache_key（修复 C9）
    base_kwargs: dict[str, Any] = {
        "query": "self-hosted server monitoring",
        "user_id": 7,
        "language": "Go",
        "platform": "linux",
        "license": "MIT",
        "pool_type": "learnable",
        "track": "backend",
        "category": "DevOps",
        "min_stars": 100,
        "active_within_days": 90,
        "has_docker_compose": True,
        "exclude": ["AGPL-3.0"],
        "limit": 6,
        "mode": "chat_fast",
        "pipeline_version": "v3",
        "cache_version": "v7",
    }
    baseline = build_retrieval_cache_key(**base_kwargs)
    mutations: list[dict[str, Any]] = [
        {"pipeline_version": "v4"},
        {"cache_version": "v8"},
        {"user_id": 8},
        {"query": "self-hosted log management"},
        {"language": "Rust"},
        {"platform": "windows"},
        {"license": "Apache-2.0"},
        {"pool_type": "frontier"},
        {"track": "agent"},
        {"category": "AI"},
        {"min_stars": 5000},
        {"active_within_days": 365},
        {"has_docker_compose": False},
        {"exclude": ["AGPL-3.0", "GPL-3.0"]},
        {"limit": 10},
        {"mode": "match_full"},
    ]
    for diff in mutations:
        mutated_key = build_retrieval_cache_key(**{**base_kwargs, **diff})
        assert mutated_key != baseline, f"Expected cache key change for {diff}"


async def test_match_full_aligns_with_match_runner_and_assigns_ev_ids(
    test_settings: Settings,
) -> None:
    llm_req = LlmRequirement(
        search_query="self-hosted server monitoring alerting",
        keywords=["server monitoring", "alerting"],
    )
    sub_qs = ["lightweight docker server monitoring", "server resource alerting hub"]

    runner = MatchRunner(
        settings=test_settings,
        backend=_StubBackend(),  # type: ignore[arg-type]
        vector=_StubGroupVector(),  # type: ignore[arg-type]
        embedding=_StubEmbedding(),  # type: ignore[arg-type]
        llm=_ScriptedLlm(requirement=llm_req, sub_questions=sub_qs),
        cache=None,
        reranker=_StubReranker(),  # type: ignore[arg-type]
    )
    legacy_candidates, legacy_req = await runner.retrieve_candidates(
        raw_text="想找一个可自托管的轻量服务器监控告警工具",
        user_id=7,
        language="Go",
        license="MIT",
        min_stars=1000,
        platform="linux",
        limit=6,
    )

    llm = _ScriptedLlm(requirement=llm_req, sub_questions=sub_qs)
    engine = RetrievalEngine(
        settings=test_settings,
        backend=_StubBackend(),  # type: ignore[arg-type]
        vector=_StubGroupVector(),  # type: ignore[arg-type]
        embedding=_StubEmbedding(),  # type: ignore[arg-type]
        llm=llm,
        cache=None,
        reranker=_StubReranker(),  # type: ignore[arg-type]
    )
    result = await engine.retrieve(
        query="想找一个可自托管的轻量服务器监控告警工具",
        user_id=7,
        mode="match_full",
        filters={
            "language": "Go",
            "license": "MIT",
            "min_stars": 1000,
            "platform": "linux",
        },
        limit=6,
    )

    assert llm.structured_calls == 2  # parse + split
    assert result.requirement == legacy_req
    assert [c["repo"]["fullName"] for c in result.candidates] == [
        c["repo"]["fullName"] for c in legacy_candidates
    ]
    for got, expected in zip(result.candidates, legacy_candidates, strict=True):
        assert got["fit"] == expected["fit"]
        assert got["breakdown"] == expected["breakdown"]
        assert got["reasons"] == expected["reasons"]
        assert got["risks"] == expected["risks"]
        assert got["conditions"] == expected["conditions"]

    assert result.cache_hit is False
    assert result.rerank_degraded is False
    assert result.took_ms >= 0
    assert result.ev_ids == ["E1", "E2", "E3"]
    beszel_ev = result.candidates[0]["evidence"]
    assert beszel_ev[0]["ev_id"] == "E1"
    assert beszel_ev[0]["chunk_type"] == "readme"
    assert beszel_ev[1]["ev_id"] == "E2"
    assert beszel_ev[1]["chunk_type"] == "manifest"


async def test_chat_fast_skips_llm_and_caches_with_explicit_filters(
    test_settings: Settings,
) -> None:
    backend = _StubBackend()
    vector = _StubGroupVector()
    embedding = _StubEmbedding()
    reranker = _StubReranker()
    cache = _MemoryCache()

    engine = RetrievalEngine(
        settings=test_settings,
        backend=backend,  # type: ignore[arg-type]
        vector=vector,  # type: ignore[arg-type]
        embedding=embedding,  # type: ignore[arg-type]
        llm=_ForbiddenLlm(),
        cache=cache,  # type: ignore[arg-type]
        reranker=reranker,  # type: ignore[arg-type]
    )

    # 即使原问题包含“热门/学习”触发词，chat_fast 也不得被 detect_intent 硬劫持成 get_rank
    first = await engine.retrieve(
        query="推荐几个最近热门适合学习的监控项目，不要 AGPL-3.0",
        user_id=11,
        mode="chat_fast",
        structured_query_en="self-hosted lightweight server monitoring",
        sub_queries=["docker server resource monitoring"],
        keywords=["monitoring", "self-hosted"],
        filters=RetrievalFilters.coerce(
            language=["Go"],
            license=["MIT"],
            exclude=["AGPL-3.0"],
            has_docker_compose=True,
        ),
        limit=6,
        start_ev_index=3,
    )

    assert backend.rank_calls == 0
    assert first.cache_hit is False
    # grafana/grafana 因 license=AGPL-3.0 与 hasDockerCompose=False 被过滤
    names = [c["repo"]["fullName"] for c in first.candidates]
    assert names == ["henrygd/beszel"]
    assert first.ev_ids == ["E3", "E4"]
    assert len(cache.store) == 1

    prev_vector_calls = vector.calls
    prev_rerank_calls = reranker.calls

    # 第二次携带等价显式过滤条件访问：必须安全命中缓存（0 I/O），并按新的 start_ev_index 顺延编号
    second = await engine.retrieve(
        query="ignored because structured_query_en is canonical in chat_fast",
        user_id=11,
        mode="chat_fast",
        structured_query_en="  Self-Hosted Lightweight Server Monitoring ",
        sub_queries=["docker server resource monitoring"],
        filters={
            "language": "golang",
            "license": "mit",
            "exclude": ["agpl-3.0"],
            "hasDockerCompose": True,
        },
        limit=6,
        start_ev_index=10,
    )

    assert second.cache_hit is True
    assert second.cache_key == first.cache_key
    assert vector.calls == prev_vector_calls
    assert reranker.calls == prev_rerank_calls
    assert [c["repo"]["fullName"] for c in second.candidates] == ["henrygd/beszel"]
    assert second.ev_ids == ["E10", "E11"]
    assert second.candidates[0]["evidence"][0]["ev_id"] == "E10"


async def test_rerank_degraded_propagates_through_live_and_cached_results(
    test_settings: Settings,
) -> None:
    cache = _MemoryCache()
    engine = RetrievalEngine(
        settings=test_settings,
        backend=_StubBackend(),  # type: ignore[arg-type]
        vector=_StubGroupVector(),  # type: ignore[arg-type]
        embedding=_StubEmbedding(),  # type: ignore[arg-type]
        llm=_ForbiddenLlm(),
        cache=cache,  # type: ignore[arg-type]
        reranker=_StubReranker(fail=True),  # type: ignore[arg-type]
    )

    live = await engine.retrieve(
        query="server monitoring",
        user_id=5,
        mode="chat_fast",
        structured_query_en="server monitoring",
    )
    assert live.rerank_degraded is True
    assert live.diagnostics.rerank_degraded is True
    assert live.diagnostics.degraded is True
    # RRF 归一化降级分不得退化为 0.0
    assert live.candidates[0]["breakdown"]["semantic"] > 0.0

    cached = await engine.retrieve(
        query="server monitoring",
        user_id=5,
        mode="chat_fast",
        structured_query_en="server monitoring",
    )
    assert cached.cache_hit is True
    assert cached.rerank_degraded is True
    assert cached.diagnostics.rerank_degraded is True


async def test_pipeline_version_v4_hook_and_custom_registration(
    test_settings: Settings,
) -> None:
    cache = _MemoryCache()
    engine = RetrievalEngine(
        settings=test_settings,
        backend=_StubBackend(),  # type: ignore[arg-type]
        vector=_StubGroupVector(),  # type: ignore[arg-type]
        embedding=_StubEmbedding(),  # type: ignore[arg-type]
        cache=cache,  # type: ignore[arg-type]
    )

    builtin = await engine.retrieve(
        query="monitoring",
        structured_query_en="monitoring",
        pipeline_version="v4",
    )
    assert builtin.pipeline_version == "v4"
    assert builtin.candidates[0]["rrf_score"] > 0
    assert builtin.candidates[0]["channel_hits"]

    seen_requests: list[RetrievalRequest] = []

    async def _fake_v4_handler(req: RetrievalRequest) -> RetrievalResult:
        seen_requests.append(req)
        return RetrievalResult(
            candidates=[
                {
                    "repo": {"id": 101, "fullName": "henrygd/beszel"},
                    "fit": 0.95,
                    "breakdown": {
                        "semantic": 0.95,
                        "coverage": 1.0,
                        "maintenance": 0.9,
                        "volume": 0.8,
                    },
                    "reasons": ["v4 aligned"],
                    "risks": [],
                    "conditions": [],
                    "evidence": [
                        {
                            "section": "Architecture",
                            "snippet": "Hub and agent over SSH",
                            "sourceUrl": "https://github.com/henrygd/beszel",
                            "chunk_type": "readme",
                        }
                    ],
                }
            ],
            requirement=Requirement(search_query="monitoring"),
            pipeline_version="v4",
            mode=req.mode,
            diagnostics=RetrievalDiagnostics(pipeline_version="v4", mode=req.mode),
        )

    engine.register_pipeline("v4", _fake_v4_handler)
    v4_res = await engine.retrieve(
        query="monitoring",
        user_id=3,
        structured_query_en="monitoring",
        pipeline_version="v4",
    )
    assert len(seen_requests) == 1
    assert v4_res.pipeline_version == "v4"
    assert v4_res.cache_key.startswith("retrieval:v4:")
    assert v4_res.ev_ids == ["E1"]
