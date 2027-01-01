import asyncio
import json
from types import SimpleNamespace
from typing import Any

import pytest

from app.clients.backend import BackendError
from app.clients.rerank import RerankError
from app.clients.vector import VectorGroup, VectorHit, build_filter
from app.core.config import Settings
from app.graphs import match_graph
from app.graphs.match_graph import (
    MatchError,
    MatchRunner,
    build_rerank_document,
    build_rerank_query,
    build_rerank_query_weights,
    build_semantic_queries,
    collect_hard_filters,
    evaluate_condition,
    fit_candidate,
    fuse_recall_rankings,
    normalize_requirement,
    normalize_sub_questions,
    parse_requirement,
    split_sub_questions,
    subquestion_limit,
)
from app.schemas.match import (
    Condition,
    LlmRequirement,
    MatchRequest,
    Requirement,
    SubQuestionList,
)
from app.services.embedding import EmbeddingInputError

USER_ID = 7


class FakeLlm:
    def __init__(
        self,
        *,
        requirement: LlmRequirement | None = None,
        rewrite: str = "data analytics dashboard",
        sub_questions: list[str] | None = None,
    ) -> None:
        self._requirement = requirement
        self._rewrite = rewrite
        self._sub_questions = sub_questions or []
        self.calls = 0
        self.rewrites = 0

    def with_structured_output(self, schema: type, method: str | None = None) -> Any:
        outer = self

        class Runnable:
            async def ainvoke(self, messages: list[Any], config: Any = None) -> Any:
                outer.calls += 1
                if schema is SubQuestionList:
                    return SubQuestionList(sub_questions=outer._sub_questions)
                return outer._requirement or LlmRequirement(goal="兜底目标")

        return Runnable()

    async def ainvoke(self, messages: list[Any], config: Any = None) -> Any:
        self.rewrites += 1
        return SimpleNamespace(content=self._rewrite)


class FakeBackend:
    def __init__(self, repos: list[dict[str, Any]] | None = None) -> None:
        self.repos = repos or [
            {
                "fullName": "langgenius/dify",
                "description": "LLM 应用开发平台，支持私有部署",
                "language": "TypeScript",
                "license": "Apache-2.0",
                "category": "AI",
                "platform": "other",
                "stars": 50000,
                "pushedAt": "2025-09-01T00:00:00",
                "topics": ["llm", "agent"],
            },
            {
                "fullName": "foo/legacy",
                "description": "旧项目",
                "language": "Python",
                "license": None,
                "category": "AI",
                "platform": "linux",
                "stars": 12,
                "pushedAt": "2019-01-01T00:00:00",
                "topics": [],
                "archived": True,
            },
        ]
        self.created: list[dict[str, Any]] = []
        self.updates: list[tuple[int, dict[str, Any]]] = []
        self.ideas: dict[int, dict[str, Any]] = {}

    async def reserve_chat_quota(self, user_id: int) -> dict[str, Any]:
        return {"allowed": True, "used": 1, "limit": 30, "remaining": 29}

    async def get_idea(self, idea_id: int, *, user_id: int) -> dict[str, Any]:
        return self.ideas[idea_id]

    async def create_idea(self, **kwargs: Any) -> int:
        self.created.append(kwargs)
        idea_id = 100 + len(self.created)
        self.ideas[idea_id] = {
            "id": idea_id,
            "rawText": kwargs["raw_text"],
            "structured": kwargs["structured"],
        }
        return idea_id

    async def update_idea(self, idea_id: int, structured: dict[str, Any]) -> dict[str, Any]:
        self.updates.append((idea_id, structured))
        self.ideas[idea_id]["structured"] = structured
        return self.ideas[idea_id]

    async def search_repos(self, **kwargs: Any) -> list[dict[str, Any]]:
        return []

    async def get_repos_batch(self, full_names: list[str]) -> list[dict[str, Any]]:
        requested = set(full_names)
        return [repo for repo in self.repos if repo["fullName"] in requested]


class FakeVector:
    def __init__(self, hits: list[VectorHit]) -> None:
        self._hits = hits
        self.filters: list[Any] = []
        self.closed = False

    async def search(
        self, vector: list[float], *, limit: int, query_filter: Any = None
    ) -> list[VectorHit]:
        self.filters.append(query_filter)
        return self._hits

    async def close(self) -> None:
        self.closed = True


class FakeEmbedding:
    async def embed_query(self, text: str) -> list[float]:
        return [0.1, 0.2, 0.3]

    async def embed_queries(self, texts: list[str]) -> list[list[float]]:
        return [[0.1, 0.2, 0.3] for _ in texts]


class FakeGroupVector:
    def __init__(self, groups: list[VectorGroup]) -> None:
        self._groups = groups
        self.calls: list[tuple[int, int, Any]] = []

    async def search_groups(
        self,
        vector: list[float],
        *,
        limit: int,
        group_size: int = 2,
        query_filter: Any = None,
    ) -> list[VectorGroup]:
        self.calls.append((limit, group_size, query_filter))
        return self._groups

    async def search(
        self, vector: list[float], *, limit: int, query_filter: Any = None
    ) -> list[VectorHit]:
        raise AssertionError("分组召回成功时不应回退到 chunk 召回")

    async def close(self) -> None:
        return None


class FakeCache:
    def __init__(self) -> None:
        self.data: dict[str, dict[str, Any]] = {}

    async def get_json(self, key: str) -> dict[str, Any] | None:
        return self.data.get(key)

    async def set_json(self, key: str, value: dict[str, Any], ttl: int) -> None:
        self.data[key] = value

    async def close(self) -> None:
        return None


@pytest.fixture
def settings() -> Settings:
    return Settings(
        environment="test",
        qdrant_url="http://127.0.0.1:9",
        backend_url="http://127.0.0.1:9",
        checkpoint_redis_url="redis://127.0.0.1:9/0",
    )


def _hits() -> list[VectorHit]:
    return [
        VectorHit(
            repo_id=1,
            full_name="langgenius/dify",
            score=0.86,
            section="Features",
            content="支持私有部署、LLM 应用编排与 Agent 工作流。",
            source_url="https://github.com/langgenius/dify/blob/main/README.md",
        ),
        VectorHit(
            repo_id=2,
            full_name="foo/legacy",
            score=0.42,
            section="README",
            content="旧项目，已停止维护。",
            source_url="https://github.com/foo/legacy/blob/main/README.md",
        ),
    ]


def _runner(
    settings: Settings,
    backend: FakeBackend,
    vector: FakeVector,
    llm: Any,
    reranker: Any = None,
) -> MatchRunner:
    return MatchRunner(
        settings=settings,
        backend=backend,  # type: ignore[arg-type]
        vector=vector,  # type: ignore[arg-type]
        embedding=FakeEmbedding(),  # type: ignore[arg-type]
        llm=llm,
        cache=FakeCache(),  # type: ignore[arg-type]
        reranker=reranker,
    )


async def _collect(runner: MatchRunner, request: MatchRequest) -> list[Any]:
    return [event async for event in runner.run(request, user_id=USER_ID)]


async def test_match_with_structured_conditions(settings: Settings) -> None:
    backend = FakeBackend()
    vector = FakeVector(_hits())
    runner = _runner(settings, backend, vector, FakeLlm())
    requirement = Requirement(
        goal="搭建自建 AI 应用平台",
        must=[
            Condition(key="language", value="TypeScript"),
            Condition(key="license", value=["Apache-2.0", "MIT"]),
        ],
        exclude=["legacy"],
    )

    events = await _collect(
        runner,
        MatchRequest(
            raw_text="我想自建一个 AI 应用平台，要求 TypeScript 与宽松许可", structured=requirement
        ),
    )

    names = [event.name for event in events]
    assert names[0] == "status"
    assert "parsed" in names
    assert "candidate" in names
    assert names[-1] == "done"

    parsed = next(event for event in events if event.name == "parsed")
    assert parsed.data["requirement"]["must"][0]["key"] == "language"
    assert parsed.data["ideaId"] is not None
    assert backend.created

    candidates = [event.data for event in events if event.name == "candidate"]
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate["repo"]["fullName"] == "langgenius/dify"
    assert candidate["fit"] > 0
    # 未配置 reranker 时 semantic 保持 0，排序由 fit 决定
    assert candidate["breakdown"]["semantic"] == pytest.approx(0.0)
    assert candidate["breakdown"]["coverage"] == 1.0
    assert any(check["status"] == "hit" for check in candidate["conditions"])
    assert candidate["evidence"][0]["section"] == "Features"

    done = events[-1].data
    assert done["total"] == 1
    assert done["cached"] is False


async def test_match_parses_raw_text_with_llm(settings: Settings) -> None:
    backend = FakeBackend()
    vector = FakeVector(_hits())
    llm = FakeLlm(
        requirement=LlmRequirement(
            search_query="data analytics dashboard",
            must=[Condition(key="platform", value="linux")],
            should=[Condition(key="category", value="BI")],
        )
    )
    runner = _runner(settings, backend, vector, llm)

    events = await _collect(runner, MatchRequest(raw_text="想要一个能部署在 Linux 的数据分析看板"))
    parsed = next(event for event in events if event.name == "parsed").data
    assert parsed["requirement"]["degraded"] is False
    # 解析只保留 search_query，不再产出 goal
    assert parsed["requirement"]["goal"] == ""
    assert parsed["requirement"]["search_query"] == "data analytics dashboard"
    assert backend.created[0]["raw_text"] == "想要一个能部署在 Linux 的数据分析看板"


async def test_match_uses_cached_result(settings: Settings) -> None:
    backend = FakeBackend()
    vector = FakeVector(_hits())
    cache = FakeCache()
    runner = MatchRunner(
        settings=settings,
        backend=backend,  # type: ignore[arg-type]
        vector=vector,  # type: ignore[arg-type]
        embedding=FakeEmbedding(),  # type: ignore[arg-type]
        llm=FakeLlm(),
        cache=cache,  # type: ignore[arg-type]
    )
    request = MatchRequest(raw_text="自建 AI 平台", structured=Requirement(goal="自建 AI 平台"))
    first = await _collect(runner, request)
    assert first[-1].data["cached"] is False

    second = await _collect(
        MatchRunner(
            settings=settings,
            backend=backend,  # type: ignore[arg-type]
            vector=vector,  # type: ignore[arg-type]
            embedding=FakeEmbedding(),  # type: ignore[arg-type]
            llm=FakeLlm(),
            cache=cache,  # type: ignore[arg-type]
        ),
        request,
    )
    assert second[-1].data["cached"] is True
    assert second[0].name == "parsed"


def test_hard_filters_only_keep_platform_and_language() -> None:
    requirement = Requirement(
        must=[
            Condition(key="platform", value=["Windows", "macOS"]),
            Condition(key="language", value="python"),
            Condition(key="license", value="MIT"),
            Condition(key="category", value="RAG"),
            Condition(key="min_stars", value=100),
            Condition(key="active_within_days", value=365),
        ]
    )
    filters = collect_hard_filters(requirement)
    # 只有 platform / language 参与召回过滤，其余一律不放行
    assert filters.platforms == ["windows", "mac"]
    assert filters.languages == ["Python"]

    repo = {
        "platform": "macos",
        "language": "Python",
        "license": "MIT",
        "category": "RAG",
        "stars": 500,
        "pushedAt": "2025-01-01T00:00:00",
    }
    # 未参与过滤的条件仍用于契合度判定
    assert evaluate_condition(requirement.must[1], repo, "").status == "hit"
    assert evaluate_condition(requirement.must[2], repo, "").status == "hit"
    assert evaluate_condition(requirement.must[3], repo, "").status == "hit"
    assert evaluate_condition(requirement.must[4], repo, "").status == "hit"

    unknown = {"platform": "other", "license": None, "stars": 10, "pushedAt": None}
    assert evaluate_condition(requirement.must[0], unknown, "").status == "miss"
    assert evaluate_condition(requirement.must[2], unknown, "").status == "unknown"
    assert evaluate_condition(requirement.must[5], unknown, "").status == "unknown"


def test_non_platform_values_do_not_become_hard_filters() -> None:
    # 模型常把 kubernetes / mysql 填成 platform：不能当硬过滤，否则候选池会被清零
    requirement = Requirement(
        must=[Condition(key="platform", value=["kubernetes", "MySQL"])],
    )
    filters = collect_hard_filters(requirement)
    assert filters.platforms == []
    assert evaluate_condition(requirement.must[0], {"platform": "other"}, "").status == "unknown"


def test_vector_filter_only_contains_language_and_platform() -> None:
    filters = collect_hard_filters(
        Requirement(
            must=[
                Condition(key="language", value="python"),
                Condition(key="platform", value="linux"),
                Condition(key="license", value="MIT"),
                Condition(key="category", value="RAG"),
                Condition(key="min_stars", value=100),
            ]
        )
    )
    vector_filter = build_filter(
        languages=filters.languages or None,
        platforms=filters.platforms or None,
    )
    assert vector_filter is not None
    keys = {condition.key for condition in vector_filter.must}
    assert keys == {"language", "platform"}


def test_fit_candidate_breakdown_and_risks() -> None:
    requirement = Requirement(
        goal="AI 平台",
        must=[Condition(key="license", value="MIT")],
    )
    legacy = {
        "fullName": "foo/legacy",
        "license": None,
        "stars": 10,
        "pushedAt": "2018-01-01T00:00:00",
        "archived": True,
        "description": "",
    }
    candidate = fit_candidate(
        repo=legacy,
        semantic=0.4,
        requirement=requirement,
        evidence_hits=[],
    )
    assert candidate.breakdown.coverage == 0.5
    assert candidate.breakdown.maintenance == 0.0
    assert any("未声明" in risk for risk in candidate.risks)
    assert any("归档" in risk for risk in candidate.risks)


def test_normalize_requirement_dedupes_without_goal_fallback() -> None:
    requirement = Requirement(
        must=[Condition(key="language", value="Go"), Condition(key="Language", value="Go")],
        exclude=["SaaS", "saas"],
    )
    normalized = normalize_requirement(requirement, "  我想找 Go 项目  ")
    assert len(normalized.must) == 1
    assert normalized.exclude == ["SaaS"]
    # 不再用原文兜底 goal，检索统一走 search_query
    assert normalized.goal == ""


async def test_parse_requirement_falls_back_when_llm_breaks() -> None:
    class BrokenLlm:
        def with_structured_output(self, schema: type, method: str | None = None) -> Any:
            class Runnable:
                async def ainvoke(self, messages: list[Any], config: Any = None) -> Any:
                    raise RuntimeError("boom")

            return Runnable()

    requirement = await parse_requirement(BrokenLlm(), "需要支持私有部署的笔记工具")
    assert requirement.degraded is True
    assert requirement.goal.startswith("需要支持私有部署")


async def test_match_reports_backend_unavailable_when_recall_breaks(
    settings: Settings,
) -> None:
    class BrokenVector:
        async def search(
            self, vector: list[float], *, limit: int, query_filter: Any = None
        ) -> list[VectorHit]:
            raise RuntimeError("qdrant down")

        async def close(self) -> None:
            return None

    runner = MatchRunner(
        settings=settings,
        backend=FakeBackend(),  # type: ignore[arg-type]
        vector=BrokenVector(),  # type: ignore[arg-type]
        embedding=FakeEmbedding(),  # type: ignore[arg-type]
        llm=FakeLlm(),
        cache=FakeCache(),  # type: ignore[arg-type]
    )
    request = MatchRequest(raw_text="AI 平台", structured=Requirement(goal="AI 平台"))
    with pytest.raises(MatchError) as excinfo:
        async for _ in runner.run(request, user_id=USER_ID):
            pass
    assert excinfo.value.code == "backend_unavailable"


async def test_match_returns_empty_when_recall_is_empty(settings: Settings) -> None:
    runner = _runner(settings, FakeBackend(), FakeVector([]), FakeLlm())
    events = await _collect(
        runner,
        MatchRequest(
            raw_text="需要一个知识库",
            structured=Requirement(goal="知识库", keywords=["知识库"]),
        ),
    )
    candidates = [event.data for event in events if event.name == "candidate"]
    # 不再用站内热门兜底：召回为空就返回空结果
    assert candidates == []
    assert events[-1].data["total"] == 0


async def test_match_ranks_by_fit_without_llm_rerank(settings: Settings) -> None:
    backend = FakeBackend()
    vector = FakeVector(_hits())
    runner = _runner(settings, backend, vector, FakeLlm())
    events = await _collect(
        runner,
        MatchRequest(
            raw_text="AI 平台",
            structured=Requirement(goal="AI 平台", must=[Condition(key="license", value="MIT")]),
        ),
    )
    # 结构体里不再有 LLM 重排字段：排序完全由召回 + 契合度决定
    parsed = next(event for event in events if event.name == "parsed").data
    assert "fitted" not in parsed["requirement"]

    candidates = [event.data for event in events if event.name == "candidate"]
    assert candidates
    assert all("fitted" not in candidate for candidate in candidates)
    assert "rerank_scored" in runner.recall_stats


def test_build_semantic_queries_returns_sub_queries_only() -> None:
    requirement = Requirement(
        goal="私有部署知识库",
        search_query="self-hosted knowledge base RAG",
        sub_questions=["rag document QA", "pdf chat web ui"],
        keywords=["knowledge base", "dify"],
        must=[Condition(key="license", value="MIT")],
    )
    queries = build_semantic_queries(requirement)
    assert queries == ["rag document QA", "pdf chat web ui"]
    assert all(len(query) <= 200 for query in queries)


def test_build_semantic_queries_falls_back_to_search_query() -> None:
    requirement = Requirement(
        search_query="self-hosted RAG",
        sub_questions=["纯中文子问题"],
    )
    assert build_semantic_queries(requirement) == ["self-hosted RAG"]


def test_build_semantic_queries_skips_non_english_query() -> None:
    # 无英文内容的 query 不进入向量通道；英文改写由 runner 在召回前完成
    assert build_semantic_queries(Requirement(goal="知识库")) == []
    assert build_semantic_queries(
        Requirement(goal="知识库", search_query="纯中文描述")
    ) == []
    assert build_semantic_queries(
        Requirement(goal="知识库", sub_questions=["纯中文子问题"])
    ) == []


def test_normalize_sub_questions_dedupes_and_limits() -> None:
    assert normalize_sub_questions(
        ["rag document QA", "RAG document QA", "pdf chat", "纯中文子问题"],
        "self-hosted knowledge base RAG",
    ) == ["rag document QA", "pdf chat"]


async def test_split_sub_questions_uses_llm_schema() -> None:
    llm = FakeLlm(
        sub_questions=["rag document QA", "pdf chat web ui", "self-hosted knowledge base"]
    )
    assert await split_sub_questions(llm, "self-hosted knowledge base RAG") == [
        "rag document QA",
        "pdf chat web ui",
        "self-hosted knowledge base",
    ]


def test_fuse_recall_rankings_weighted_and_limit() -> None:
    # 两路都命中的 c 排第一；单路各自的第 1 名紧随其后
    assert fuse_recall_rankings(
        [["a", "b", "c"], ["c", "d"]], [0.5, 0.5], limit=10
    ) == ["c", "a", "b", "d"]
    # 权重不同时，高权重单路命中优先
    assert fuse_recall_rankings([["x"], ["y"]], [0.8, 0.2], limit=2) == ["x", "y"]
    # 只保留前 limit 个仓库进入精排
    vector_ranking = [f"repo-{index}" for index in range(100)]
    assert len(fuse_recall_rankings([vector_ranking, []], [0.5, 0.5], limit=60)) == 60


async def test_keyword_only_repo_enters_rrf_pool(settings: Settings) -> None:
    class KeywordBackend(FakeBackend):
        async def search_repos(self, **kwargs: Any) -> list[dict[str, Any]]:
            return [
                {
                    "fullName": "foo/keyword-only",
                    "description": "keyword only repo",
                    "language": "Python",
                    "license": "MIT",
                    "category": "AI",
                    "platform": "linux",
                    "stars": 100,
                    "pushedAt": "2025-08-01T00:00:00",
                    "topics": [],
                }
            ]

    backend = KeywordBackend(
        [
            *FakeBackend().repos,
            {
                "fullName": "foo/keyword-only",
                "description": "keyword only repo",
                "language": "Python",
                "license": "MIT",
                "category": "AI",
                "platform": "linux",
                "stars": 100,
                "pushedAt": "2025-08-01T00:00:00",
                "topics": [],
            },
        ]
    )
    vector = FakeGroupVector(
        [
            VectorGroup(
                repo_id=1,
                full_name="langgenius/dify",
                best_score=0.81,
                hits=[],
            )
        ]
    )
    runner = _runner(settings, backend, vector, FakeLlm())  # type: ignore[arg-type]
    events = await _collect(
        runner,
        MatchRequest(
            raw_text="AI platform",
            structured=Requirement(
                goal="AI platform",
                search_query="AI platform",
                keywords=["keyword-only"],
            ),
        ),
    )

    pool = runner.recall_stats["pool_names"]
    assert "foo/keyword-only" in pool
    assert "langgenius/dify" in pool
    assert len([event for event in events if event.name == "candidate"]) >= 1


async def test_group_recall_returns_repo_level_pool(settings: Settings) -> None:
    groups = [
        VectorGroup(
            repo_id=1,
            full_name="langgenius/dify",
            best_score=0.81,
            hits=[
                VectorHit(
                    repo_id=1,
                    full_name="langgenius/dify",
                    score=0.81,
                    section="Features",
                    content="LLM 应用编排与 Agent 工作流。",
                    source_url="",
                )
            ],
        ),
        VectorGroup(
            repo_id=3,
            full_name="foo/next",
            best_score=0.72,
            hits=[
                VectorHit(
                    repo_id=3,
                    full_name="foo/next",
                    score=0.72,
                    section="README",
                    content="知识库，支持 Docker。",
                    source_url="",
                )
            ],
        ),
    ]
    vector = FakeGroupVector(groups)
    backend = FakeBackend(
        [
            *FakeBackend().repos,
            {
                "fullName": "foo/next",
                "description": "新一代知识库",
                "language": "TypeScript",
                "license": "MIT",
                "category": "AI",
                "platform": "linux",
                "stars": 800,
                "pushedAt": "2025-08-01T00:00:00",
                "topics": [],
            },
        ]
    )
    runner = _runner(settings, backend, vector, FakeLlm())  # type: ignore[arg-type]
    events = await _collect(
        runner,
        MatchRequest(raw_text="AI 平台", structured=Requirement(goal="AI 平台")),
    )

    assert vector.calls, "应调用分组召回"
    limit, group_size, _ = vector.calls[0]
    assert limit == settings.match_recall_limit
    assert group_size == settings.match_group_size
    # limit 语义是仓库数：只返回 2 个仓库，不会因为一个仓库多块而膨胀
    assert runner.recall_stats["vector_repos"] == 2
    # 英文单路召回：每次查询只走一条向量通道
    assert len(vector.calls) == 1
    assert runner.recall_stats["vector_groups"] == 2

    candidates = [event.data for event in events if event.name == "candidate"]
    assert {item["repo"]["fullName"] for item in candidates} == {
        "langgenius/dify",
        "foo/next",
    }


def test_cache_key_carries_pipeline_version(settings: Settings) -> None:
    runner = _runner(settings, FakeBackend(), FakeVector([]), FakeLlm())
    request = MatchRequest(raw_text="x", structured=Requirement(goal="x"))
    key = runner._cache_key(request, USER_ID, 6)
    assert key.startswith(f"match:{settings.match_cache_version}:{USER_ID}:")

    newer = Settings(match_cache_version="v-next")
    other = _runner(newer, FakeBackend(), FakeVector([]), FakeLlm())
    assert other._cache_key(request, USER_ID, 6) != key


def test_rerank_query_and_document_builders() -> None:
    requirement = Requirement(goal="知识库", search_query="self-hosted RAG")
    assert build_rerank_query(requirement, "原文") == "self-hosted RAG"
    # 不再回退 goal：无英文检索句时只用英文原文，仍无英文则不进入交叉编码器
    assert (
        build_rerank_query(Requirement(goal="知识库"), "plain english text")
        == "plain english text"
    )
    assert build_rerank_query(Requirement(goal="纯中文"), "纯中文原文") == ""

    document = build_rerank_document(
        {"description": "开源知识库", "topics": ["rag", "search"]},
        [
            VectorHit(
                repo_id=1,
                full_name="a/b",
                score=0.9,
                section="Features",
                content="支持中文全文检索与 Docker 部署。",
                source_url="",
            )
        ],
    )
    assert "开源知识库" in document
    assert "rag" in document
    assert "Docker 部署" in document


def test_build_rerank_query_weights_splits_subquestions() -> None:
    requirement = Requirement(
        search_query="self-hosted media server",
        sub_questions=["movie streaming server", "music streaming server"],
    )
    assert build_rerank_query_weights(requirement, None) == [
        ("movie streaming server", pytest.approx(1 / 2)),
        ("music streaming server", pytest.approx(1 / 2)),
    ]


def test_subquestion_limit_depends_on_facets() -> None:
    assert subquestion_limit(Requirement(search_query="simple query")) == 2
    assert (
        subquestion_limit(
            Requirement(
                search_query="complex query",
                must=[Condition(key="platform", value="linux")],
                should=[Condition(key="license", value="MIT")],
            )
        )
        == 4
    )


class FakeReranker:
    enabled = True

    def __init__(self, scores: list[float]) -> None:
        self._scores = scores
        self.queries: list[str] = []
        self.documents: list[str] = []

    async def score(self, query: str, documents: list[str]) -> list[float]:
        self.queries.append(query)
        self.documents = documents
        return self._scores


class BrokenReranker:
    enabled = True

    async def score(self, query: str, documents: list[str]) -> list[float]:
        raise RerankError("boom")


class MultiQueryReranker:
    enabled = True

    def __init__(self, scores_by_query: dict[str, list[float]]) -> None:
        self._scores_by_query = scores_by_query
        self.queries: list[str] = []

    async def score(self, query: str, documents: list[str]) -> list[float]:
        self.queries.append(query)
        return self._scores_by_query.get(query, [0.0] * len(documents))


def _rerank_fixture() -> tuple[FakeBackend, FakeGroupVector, list[VectorGroup]]:
    groups = [
        VectorGroup(
            repo_id=1,
            full_name="langgenius/dify",
            best_score=0.81,
            hits=[
                VectorHit(
                    repo_id=1,
                    full_name="langgenius/dify",
                    score=0.81,
                    section="Features",
                    content="LLM 应用编排与 Agent 工作流。",
                    source_url="",
                )
            ],
        ),
        VectorGroup(
            repo_id=3,
            full_name="foo/next",
            best_score=0.72,
            hits=[
                VectorHit(
                    repo_id=3,
                    full_name="foo/next",
                    score=0.72,
                    section="README",
                    content="知识库，支持 Docker。",
                    source_url="",
                )
            ],
        ),
    ]
    backend = FakeBackend(
        [
            *FakeBackend().repos,
            {
                "fullName": "foo/next",
                "description": "新一代知识库",
                "language": "TypeScript",
                "license": "MIT",
                "category": "AI",
                "platform": "linux",
                "stars": 800,
                "pushedAt": "2025-08-01T00:00:00",
                "topics": [],
            },
        ]
    )
    return backend, FakeGroupVector(groups), groups


async def test_rerank_sets_semantic_score(settings: Settings) -> None:
    backend, vector, _ = _rerank_fixture()
    reranker = FakeReranker([0.1, 0.9])
    runner = _runner(settings, backend, vector, FakeLlm(), reranker=reranker)  # type: ignore[arg-type]
    events = await _collect(
        runner,
        MatchRequest(
            raw_text="AI 平台",
            structured=Requirement(goal="AI 平台", search_query="AI platform"),
        ),
    )

    # normalize_search_query 会清掉 platform 这类泛词，因此只保留 AI
    assert reranker.queries == ["AI"]
    assert runner.recall_stats["rerank_scored"] == 2
    assert runner.recall_stats["rerank_failed"] is False

    candidates = {
        event.data["repo"]["fullName"]: event.data
        for event in events
        if event.name == "candidate"
    }
    # 取消 RRF 后 semantic 直接等于 rerank 分数
    assert candidates["foo/next"]["breakdown"]["semantic"] == pytest.approx(0.9)
    assert candidates["langgenius/dify"]["breakdown"]["semantic"] == pytest.approx(0.1)


async def test_rerank_weighted_average_over_subquestions(settings: Settings) -> None:
    backend, vector, _ = _rerank_fixture()
    requirement = Requirement(
        search_query="AI platform",
        sub_questions=["knowledge base", "agent workflow"],
    )
    reranker = MultiQueryReranker(
        {
            "AI": [0.1, 0.2],
            "knowledge base": [0.5, 0.1],
            "agent workflow": [0.3, 0.3],
        }
    )
    runner = _runner(
        settings, backend, vector, FakeLlm(), reranker=reranker  # type: ignore[arg-type]
    )
    events = await _collect(
        runner,
        MatchRequest(raw_text="AI 平台", structured=requirement),
    )

    assert reranker.queries == ["knowledge base", "agent workflow"]
    assert runner.recall_stats["sub_question_count"] == 2
    assert runner.recall_stats["route_weights"] == [
        pytest.approx(0.4),
        pytest.approx(0.4),
        pytest.approx(0.2),
    ]
    candidates = {
        event.data["repo"]["fullName"]: event.data
        for event in events
        if event.name == "candidate"
    }
    # dify: (0.5 + 0.3) / 2 = 0.4
    assert candidates["langgenius/dify"]["breakdown"]["semantic"] == pytest.approx(0.4)
    # next: (0.1 + 0.3) / 2 = 0.2
    assert candidates["foo/next"]["breakdown"]["semantic"] == pytest.approx(0.2)


async def test_rerank_failure_falls_back_to_normalized_rrf(settings: Settings) -> None:
    backend, vector, _ = _rerank_fixture()
    runner = _runner(
        settings, backend, vector, FakeLlm(), reranker=BrokenReranker()  # type: ignore[arg-type]
    )
    events = await _collect(
        runner,
        MatchRequest(raw_text="AI 平台", structured=Requirement(goal="AI 平台")),
    )

    assert runner.rerank_degraded is True
    assert runner.recall_stats["rerank_failed"] is True
    assert runner.recall_stats["rerank_scored"] == 0
    assert runner.recall_stats["rerank_degraded"] is True

    ordered = [event.data for event in events if event.name == "candidate"]
    assert [item["repo"]["fullName"] for item in ordered] == [
        "langgenius/dify",
        "foo/next",
    ]
    semantics = [item["breakdown"]["semantic"] for item in ordered]
    assert all(0.0 < score <= 1.0 for score in semantics)
    assert semantics[0] == pytest.approx(1.0)
    assert semantics[0] > semantics[1]
    assert events[-1].data.get("rerank_degraded") is True



# ============================================================================
# W0-2：召回 / 重排并行化（embed_queries 批量、并发上限、顺序确定性、异常隔离）
# ============================================================================


class _ConcurrencyProbe:
    """记录同时在途的调用数，用于断言并发确实发生且不超过信号量上限。"""

    def __init__(self) -> None:
        self.in_flight = 0
        self.max_in_flight = 0

    async def run(self, delay: float) -> None:
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            await asyncio.sleep(delay)
        finally:
            self.in_flight -= 1


class RecordingEmbedding:
    def __init__(
        self,
        *,
        batch_error: Exception | None = None,
        bad_queries: set[str] | None = None,
    ) -> None:
        self.batch_calls: list[list[str]] = []
        self.single_calls: list[str] = []
        self._batch_error = batch_error
        self._bad = bad_queries or set()

    async def embed_query(self, text: str) -> list[float]:
        self.single_calls.append(text)
        if text in self._bad:
            raise EmbeddingInputError("bad input")
        return [float(len(text)), 0.0, 1.0]

    async def embed_queries(self, texts: list[str]) -> list[list[float]]:
        self.batch_calls.append(list(texts))
        if self._batch_error is not None:
            raise self._batch_error
        return [[float(len(text)), 0.0, 1.0] for text in texts]


class SingleOnlyEmbedding:
    """旧式 embedding（只有 embed_query）：应回退为逐条并发调用。"""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def embed_query(self, text: str) -> list[float]:
        self.calls.append(text)
        return [0.1, 0.2, 0.3]


def _runner_with(
    settings: Settings,
    *,
    embedding: Any,
    vector: Any = None,
    backend: Any = None,
    reranker: Any = None,
) -> MatchRunner:
    return MatchRunner(
        settings=settings,
        backend=backend or FakeBackend(),  # type: ignore[arg-type]
        vector=vector or FakeVector([]),  # type: ignore[arg-type]
        embedding=embedding,  # type: ignore[arg-type]
        llm=FakeLlm(),
        cache=FakeCache(),  # type: ignore[arg-type]
        reranker=reranker,
    )


async def test_embed_queries_batches_all_sub_questions_in_one_call(settings: Settings) -> None:
    embedding = RecordingEmbedding()
    runner = _runner_with(settings, embedding=embedding)
    queries = ["rag document qa", "pdf chat web ui", "self hosted knowledge base"]

    pairs = await runner._embed_queries(queries)

    assert embedding.batch_calls == [queries]
    assert embedding.single_calls == []
    assert [query for query, _ in pairs] == queries
    assert [vector[0] for _, vector in pairs] == [float(len(q)) for q in queries]


async def test_embed_queries_input_error_falls_back_per_query(settings: Settings) -> None:
    embedding = RecordingEmbedding(
        batch_error=EmbeddingInputError("bad input"), bad_queries={"bad query"}
    )
    runner = _runner_with(settings, embedding=embedding)

    pairs = await runner._embed_queries(["good one", "bad query", "good two"])

    # 单条坏输入只跳过该路，其余按原顺序保留（与串行逐条容错一致）
    assert [query for query, _ in pairs] == ["good one", "good two"]
    assert sorted(embedding.single_calls) == sorted(["good one", "bad query", "good two"])


async def test_embed_queries_outage_does_not_retry_per_query(settings: Settings) -> None:
    embedding = RecordingEmbedding(batch_error=RuntimeError("provider down"))
    runner = _runner_with(settings, embedding=embedding)

    assert await runner._embed_queries(["a query", "b query"]) == []
    # 供应商整体不可用时不逐条重试，避免放大故障
    assert embedding.single_calls == []


async def test_embed_queries_falls_back_when_batch_api_missing(settings: Settings) -> None:
    embedding = SingleOnlyEmbedding()
    runner = _runner_with(settings, embedding=embedding)

    pairs = await runner._embed_queries(["first query", "second query"])

    assert [query for query, _ in pairs] == ["first query", "second query"]
    assert sorted(embedding.calls) == ["first query", "second query"]


async def test_embed_queries_malformed_batch_falls_back(settings: Settings) -> None:
    class ShortBatchEmbedding(RecordingEmbedding):
        async def embed_queries(self, texts: list[str]) -> list[list[float]]:
            self.batch_calls.append(list(texts))
            return [[0.1]]  # 条数与 query 不一致

    embedding = ShortBatchEmbedding()
    runner = _runner_with(settings, embedding=embedding)

    pairs = await runner._embed_queries(["first query", "second query"])

    assert [query for query, _ in pairs] == ["first query", "second query"]
    assert len(embedding.single_calls) == 2


class _OrderedGroupVector:
    """按向量首元素返回不同分组；越靠前的 query 越慢完成，检验顺序不随完成次序抖动。"""

    def __init__(self, groups_by_key: dict[float, list[VectorGroup]], delays: dict[float, float]):
        self._groups = groups_by_key
        self._delays = delays
        self.probe = _ConcurrencyProbe()
        self.completed: list[float] = []

    async def search_groups(
        self,
        vector: list[float],
        *,
        limit: int,
        group_size: int = 2,
        query_filter: Any = None,
    ) -> list[VectorGroup]:
        key = vector[0]
        await self.probe.run(self._delays.get(key, 0.0))
        self.completed.append(key)
        return self._groups.get(key, [])

    async def search(
        self, vector: list[float], *, limit: int, query_filter: Any = None
    ) -> list[VectorHit]:
        raise AssertionError("分组召回成功时不应回退到 chunk 召回")


def _group(name: str, repo_id: int, section: str) -> VectorGroup:
    return VectorGroup(
        repo_id=repo_id,
        full_name=name,
        best_score=0.5,
        hits=[
            VectorHit(
                repo_id=repo_id,
                full_name=name,
                score=0.5,
                section=section,
                content=section,
                source_url="",
            )
        ],
    )


async def test_vector_channels_run_concurrently_with_deterministic_order(
    settings: Settings,
) -> None:
    keys = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    groups = {
        key: [
            _group(f"repo/{int(key)}", int(key), f"s{int(key)}"),
            _group("shared/x", 99, f"x{key}"),
        ]
        for key in keys
    }
    # 第一路最慢、最后一路最快：完成顺序与输入顺序相反
    delays = {key: 0.01 * (len(keys) - index) for index, key in enumerate(keys)}
    vector = _OrderedGroupVector(groups, delays)
    runner = _runner_with(settings, embedding=FakeEmbedding(), vector=vector)

    channels, hits_by_name, group_count = await runner._vector_channels(
        [[key, 0.0] for key in keys], None
    )

    assert vector.completed != keys  # 确实乱序完成
    assert channels == [[f"repo/{int(key)}", "shared/x"] for key in keys]
    # 同名仓库的 hits 按 query 输入顺序合并，而非完成顺序
    assert [hit.section for hit in hits_by_name["shared/x"]] == [f"x{key}" for key in keys]
    assert group_count == 2 * len(keys)
    assert 1 < vector.probe.max_in_flight <= match_graph.VECTOR_SEARCH_CONCURRENCY


async def test_vector_channels_failure_keeps_vector_failed_semantics(settings: Settings) -> None:
    class HalfBrokenVector:
        async def search(
            self, vector: list[float], *, limit: int, query_filter: Any = None
        ) -> list[VectorHit]:
            if vector[0] == 2.0:
                raise RuntimeError("qdrant down")
            return []

    no_group = settings.model_copy(update={"match_group_recall_enabled": False})
    runner = _runner_with(no_group, embedding=RecordingEmbedding(), vector=HalfBrokenVector())

    with pytest.raises(RuntimeError):
        await runner._vector_channels([[1.0], [2.0], [3.0]], None)

    # RecordingEmbedding 向量首元素 = query 长度："bb" 命中故障路 → 整个向量通道降级
    query_vectors, channels, hits, groups, failed = await runner._semantic_channels(
        ["a", "bb", "ccc"], None
    )
    assert failed is True
    assert [query for query, _ in query_vectors] == ["a", "bb", "ccc"]
    assert channels == [] and not hits and groups == 0

    ok_vectors, ok_channels, _, _, ok_failed = await runner._semantic_channels(
        ["a", "ccc"], None
    )
    assert ok_failed is False and len(ok_vectors) == 2 and ok_channels == [[], []]


class _RecordingLogger:
    """替换模块 logger：避免 structlog 缓存 logger 导致 capture_logs 在全量运行时漏捕获。"""

    def __init__(self) -> None:
        self.records: list[dict[str, Any]] = []

    def _log(self, level: str, event: str, **kwargs: Any) -> None:
        self.records.append({"level": level, "event": event, **kwargs})

    def warning(self, event: str, **kwargs: Any) -> None:
        self._log("warning", event, **kwargs)

    def info(self, event: str, **kwargs: Any) -> None:
        self._log("info", event, **kwargs)

    def debug(self, event: str, **kwargs: Any) -> None:
        self._log("debug", event, **kwargs)


async def test_keyword_channel_concurrent_ordered_and_isolated(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    probe = _ConcurrencyProbe()
    recorder = _RecordingLogger()
    monkeypatch.setattr(match_graph, "logger", recorder)

    class SlowKeywordBackend(FakeBackend):
        async def search_repos(self, **kwargs: Any) -> list[dict[str, Any]]:
            term = kwargs["q"]
            index = int(term.split("-")[1])
            # 越靠前的词越慢返回
            await probe.run(0.01 * (6 - index))
            if index == 2:
                raise BackendError("upstream 503 secret-term", status=503)
            return [
                {"fullName": f"only/{index}", "description": "x"},
                {"fullName": "shared/repo", "description": f"from-{index}"},
            ]

    backend = SlowKeywordBackend()
    runner = _runner_with(settings, embedding=FakeEmbedding(), backend=backend)
    requirement = Requirement(
        search_query="term query",
        keywords=["term-1", "term-2", "term-3", "term-4", "term-5"],
    )
    intent = match_graph.detect_intent("term query")

    channel, repos = await runner._keyword_channel(
        requirement, None, collect_hard_filters(requirement), intent
    )
    logs = recorder.records

    assert 1 < probe.max_in_flight <= match_graph.KEYWORD_SEARCH_CONCURRENCY
    # 名次相同（都是第 1 名）时按词序稳定；shared/repo 的元数据取第一个成功词
    assert channel == ["only/1", "only/3", "only/4", "only/5", "shared/repo"]
    assert repos[-1]["description"] == "from-1"
    failures = [log for log in logs if log.get("event") == "keyword_search_failed"]
    assert len(failures) == 1
    assert failures[0]["status"] == 503
    assert "secret-term" not in json.dumps(logs, ensure_ascii=False)


async def test_recall_runs_vector_and_keyword_branches_concurrently(
    settings: Settings,
) -> None:
    started: list[str] = []
    gate = asyncio.Event()

    class GateVector(FakeVector):
        async def search(
            self, vector: list[float], *, limit: int, query_filter: Any = None
        ) -> list[VectorHit]:
            started.append("vector")
            await asyncio.wait_for(gate.wait(), timeout=1.0)
            return _hits()

    class GateBackend(FakeBackend):
        async def search_repos(self, **kwargs: Any) -> list[dict[str, Any]]:
            started.append("keyword")
            gate.set()  # 若两路串行，向量分支会在此之前超时
            return []

    no_group = settings.model_copy(update={"match_group_recall_enabled": False})
    runner = _runner_with(
        no_group, embedding=FakeEmbedding(), vector=GateVector([]), backend=GateBackend()
    )
    requirement = Requirement(search_query="ai platform agent", keywords=["agent"])
    outcome = await runner._recall(requirement, None, collect_hard_filters(requirement))

    assert set(started) == {"vector", "keyword"}
    assert outcome.vector_failed is False
    assert "langgenius/dify" in (outcome.pool_names or [])


class _SlowMultiQueryReranker:
    enabled = True

    def __init__(
        self,
        scores_by_query: dict[str, list[float]],
        *,
        delays: dict[str, float],
        failing: set[str] | None = None,
    ) -> None:
        self._scores = scores_by_query
        self._delays = delays
        self._failing = failing or set()
        self.probe = _ConcurrencyProbe()
        self.completed: list[str] = []

    async def score(self, query: str, documents: list[str]) -> list[float]:
        await self.probe.run(self._delays.get(query, 0.0))
        self.completed.append(query)
        if query in self._failing:
            raise RerankError("upstream 503")
        return self._scores[query]


async def test_rerank_concurrency_bounded_and_order_stable(settings: Settings) -> None:
    backend, vector, _ = _rerank_fixture()
    sub_questions = ["q one", "q two", "q three", "q four"]
    scores = {
        "q one": [0.9, 0.1],
        "q two": [0.7, 0.3],
        "q three": [0.2, 0.6],
        "q four": [0.4, 0.4],
    }
    delays = {"q one": 0.04, "q two": 0.03, "q three": 0.02, "q four": 0.01}
    reranker = _SlowMultiQueryReranker(scores, delays=delays)
    runner = _runner(
        settings, backend, vector, FakeLlm(), reranker=reranker  # type: ignore[arg-type]
    )
    events = await _collect(
        runner,
        MatchRequest(
            raw_text="AI 平台",
            structured=Requirement(search_query="AI platform", sub_questions=sub_questions),
        ),
    )

    assert reranker.probe.max_in_flight == match_graph.RERANK_QUERY_CONCURRENCY
    assert reranker.completed != sub_questions  # 完成顺序与 query 顺序不同
    candidates = {
        event.data["repo"]["fullName"]: event.data
        for event in events
        if event.name == "candidate"
    }
    # 等权平均（公式不变）：dify=(0.9+0.7+0.2+0.4)/4, next=(0.1+0.3+0.6+0.4)/4
    assert candidates["langgenius/dify"]["breakdown"]["semantic"] == pytest.approx(0.55)
    assert candidates["foo/next"]["breakdown"]["semantic"] == pytest.approx(0.35)
    assert runner.recall_stats["rerank_failed"] is False
    assert runner.rerank_degraded is False


async def test_rerank_partial_failure_is_isolated(settings: Settings) -> None:
    backend, vector, _ = _rerank_fixture()
    scores = {"q one": [0.8, 0.2], "q two": [0.0, 0.0]}
    reranker = _SlowMultiQueryReranker(
        scores, delays={"q one": 0.02, "q two": 0.0}, failing={"q two"}
    )
    runner = _runner(
        settings, backend, vector, FakeLlm(), reranker=reranker  # type: ignore[arg-type]
    )
    events = await _collect(
        runner,
        MatchRequest(
            raw_text="AI 平台",
            structured=Requirement(search_query="AI platform", sub_questions=["q one", "q two"]),
        ),
    )

    candidates = {
        event.data["repo"]["fullName"]: event.data
        for event in events
        if event.name == "candidate"
    }
    # 失败路不参与加权：只剩 q one，按其权重归一化
    assert candidates["langgenius/dify"]["breakdown"]["semantic"] == pytest.approx(0.8)
    assert candidates["foo/next"]["breakdown"]["semantic"] == pytest.approx(0.2)
    assert runner.recall_stats["rerank_failed"] is True
    assert runner.recall_stats["rerank_scored"] == 2
    # 部分失败不触发降级
    assert runner.rerank_degraded is False
    assert events[-1].data.get("rerank_degraded") is None


async def test_gather_bounded_preserves_order_and_returns_exceptions() -> None:
    probe = _ConcurrencyProbe()

    async def job(index: int) -> int:
        await probe.run(0.005 * (5 - index))
        if index == 3:
            raise ValueError("boom")
        return index

    results = await match_graph.gather_bounded([job(i) for i in range(5)], limit=2)

    assert results[:3] == [0, 1, 2]
    assert isinstance(results[3], ValueError)
    assert results[4] == 4
    assert probe.max_in_flight == 2
