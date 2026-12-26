from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
from qdrant_client import models

from app.clients.backend import BackendClient
from app.clients.vector import PAYLOAD_INDEXES, build_filter
from app.core.config import Settings
from app.graphs.match_graph import MatchRunner, collect_hard_filters
from app.schemas.match import Requirement
from app.services.intent_routing import detect_intent
from app.tools.doc_tools import DocToolExecutor
from app.tools.repo_tools import TOOL_SCHEMAS, RepoToolExecutor, build_langchain_tools, repo_ref

DATASET = Path(__file__).parent / "eval" / "student_catalog_v2_dataset.jsonl"
CASES = [json.loads(line) for line in DATASET.read_text(encoding="utf-8").splitlines()]
RANKS = [
    "total",
    "weekly",
    "monthly",
    "active",
    "new",
    "learn_agent",
    "learn_backend",
    "learn_fullstack",
    "skill_hot",
    "trending_weekly",
    "trending_monthly",
    "frontier",
    "frontier_growth",
]


def test_learning_stays_in_learnable() -> None:
    intent = detect_intent("高星后端项目学习源码")
    assert (intent.pool_type, intent.track, intent.rank_type) == ("learnable", "backend", None)
    assert not intent.accepts({"poolType": "frontier"})


def test_catalog_filter() -> None:
    assert build_filter(in_catalog_only=False) is None
    query = build_filter(
        pool_types=["learnable", "skill"],
        tracks=["agent"],
        difficulties=["beginner"],
        skill_kinds=["single_skill", "skill_pack"],
        has_docker_compose=False,
        min_learn_score=0,
        in_catalog_only=True,
    )
    assert query is not None
    fields = {condition.key: condition for condition in query.must}
    assert fields["pool_type"].match.any == ["learnable", "skill"]
    assert fields["track"].match.value == "agent"
    assert fields["difficulty"].match.value == "beginner"
    assert fields["skill_kind"].match.any == ["single_skill", "skill_pack"]
    assert fields["has_docker_compose"].match.value is False
    assert fields["learn_score"].range.gte == 0
    assert fields["in_catalog"].match.value is True
    for key in ("pool_type", "track", "difficulty", "skill_kind"):
        assert PAYLOAD_INDEXES[key] == models.PayloadSchemaType.KEYWORD
    for key in ("has_docker_compose", "in_catalog"):
        assert PAYLOAD_INDEXES[key] == models.PayloadSchemaType.BOOL
    assert PAYLOAD_INDEXES["learn_score"] == models.PayloadSchemaType.INTEGER


def test_rollout_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CATALOG_FILTER_IN_CATALOG", "true")
    monkeypatch.setenv("CATALOG_SUMMARY_ONLY_POOLS", "trending,skill")
    monkeypatch.setenv("QDRANT_COLLECTION", "repo_chunks_v2")
    monkeypatch.setenv("MATCH_CACHE_VERSION", "v8")
    settings = Settings()
    assert settings.catalog_filter_in_catalog
    assert settings.catalog_summary_only_pools == "trending,skill"
    assert settings.qdrant_collection == "repo_chunks_v2"
    assert settings.match_cache_version == "v8"


def test_dataset_distribution_and_schema() -> None:
    assert len(CASES) == len({case["query"] for case in CASES}) == 20
    assert Counter(case["track"] for case in CASES) == {
        "agent": 8,
        "backend": 3,
        "fullstack": 3,
        None: 6,
    }
    tools = build_langchain_tools(RepoToolExecutor(AsyncMock()), Settings())
    for schemas in (
        {t["function"]["name"]: t["function"]["parameters"] for t in TOOL_SCHEMAS},
        {t.name: t.args_schema.model_json_schema() for t in tools},
    ):
        for tool in ("search_repos", "retrieve_repos"):
            assert {"poolType", "track", "difficulty", "hasDockerCompose", "inCatalog"} <= set(
                schemas[tool]["properties"]
            )
        assert schemas["get_rank"]["properties"]["type"]["enum"] == RANKS


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
async def test_student_catalog_routes(
    case: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    query, pool, track = case["query"], case["pool_type"], case["track"]
    intent = detect_intent(query)
    assert (intent.pool_type, intent.track) == (pool, track)
    good = {"fullName": "student/demo", "poolType": pool, "track": track}
    rows = [
        good,
        {**good, "fullName": "old/removed", "inCatalog": False},
        {**good, "fullName": "wrong/pool", "poolType": "trending"},
        *[{**good, "fullName": f"test/{p}repo"} for p in case["forbidden_repo_patterns"]],
    ]
    backend, vector, embedding = AsyncMock(), AsyncMock(), AsyncMock()
    backend.search_repos.return_value = rows
    backend.get_repos_batch.return_value = rows
    vector.search_groups.return_value = []
    embedding.embed_query.return_value = [0.1]
    # Simulate an English rewrite that lost all routing hints.
    monkeypatch.setattr(
        "app.graphs.match_graph.parse_requirement",
        AsyncMock(
            return_value=Requirement(
                goal=query, search_query="example", keywords=["example"], sub_questions=["example"]
            )
        ),
    )
    executor = RepoToolExecutor(
        backend,
        vector=vector,
        embedding=embedding,
        llm=object(),
        settings=Settings(catalog_filter_in_catalog=True, qdrant_collection="repo_chunks_v2"),
    )
    for tool in ("search_repos", "retrieve_repos"):
        outcome = await executor.execute(tool, {"q": query})
        assert outcome.ok
        assert [ref["fullName"] for ref in outcome.refs] == ["student/demo"]
        params = backend.search_repos.await_args.kwargs
        assert params["pool_type"] == pool and params.get("track") == track
        assert params["in_catalog"] is True
    vector_filter = vector.search_groups.await_args.kwargs["query_filter"]
    fields = {cond.key: cond.match.value for cond in vector_filter.must}
    assert fields == {"in_catalog": True, "pool_type": pool, **({"track": track} if track else {})}
    backend.search_github.assert_not_awaited()


@pytest.mark.parametrize("rank", RANKS)
async def test_rank_passthrough(rank: str) -> None:
    backend = AsyncMock()
    backend.get_rank.return_value = [
        {"fullName": "a/good"},
        {"fullName": "b/old", "inCatalog": False},
    ]
    result = await RepoToolExecutor(backend).execute("get_rank", {"type": rank})
    backend.get_rank.assert_awaited_once_with(rank_type=rank, language=None, limit=6)
    assert [ref["fullName"] for ref in result.refs] == ["a/good"]


@pytest.mark.parametrize(
    ("query", "rank"),
    [
        ("高星项目", "frontier"),
        ("最新前沿项目", "frontier"),
        ("行业标杆", "frontier"),
        ("前沿项目本周增速", "frontier_growth"),
        ("最近热门高星仓库的 Star 增量", "frontier_growth"),
        ("本周热门", "trending_weekly"),
        ("最近火的仓库", "trending_weekly"),
        ("本月热榜", "trending_monthly"),
        ("Trending this month", "trending_monthly"),
        ("热门 MCP", "skill_hot"),
        ("Hot Claude Code skills", "skill_hot"),
    ],
)
async def test_trending_uses_boards(query: str, rank: str) -> None:
    backend = AsyncMock()
    backend.get_rank.return_value = [{"fullName": "a/tool"}]
    result = await RepoToolExecutor(backend).execute("retrieve_repos", {"q": query})
    assert result.ok and result.name == "get_rank"
    assert backend.get_rank.await_args.kwargs["rank_type"] == rank
    backend.search_repos.assert_not_awaited()


async def test_backend_params_and_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    requests: list[httpx.Request] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, json=[])

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        monkeypatch.setattr("app.clients.backend._shared_client", client)
        executor = RepoToolExecutor(BackendClient(Settings()))
        await executor.execute("search_repos", {"q": "notes"})
        assert dict(requests[-1].url.params) == {"q": "notes", "sort": "stars", "limit": "6"}
        await executor.execute(
            "retrieve_repos",
            {
                "q": "notes",
                "poolType": "learnable",
                "track": "backend",
                "difficulty": "beginner",
                "hasDockerCompose": False,
                "inCatalog": True,
            },
        )
        assert dict(requests[-1].url.params) == {
            "q": "notes",
            "sort": "stars",
            "limit": "6",
            "poolType": "learnable",
            "track": "backend",
            "difficulty": "beginner",
            "hasDockerCompose": "false",
            "inCatalog": "true",
        }


@pytest.mark.parametrize("enabled", [False, True])
async def test_rollout_guards_docs_and_match(enabled: bool) -> None:
    settings = Settings(catalog_filter_in_catalog=enabled, match_group_recall_enabled=False)
    vector, backend, embedding = AsyncMock(), AsyncMock(), AsyncMock()
    vector.search.return_value = []
    embedding.embed_query.return_value = [0.1]
    backend.search_repos.return_value = []
    docs = DocToolExecutor(settings=settings, vector=vector, embedding=embedding)
    await docs.search_repo_docs(repo_id=10, query="run")
    runner = MatchRunner(
        settings=settings, vector=vector, backend=backend, embedding=embedding, llm=None
    )
    req = Requirement(goal="学习 RAG", search_query="rag", sub_questions=["rag"])
    await runner._recall(req, req.goal, collect_hard_filters(req))
    assert vector.search.await_count == 2
    for call in vector.search.await_args_list:
        query = call.kwargs["query_filter"]
        keys = {condition.key for condition in query.must} if query else set()
        assert ("in_catalog" in keys) is enabled
    if not enabled:
        assert vector.search.await_args.kwargs["query_filter"] is None


def test_repo_ref_retains_zero_and_nested_signals() -> None:
    fields = {
        "poolType": "skill",
        "track": "agent",
        "difficulty": "advanced",
        "deployMode": "local-cli",
        "learnScore": 0,
        "skillKind": "mcp_server",
        "starDelta7d": 0,
        "deltaSource": "pending",
    }
    assert repo_ref({**fields, "localSignals": {"hasDockerCompose": False}}) == {
        **fields,
        "hasDockerCompose": False,
    }
    intent = detect_intent("MCP")
    for repo in [
        {"topics": ["cursor-rules"]},
        {"description": "Dify Workflow assets"},
        {"fullName": "o/.cursorrules"},
        {"fullName": "o/dify_workflows"},
    ]:
        assert not intent.accepts(repo)
    assert detect_intent("storage image skillsheet").pool_type is None


async def test_original_query_survives_tool_rewrite() -> None:
    backend = AsyncMock()
    backend.get_rank.return_value = [{"fullName": "lab/skill"}, {"fullName": "lab/cursor-rules"}]
    executor = RepoToolExecutor(backend, user_query="本月热门 Claude Code skills")
    result = await executor.execute("get_rank", {"type": "monthly"})
    assert backend.get_rank.await_args.kwargs["rank_type"] == "skill_hot"
    assert [ref["fullName"] for ref in result.refs] == ["lab/skill"]
    executor = RepoToolExecutor(backend, user_query="Spring Boot 练手项目")
    backend.search_repos.return_value = []
    await executor.execute("search_repos", {"q": "auth"})
    assert backend.search_repos.await_args.kwargs["pool_type"] == "learnable"
    assert backend.search_repos.await_args.kwargs["track"] == "backend"
