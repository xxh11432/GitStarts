"""Offline v4 contract, integration, fallback and rollout tests."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.clients.vector import VectorGroup, VectorHit
from app.core.budget import TurnBudget
from app.core.config import Settings
from app.graphs.match_graph import (
    MatchRunner,
    apply_anti_domain_penalty,
    build_evidence_aligned_reasons,
)
from app.graphs.state import ChatPlan, ChatSubTask
from app.retrieval import (
    QuerySpec,
    RetrievalEngine,
    aggregate_scores,
    analyze_query,
    build_summary_evidence_doc,
    facet_weighted_rrf,
    grade_retrieval_results,
    query_spec_from_chat_plan,
)
from app.schemas.match import Condition, MatchRequest, Requirement
from app.services.llm_gateway import LlmGateway


def spec(**kwargs):
    return QuerySpec(
        core_query_en="server monitoring", keywords_en=["server", "monitoring", "SSH"], **kwargs
    )


def hit(text, kind="readme", score=0.8, name="org/agent"):
    return VectorHit(1, name, score, "Features", text, f"https://github.com/{name}", kind)


def test_chat_plan_reuses_real_fields_without_gateway(monkeypatch):
    monkeypatch.setattr(
        "app.retrieval.query_analyzer.get_llm_gateway",
        lambda: pytest.fail("Chat must not request a model"),
    )
    plan = ChatPlan(
        intent="discover",
        standalone_query_en="server monitoring dashboard",
        sub_tasks=[ChatSubTask(query_en=q) for q in ["SSH tunnel", "alerts", "logs", "restart"]],
        constraint_patch={
            "language": ["Go"],
            "poolType": "learnable",
            "track": "backend",
            "minStars": 500,
            "hasDockerCompose": False,
            "exclude": ["SaaS"],
        },
    )
    result = query_spec_from_chat_plan(plan, "服务器监控 org/agent")
    assert result.core_query_en == "server monitoring dashboard"
    assert result.facet_queries_en == ["SSH tunnel", "alerts", "logs"]
    assert result.keywords_raw == ["服务器监控", "org/agent"]
    assert result.hard_filters.language == ["Go"]
    assert result.hard_filters.pool_type == "learnable"
    assert result.hard_filters.track == "backend"
    assert result.soft_prefs.min_stars == 500
    assert result.soft_prefs.has_docker_compose is False
    assert result.exclude == ["SaaS"]
    assert 3 <= len(result.keywords_en) <= 6


@pytest.mark.parametrize("n", [2, 7])
def test_analyzer_contract_limits_keywords_and_facets(n):
    with pytest.raises(ValidationError):
        QuerySpec(core_query_en="notes", keywords_en=["x"] * n)
    with pytest.raises(ValidationError):
        spec(facet_queries_en=["a", "b", "c", "d"])


async def test_single_fast_call_through_gateway(monkeypatch):
    gateway = LlmGateway(settings=Settings(_env_file=None, environment="test"))
    invoke = AsyncMock(return_value=spec())
    roles = []

    def get_model(role, **kwargs):
        roles.append(role)
        return SimpleNamespace(
            with_structured_output=lambda schema, method: SimpleNamespace(ainvoke=invoke)
        )

    monkeypatch.setattr(gateway, "get_model", get_model)
    budget = TurnBudget(6000)
    assert await analyze_query("服务器监控", gateway=gateway, budget=budget) == spec()
    assert roles == ["fast"]
    assert budget.llm_calls == invoke.await_count == 1


def test_fusion_splits_facet_weight_and_keeps_channel_ranks():
    rows = facet_weighted_rrf(["a", "b", "a"], [["b", "a"], ["a"]], ["a"], ["a"])
    assert rows[0].full_name == "a"
    assert rows[0].rrf_score == pytest.approx((0.45 + 0.15 + 0.1 + 0.15) / 61 + 0.15 / 62)
    assert rows[0].channel_hits == {
        "core_form": 1,
        "capabilities:0": 2,
        "capabilities:1": 1,
        "chunk_evidence": 1,
        "bm25": 1,
    }
    assert facet_weighted_rrf(["a"], [], [], ["b"], k=1, weights={"bm25": 1})[0].full_name == "b"


@pytest.mark.parametrize("kind", ["manifest", "readme"])
def test_rerank_doc_quotas_best_chunk_and_total_length(kind):
    repo = {"repoSummary": "s" * 500, "description": "d" * 500, "topics": ["t" * 500]}
    hits = [
        hit("irrelevant", "repo_summary", 1),
        hit("weaker", score=0.2),
        hit("SSH tunnel " + "x" * 500, kind),
    ]
    chunk = ("SSH tunnel " + "x" * 500)[:380]
    expected = "\n".join(["s" * 380, chunk, "d" * 160, "t" * 80])
    assert build_summary_evidence_doc(repo, hits, 1200) == expected
    assert build_summary_evidence_doc(repo, hits) == expected[:1000]
    assert chunk in build_summary_evidence_doc(repo, hits)[:800]
    assert build_summary_evidence_doc(repo, hits, 700) == "s" * 350 + "\n" + chunk[:349]
    assert "SSH tunnel" in build_summary_evidence_doc(repo, hits, 200)
    assert build_summary_evidence_doc(repo, hits, 0) == ""


def test_soft_and_core_is_bound_and_missing_capability_lowers_score():
    assert aggregate_scores(0.8, []) == 0.8
    assert aggregate_scores(0.8, [1, 1]) == 0.8
    assert aggregate_scores(0.8, [0, 1]) == pytest.approx(0.8 * 0.65)
    assert aggregate_scores(0.8, [1, 0.25]) == pytest.approx(0.8 * (0.65 + 0.35 * 0.5))
    assert aggregate_scores(0.8, [1, 0.25], core_weight=0.2) == pytest.approx(0.8 * 0.6)
    assert aggregate_scores(0.1, [1]) < aggregate_scores(0.8, [0])


def test_grader_is_pure_and_four_second_gate_is_inclusive():
    budget = TurnBudget(4000, clock=lambda: 0)
    assert grade_retrieval_results([0.8]).status == "STRONG"
    assert grade_retrieval_results([], budget=budget).action == "relax_soft"
    assert grade_retrieval_results([], budget=budget).status == "EMPTY"
    assert grade_retrieval_results([0.1], budget=budget).status == "WEAK"
    assert grade_retrieval_results([0.1], budget=budget).action == "expand_and_deepen"
    assert budget.recoveries == 0
    assert budget.consume_recovery()
    assert grade_retrieval_results([0.1], budget=budget).action == "none"
    assert grade_retrieval_results([0.1], budget=TurnBudget(3999)).action == "none"
    result = grade_retrieval_results([1], degraded=True)
    assert result.status == "DEGRADED" and result.degraded and result.action == "none"


def test_alignment_cites_only_numbered_actual_evidence():
    req = Requirement(
        must=[
            Condition(key="language", value="Go"),
            Condition(key="license", value="MIT"),
            Condition(key="platform", value="linux"),
        ],
        should=[
            Condition(key="feature", value="SSH tunnel"),
            Condition(key="feature", value="backlinks"),
            Condition(key="feature", value="restart containers"),
        ],
    )
    sources = [
        {"ev_id": "E17", "snippet": "Use an SSH tunnel. No backlinks."},
        {"evId": "E25", "snippet": "language=Go\nlicense=GPL"},
        {"snippet": "restart containers"},
    ]
    checks = build_evidence_aligned_reasons(
        req, {"repo": {"language": "Go", "license": "GPL"}}, sources
    )
    assert [c["status"] for c in checks] == ["hit", "miss", "unknown", "hit", "miss", "unknown"]
    assert [c["ev_id"] for c in checks] == ["E25", "E25", None, "E17", "E17", None]
    assert checks[3]["snippet"] in sources[0]["snippet"]
    assert checks[5]["snippet"] == ""


def test_alignment_rejects_foreign_evidence_and_recognizes_explicit_negation():
    req = Requirement(sub_questions=["SSH tunnel", "backlinks"])
    hits = [
        {"ev_id": "E1", "fullName": "other/agent", "snippet": "SSH tunnel"},
        {"ev_id": "E2", "fullName": "org/agent", "snippet": "Backlinks are not supported."},
    ]
    checks = build_evidence_aligned_reasons(req, {"repo": {"fullName": "org/agent"}}, hits)
    assert checks[0]["status"] == "unknown" and checks[0]["ev_id"] is None
    assert checks[1]["status"] == "miss" and checks[1]["ev_id"] == "E2"


def test_anti_domain_is_opt_in_and_never_excludes():
    repo = {"repoSummary": "A trading dashboard"}
    assert apply_anti_domain_penalty(0.9, repo, ["trading"]) == 0.9
    assert (
        0 < apply_anti_domain_penalty(0.9, repo, ["trading"], enable_anti_domain_penalty=True) < 0.9
    )
    assert apply_anti_domain_penalty(0.9, repo, ["trade"], enable_anti_domain_penalty=True) == 0.9


class Harness:
    def __init__(self):
        self.repos = [
            {
                "fullName": "org/agent",
                "id": 1,
                "repoSummary": "server monitoring",
                "language": "Go",
                "platform": "linux",
                "stars": 30,
                "track": "backend",
                "poolType": "learnable",
                "license": "MIT",
                "hasDockerCompose": False,
            },
            {
                "fullName": "org/second",
                "id": 2,
                "repoSummary": "metrics",
                "language": "Python",
                "platform": "linux",
                "stars": 100,
                "license": "GPL",
                "hasDockerCompose": True,
            },
        ]
        self.settings = Settings(_env_file=None, environment="test", rag_pipeline_version="v4")
        self.enabled = True
        self.searches = []
        self.vectors = []
        self.embeddings = []
        self.documents = []
        self.started = set()
        self.barrier = None
        self.cache = {}
        self.score_value = 0.9
        self.fail = False
        self.engine = RetrievalEngine(**self.clients)

    @property
    def clients(self):
        return dict(
            settings=self.settings,
            backend=self,
            vector=self,
            embedding=self,
            llm=None,
            reranker=self,
            cache=self,
        )

    async def start(self, channel):
        self.started.add(channel)
        if self.barrier is not None:
            if {"summary", "chunks", "bm25", "exact", "catalog"} <= self.started:
                self.barrier.set()
            await self.barrier.wait()

    async def get_json(self, key):
        return self.cache.get(key)

    async def set_json(self, key, data, ttl):
        self.cache[key] = data

    async def embed_queries(self, queries):
        self.embeddings.append(queries)
        return [[float(i + 1)] for i in range(len(queries))]

    async def search_groups(self, vector, *, limit, group_size, query_filter):
        field = next(x for x in query_filter.must if x.key == "chunk_type")
        types = getattr(field.match, "any", None) or [field.match.value]
        self.vectors.append((types, limit, group_size))
        await self.start("summary" if types == ["repo_summary"] else "chunks")
        return [
            VectorGroup(
                i,
                r["fullName"],
                0.95,
                [
                    hit(
                        "monitoring" if types == ["repo_summary"] else "SSH tunnel and alerts",
                        types[0],
                        0.95,
                        r["fullName"],
                    )
                ],
            )
            for i, r in enumerate(self.repos, 1)
        ]

    async def search_repos(self, **params):
        self.searches.append(params)
        await self.start("bm25" if params["q"] else "catalog")
        return self.repos

    async def get_repos_batch(self, names):
        await self.start("exact")
        return [r for r in self.repos if r["fullName"] in names]

    async def score(self, query, docs):
        self.documents.append((query, docs))
        if self.fail:
            raise TimeoutError
        return [self.score_value] * len(docs)

    async def create_idea(self, **kwargs):
        return 123


async def test_four_parallel_routes_and_cached_citations(monkeypatch):
    h = Harness()
    h.barrier = asyncio.Event()
    analyze = AsyncMock(side_effect=AssertionError("no model"))
    monkeypatch.setattr("app.retrieval.engine.analyze_query", analyze)
    kwargs = dict(
        query="服务器监控 org/agent",
        structured_query_en="server monitoring",
        sub_queries=["SSH tunnel"],
        keywords=["monitoring", "server", "SSH", "服务器监控"],
        filters={"language": "Go", "poolType": "learnable", "track": "backend"},
    )
    result = await asyncio.wait_for(h.engine.retrieve(**kwargs), timeout=2)
    analyze.assert_not_awaited()
    assert h.embeddings == [["server monitoring", "SSH tunnel"]]
    assert h.vectors.count((["readme", "manifest"], 40, 2)) == 2
    assert (["repo_summary"], 60, 1) in h.vectors
    lexical = next(p for p in h.searches if p["q"])
    assert "服务器监控" in lexical["q"] and "server" in lexical["q"] and lexical["limit"] == 60
    assert all(s["track"] == "backend" and s["pool_type"] == "learnable" for s in h.searches)
    assert len(result.candidates) == 1
    item = result.candidates[0]
    assert set(item["channel_hits"]) == {
        "core_form",
        "capabilities:0",
        "chunk_evidence",
        "bm25",
        "exact",
        "catalog",
    }
    assert item["rrf_score"] == pytest.approx(1 / 61)
    assert all("SSH tunnel" in docs[0] for _, docs in h.documents)
    assert item["conditions"][-1]["ev_id"] == "E1"
    assert result.diagnostics.recall_stats["grade"] == "STRONG"
    replay = await h.engine.retrieve(**kwargs, start_ev_index=8)
    assert replay.cache_hit
    assert replay.candidates[0]["conditions"][-1]["ev_id"] == "E8"
    assert "[E8]" in replay.candidates[0]["reasons"][-1]
    assert len(h.embeddings) == 1


async def test_rerank_all_failed_keeps_rrf_order_and_scores():
    h = Harness()
    h.fail = True
    result = await h.engine.retrieve(query="monitoring", sub_queries=["SSH tunnel"])
    assert result.rerank_degraded and result.diagnostics.degraded and result.requirement.degraded
    assert result.diagnostics.recall_stats["grade"] == "DEGRADED"
    assert not h.cache
    assert len(result.candidates) == 2
    first, second = result.candidates
    assert first["rrf_score"] > second["rrf_score"] > 0
    assert first["breakdown"]["semantic"] == 1
    assert second["breakdown"]["semantic"] == round(second["rrf_score"] / first["rrf_score"], 3)
    assert first["degraded"] and second["rerank_degraded"]


async def test_empty_relaxes_only_soft_prefs_and_retains_miss_on_replay():
    h = Harness()
    kwargs = dict(
        query="monitoring",
        filters={
            "language": "Go",
            "platform": "linux",
            "hasDockerCompose": True,
            "minStars": 1234,
            "license": "GPL",
            "track": "backend",
        },
    )
    result = await h.engine.retrieve(**kwargs)
    assert result.diagnostics.recall_stats["initial_grade"] == "EMPTY"
    assert result.diagnostics.recall_stats["recovery"] == "relax_soft"
    assert all(
        s["platform"] == "linux" and s["track"] == "backend" and s["language"] == "Go"
        for s in h.searches
    )
    assert "min_stars" in h.searches[0] and "min_stars" not in h.searches[-1]
    assert len(result.candidates) == 1
    assert result.candidates[0]["repo"]["language"] == "Go"
    checks = {c["key"]: c["status"] for c in result.candidates[0]["conditions"]}
    assert checks["license"] == checks["min_stars"] == checks["has_docker_compose"] == "miss"
    replay = await h.engine.retrieve(**kwargs)
    assert replay.cache_hit and replay.candidates == result.candidates


@pytest.mark.parametrize("ms,retries", [(3999, 0), (6000, 1)])
async def test_weak_expands_and_deepens_at_most_once(ms, retries):
    h = Harness()
    h.score_value = 0.2
    h.engine.budget = TurnBudget(ms, clock=lambda: 0)
    result = await h.engine.retrieve(query="monitoring")
    assert result.diagnostics.recall_stats["grade"] == "WEAK"
    assert len(h.embeddings) == 1 + retries
    assert h.engine.budget.recoveries == retries
    if retries:
        assert "observability" in h.searches[-1]["q"]
        assert (["readme", "manifest"], 80, 2) in h.vectors


async def test_match_dispatch_one_analysis_idea_cache_and_anti_domain(monkeypatch):
    h = Harness()
    analyze = AsyncMock(
        return_value=spec(anti_domains=["monitoring"], facet_queries_en=["SSH tunnel"])
    )
    monkeypatch.setattr("app.retrieval.engine.analyze_query", analyze)
    runner = MatchRunner(**h.clients)
    req = MatchRequest(raw_text="服务器监控")
    events = [e async for e in runner.run(req, user_id=3)]
    analyze.assert_awaited_once()
    item = next(e.data for e in events if e.name == "candidate")
    expected = 0.9 * (0.65 + 0.35 * 0.9)
    assert item["channel_hits"] and item["breakdown"]["semantic"] == round(expected, 3)
    assert events[-1].data["ideaId"] == 123
    replay = [e async for e in runner.run(req, user_id=3)]
    assert replay[-1].data["cached"]
    analyze.assert_awaited_once()
    assert all(key.startswith("match:v4:") for key in h.cache)
    h.engine.enable_anti_domain_penalty = True
    result = await h.engine.retrieve(query="服务器监控", mode="match_full")
    assert result.candidates[0]["repo"]["fullName"] == "org/second"
    assert result.candidates[1]["breakdown"]["semantic"] == round(expected * 0.7, 3)


async def test_dense_failure_keeps_keyword_candidates_and_real_catalog_evidence():
    h = Harness()
    h.embed_queries = AsyncMock(side_effect=TimeoutError)
    result = await h.engine.retrieve(query="server monitoring", filters={"license": ["MIT", "GPL"]})
    assert result.diagnostics.degraded and result.diagnostics.vector_failed
    assert not result.rerank_degraded and not h.cache
    assert len(result.candidates) == 2
    for item in result.candidates:
        assert "bm25" in item["channel_hits"]
        check = item["conditions"][0]
        assert check["status"] == "hit"
        assert check["ev_id"] in {e["ev_id"] for e in item["evidence"]}
        assert any(check["snippet"] in e["snippet"] for e in item["evidence"])


async def test_structured_match_keeps_exclusions_and_zero_llm(monkeypatch):
    h = Harness()
    analyze = AsyncMock(side_effect=AssertionError("structured requests reuse the spec"))
    monkeypatch.setattr("app.retrieval.engine.analyze_query", analyze)
    result = await h.engine.retrieve(
        mode="match_full",
        structured=Requirement(
            search_query="server monitoring",
            exclude=["org/second"],
            must=[Condition(key="language", value="Go")],
        ),
    )
    analyze.assert_not_awaited()
    assert [item["repo"]["fullName"] for item in result.candidates] == ["org/agent"]
    assert result.requirement.exclude == ["org/second"]


async def test_v4_match_tool_uses_preplanned_query_and_isolates_v3_cache(monkeypatch):
    h = Harness()
    analyze = AsyncMock(side_effect=AssertionError("chat must use zero model calls"))
    monkeypatch.setattr("app.retrieval.engine.analyze_query", analyze)
    items, _ = await MatchRunner(**h.clients).retrieve_candidates(
        raw_text="monitoring", user_id=7, language="Go"
    )
    analyze.assert_not_awaited()
    assert len(items) == 1 and items[0]["channel_hits"]
    v3 = await h.engine.retrieve(
        query="monitoring", user_id=7, filters={"language": "Go"}, pipeline_version="v3"
    )
    assert not v3.cache_hit and v3.pipeline_version == "v3"
    assert "channel_hits" not in v3.candidates[0]
