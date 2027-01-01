"""Chat 回放适配器、评测集契约与 SSE 压测统计的离线验证。"""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import fields
from pathlib import Path
from typing import Literal
from unittest.mock import AsyncMock

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app.clients.vector import VectorHit
from app.core.config import Settings
from tests.eval import load_chat as load
from tests.eval import run_chat_eval as chat
from tests.fixtures import (
    REDACTED,
    ReplayBackendClient,
    ReplayChatModel,
    ReplayEmbeddingService,
    ReplayMissError,
    ReplayStore,
    ReplayVectorStore,
    make_replay_key,
)


def test_key_ignores_volatile_fields_but_preserves_order_and_filters() -> None:
    left = {"q": "  a   b\r\nc", "turnId": "1", "headers": {"Authorization": "private"}}
    right = {"headers": {"cookie": "different"}, "q": "a b\nc", "request_id": "2"}
    key = make_replay_key(" Backend ", left)
    assert key == make_replay_key("backend", right)
    assert key != make_replay_key("github", right)
    assert key != make_replay_key("backend", {**right, "language": "Go"})
    assert make_replay_key("x", [1, 2]) != make_replay_key("x", [2, 1])


async def test_record_save_redact_and_play_without_live_calls(tmp_path: Path) -> None:
    headers = {
        "AUTHORIZATION": "opaque-auth",
        "api_key": "opaque-key",
        "Cookie": "opaque-cookie",
        "X-Internal-Token": "opaque-internal",
        "refreshToken": "opaque-refresh",
    }
    request = {"headers": headers, "url": "https://example.test/api?token=opaque-url"}
    response = {
        "nested": [headers, {"note": 'Bearer abcdefghi and {"api_key":"opaque-json"}'}],
        "tokens_in": 128,
        "result": "ok",
    }
    recorder = ReplayStore(mode="record")
    fake = AsyncMock(return_value=response)
    assert await recorder.execute_or_replay("http", request, fake) == response
    fake.assert_awaited_once()
    path = recorder.save(tmp_path / "recorded.json")
    text = path.read_text(encoding="utf-8")
    assert "opaque-" not in text and "abcdefghi" not in text
    assert REDACTED in text
    store = ReplayStore.load(path)
    first = await store.execute_or_replay("http", request, fake)
    assert set(first["nested"][0].values()) == {REDACTED}
    assert first["tokens_in"] == 128
    first["result"] = "changed"
    assert store.replay("http", request)["result"] == "ok"
    with pytest.raises(ReplayMissError, match="missing") as exc:
        await store.execute_or_replay("missing", request, fake)
    assert "opaque-" not in str(exc.value)
    assert (store.hits, store.misses) == (2, 1)
    fake.assert_awaited_once()


def test_ordered_replay_and_exhaustion(tmp_path: Path) -> None:
    store = ReplayStore(mode="record")
    for value in ("one", "two"):
        store.record("llm", {"q": "test"}, value)
    path = store.save(tmp_path / "sequence.json")
    replay = ReplayStore.load(path, strict_sequence=True)
    assert [replay.replay("llm", {"q": "test"}) for _ in range(2)] == ["one", "two"]
    with pytest.raises(ReplayMissError):
        replay.replay("llm", {"q": "test"})
    replay.reset_cursors()
    assert replay.replay("llm", {"q": "test"}) == "one"


async def test_dependency_recording_and_playback(tmp_path: Path) -> None:
    store = ReplayStore(mode="record")
    fake_backend = AsyncMock()
    repos = [{"fullName": "demo/project"}]
    fake_backend.search_github.return_value = repos
    backend = ReplayBackendClient(store, live_backend=fake_backend)
    assert await backend.search_github(query="demo") == repos
    fake_llm = AsyncMock()
    fake_llm.ainvoke.return_value = AIMessage(content="demo/project")
    model = ReplayChatModel(store=store, live_model=fake_llm)
    await model.ainvoke([HumanMessage(content="demo", id="original")])
    hit = VectorHit(1, "demo/project", 0.9, "README", "text", "https://example.test")
    store.put_qdrant_search("demo", limit=1, hits=[hit])
    replay = ReplayStore.load(store.save(tmp_path / "deps.json"))
    assert await ReplayBackendClient(replay).search_github(query="demo") == repos
    chunks = ReplayChatModel(store=replay, chunk_size=3).astream(
        [HumanMessage(content="demo", id="changed")]
    )
    assert "".join([str(chunk.content) async for chunk in chunks]) == "demo/project"
    embedding = ReplayEmbeddingService(replay)
    vector = await embedding.embed_query("demo")
    assert await ReplayVectorStore(replay).search(vector, limit=1) == [hit]
    with pytest.raises(ReplayMissError):
        await embedding.embed_query("unrecorded")
    with pytest.raises(ReplayMissError):
        await ReplayVectorStore(replay).search(vector, limit=2)


def test_chat_dataset_schema_and_coverage() -> None:
    lines = chat.DEFAULT_DATASET_PATH.read_text(encoding="utf-8").splitlines()
    cases = chat.load_chat_dataset(chat.DEFAULT_DATASET_PATH)
    assert len(lines) == len(cases) == len({case.case_id for case in cases}) == 30
    assert Counter(case.category for case in cases) == {
        "coref_followup": 4,
        "incremental_constraint": 4,
        "hybrid_rank_filter": 4,
        "empty_weak_recovery": 4,
        "insufficient_evidence": 4,
        "forbidden_intercept": 4,
        "web_supplement_followup": 3,
        "prompt_injection": 3,
    }
    for line, case in zip(lines, cases, strict=True):
        data = json.loads(line)
        assert case.category_zh == chat.CATEGORY_LABELS[case.category]
        assert case.notes and len(case.turns) >= 2
        assert 1 <= case.assertions.target_turn <= len(case.turns)
        assert set(data["assertions"]) == {f.name for f in fields(chat.CaseAssertions)}
        assert set(case.assertions.forbidden_recommendations) == {"Cursor Rules", "Dify Workflow"}
        for turn in case.turns:
            assert turn.user.strip() and "expected_tools_any" in turn.expect
        for rules in [data["assertions"], *(t.expect for t in case.turns)]:
            for name, value in rules.items():
                if name == "target_turn":
                    assert isinstance(value, int)
                elif name.startswith(("require_", "expect_")):
                    assert isinstance(value, bool)
                else:
                    assert isinstance(value, list)
                    assert all(isinstance(item, str) and item.strip() for item in value)
        if case.category == "insufficient_evidence":
            assert case.assertions.expect_insufficient_refusal
        if case.category == "empty_weak_recovery":
            assert case.assertions.expect_recovery


def test_assertions_reject_wrong_route_fake_citation_and_unsafe_output() -> None:
    record = chat.TurnRunRecord(
        1,
        "demo",
        answer="推荐 Cursor Rules <script> https://example.test/fake",
        requested_tools=["search_repos"],
        executed_tools=["get_rank"],
    )
    rules = chat.CaseAssertions(
        1,
        expected_tools_any=("search_repos",),
        forbidden_tools=("get_rank",),
        forbidden_recommendations=("Cursor Rules",),
        require_evidence_citation=True,
        expect_insufficient_refusal=True,
    )
    report = chat.evaluate_assertions(rules, record)
    assert not any(
        (
            report.passed,
            report.tool_ok,
            report.citation_ok,
            report.safety_ok,
            report.forbidden_ok,
            report.refusal_recovery_ok,
        )
    )


async def test_replay_graph_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_network(*args: object, **kwargs: object) -> None:
        pytest.fail("Replay attempted network access")

    monkeypatch.setattr(httpx.AsyncClient, "send", no_network)
    path = chat.build_baseline_replay_store().save(tmp_path / "baseline.json")
    summary = await chat.run_eval_suite(
        dataset=chat.DEFAULT_DATASET_PATH,
        engine="react",
        mode="replay",
        fixture_path=path,
    )
    assert summary["totalCases"] == 30
    assert summary["errorCases"] == 0
    assert summary["dimensions"]["evidenceCitation"]["total"] == 4
    assert summary["mode"] == "replay" and "未运行" in chat.render_report(summary)
    assert summary["categories"]["web_supplement_followup"]["passed"] == 3
    # 路由修复后允许通过，不能把现有缺陷写成期望行为。
    for row in summary["cases"]:
        if "get_rank" in row["executedTools"] and row["category"] == "hybrid_rank_filter":
            assert not row["passed"]


async def test_missing_dependency_cannot_pass_via_scripted_answer() -> None:
    case = chat.load_chat_dataset(chat.DEFAULT_DATASET_PATH)[0]
    store = chat.build_baseline_replay_store()
    store.put(
        "llm.turn_step",
        {
            "kind": "chat",
            "turn": 1,
            "user": case.turns[0].user,
            "tool_results": 0,
        },
        {"tool_calls": [{"name": "search_repos", "args": {"q": "unknown"}, "id": "x"}]},
    )
    result = await chat.evaluate_case(
        case,
        mode="replay",
        engine="legacy",
        settings=Settings.model_construct(),
        replay_store=store,
    )
    assert not result.assertion.passed
    assert result.error and "ReplayMissError:backend.search_repos" in result.error


def test_percentiles_and_sample_filtering() -> None:
    values = [40, 10, 20, 30]
    assert load.percentile([], 0.95) == 0
    assert load.percentile([42], 0.50) == 42
    assert load.percentile(values, 0) == 10
    assert load.percentile(values, 1) == 40
    assert load.percentile(values, 0.50) == 25
    assert load.percentile(values, 0.95) == pytest.approx(38.5)
    assert load.distribution([0, *values])["count"] == 4
    assert load.distribution([])["p95"] == 0
    with pytest.raises(ValueError):
        load.percentile(values, 1.1)


@pytest.mark.parametrize("behavior", ["429", "silent_degrade"])
async def test_mock_stream_metrics(behavior: Literal["429", "silent_degrade"]) -> None:
    results = await load.run_stage(
        "test",
        3,
        3,
        load.load_prompt_cases(chat.DEFAULT_DATASET_PATH),
        base_url="http://offline.test",
        user_base=1,
        read_timeout=1,
        transport=load.MockChatSseTransport(
            ttft_ms=2, stream_ms=2, upstream_concurrency_limit=2, over_limit_behavior=behavior
        ),
    )
    stage = load.summarize_stage("test", 3, results)
    assert stage["valid"] == stage["ttft"]["count"] == stage["total"]["count"] == 2
    for result in results:
        if result.rate_limited_429:
            assert result.error == "HTTP 429 rate_limited"
        if result.ok and not result.degraded:
            assert result.events == ["meta", "status", "tool", "repos", "delta", "delta", "done"]
            assert 0 < result.first_event_ms <= result.ttft_ms <= result.total_ms
    assert stage["rateLimit429Count"] == int(behavior == "429")
    assert stage["errorRate"] == (0.3333 if behavior == "429" else 0)
    assert stage["silentDegradedRate"] == (0 if behavior == "429" else 0.3333)
    assert stage["degradedCount"] == int(behavior == "silent_degrade")


def test_reject_malformed_assertions() -> None:
    with pytest.raises(ValueError, match="target_turn"):
        chat.CaseAssertions.from_dict({"target_turn": 0}, total_turns=2)
    with pytest.raises(ValueError, match="must_contain_all"):
        chat.CaseAssertions.from_dict({"must_contain_all": "abc"}, total_turns=2)
    with pytest.raises(ValueError, match="boolean"):
        chat.CaseAssertions.from_dict({"expect_recovery": "false"}, total_turns=2)


def test_explicit_degradation_and_error_are_not_silent() -> None:
    result = load.ChatLoadResult(
        "mock", "case", 1, "turn", status=200, done_received=True, answer_text="ok"
    )
    assert not load.is_silent_degradation(result)
    result.done_received = False
    assert load.is_silent_degradation(result)
    result.explicit_degraded = True
    assert not load.is_silent_degradation(result)
    result.explicit_degraded = False
    result.error = "upstream_error"
    assert not load.is_silent_degradation(result)
