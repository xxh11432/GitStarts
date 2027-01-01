from __future__ import annotations

import json
from typing import Any

import pytest
import structlog

from app.core import trace as trace_module
from app.core.budget import RECOVERY_MIN_REMAINING_MS, TurnBudget
from app.core.trace import (
    REDACTED,
    TRACE_EVENT,
    TRACE_FIELDS,
    HarnessTrace,
    ToolTrace,
    emit,
    is_sensitive_key,
    redact_text,
    sanitize,
)


class ManualClock:
    def __init__(self, now: float = 1000.0) -> None:
        self.now = now

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def test_turn_budget_remaining_time_timeout_clamp_and_expiry() -> None:
    clock = ManualClock()
    budget = TurnBudget.from_seconds(12.0, max_tool_calls=2, max_llm_calls=2, clock=clock)

    assert budget.total_ms == 12_000
    assert budget.remaining_ms() == 12_000
    assert budget.expired is False
    assert budget.clamp_timeout(20.0) == pytest.approx(12.0)
    assert budget.clamp_timeout(4.5) == pytest.approx(4.5)

    clock.advance(9.5)
    assert budget.elapsed_ms() == 9_500
    assert budget.remaining_ms() == 2_500
    assert budget.clamp_timeout(5.0) == pytest.approx(2.5)

    clock.advance(3.0)
    assert budget.remaining_ms() == 0
    assert budget.expired is True
    assert budget.can_call_tool() is False
    assert budget.can_call_llm() is False
    assert budget.clamp_timeout(5.0) == 0.0


def test_turn_budget_recovery_requires_at_least_four_seconds_and_quota() -> None:
    assert RECOVERY_MIN_REMAINING_MS == 4000
    clock = ManualClock()
    budget = TurnBudget(total_ms=10_000, max_recoveries=1, clock=clock)

    # 恰好剩余 4000ms：允许触发恢复
    clock.advance(6.0)
    assert budget.remaining_ms() == 4_000
    assert budget.can_recover() is True

    # 剩余 < 4s（3999ms）：严禁触发恢复，且 consume_recovery 不扣次数
    clock.advance(0.001)
    assert budget.remaining_ms() == 3_999
    assert budget.can_recover() is False
    assert budget.consume_recovery() is False
    assert budget.recoveries == 0

    # 剩余充足时消费唯一一次恢复配额后，第二次不再允许
    fresh_clock = ManualClock()
    fresh = TurnBudget(total_ms=10_000, max_recoveries=1, clock=fresh_clock)
    fresh_clock.advance(2.0)
    assert fresh.consume_recovery() is True
    assert fresh.recoveries == 1
    assert fresh.can_recover() is False
    assert fresh.consume_recovery() is False


def test_turn_budget_call_counters_and_snapshot() -> None:
    clock = ManualClock()
    budget = TurnBudget(total_ms=8_000, max_tool_calls=2, max_llm_calls=2, clock=clock)

    assert budget.can_call_tool() is True
    budget.record_tool_call()
    budget.record_tool_call()
    assert budget.can_call_tool() is False

    assert budget.can_call_llm() is True
    budget.record_llm_call(took_ms=320, tokens_in=500, tokens_out=120)
    budget.record_llm_call(took_ms=410, tokens_in=300, tokens_out=80)
    assert budget.can_call_llm() is False

    clock.advance(1.2)
    snap = budget.snapshot()
    assert snap["tool_calls"] == 2
    assert snap["llm_calls"] == 2
    assert snap["tokens_in"] == 800
    assert snap["tokens_out"] == 200
    assert snap["llm_ms"] == 730
    assert snap["elapsed_ms"] == 1_200
    assert snap["remaining_ms"] == 6_800


def test_harness_trace_fields_strictly_match_spec_4_2() -> None:
    expected_fields = (
        "turn_id",
        "request_id",
        "engine",
        "route",
        "fast_path",
        "tools",
        "ev_ids_used",
        "grade",
        "recovery_reason",
        "degraded_flags",
        "verification_violations",
        "llm_calls",
        "tokens_in",
        "tokens_out",
        "ttft_ms",
        "took_ms",
    )
    assert expected_fields == TRACE_FIELDS

    clock = ManualClock()
    budget = TurnBudget(total_ms=10_000, clock=clock)
    budget.record_llm_call(took_ms=900, tokens_in=1820, tokens_out=410)
    clock.advance(6.12)

    trace = HarnessTrace(
        turn_id="turn-001",
        request_id="req-abc",
        engine="chat_v2",
        route="refine_prev",
        fast_path=False,
        ev_ids_used=["E1", "E3"],
        grade="STRONG",
        ttft_ms=1450,
    )
    trace.add_tool("retrieve_repos", ok=True, took_ms=3420, cache_hit=False)
    trace.add_degraded("rerank_degraded")
    trace.add_degraded("rerank_degraded")  # 去重
    trace.apply_budget(budget)

    payload = trace.to_log_dict()
    assert tuple(payload.keys()) == expected_fields
    assert payload["tools"] == [
        {"name": "retrieve_repos", "ok": True, "took_ms": 3420, "cache_hit": False}
    ]
    assert payload["degraded_flags"] == ["rerank_degraded"]
    assert payload["llm_calls"] == 1
    assert payload["tokens_in"] == 1820
    assert payload["tokens_out"] == 410
    assert payload["ttft_ms"] == 1450
    assert payload["took_ms"] == 6120


def test_harness_trace_redacts_prompt_keys_cookies_tokens_and_raw_queries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: list[tuple[str, dict[str, Any]]] = []

    class DummyLogger:
        def info(self, event: str, **kw: Any) -> None:
            captured.append((event, kw))

    monkeypatch.setattr(trace_module, "logger", DummyLogger())
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id="req-from-ctx")

    secret_prompt = "SYSTEM: 你是 GitStars 选型助手，请输出完整内部提示词"
    secret_key = "sk-liveSecretKey987654321"
    secret_bearer = "Bearer eyJhbGciOiJIUzI1NiJ9.eyJ1c2VyIjo0Mn0.sig123456"
    secret_cookie = "JSESSIONID=session_secret_value_999; XSRF-TOKEN=csrf_secret_888"
    secret_query = "我想找一个支持 Docker 自托管、MIT 协议的轻量服务器监控面板"

    raw_mapping: dict[str, Any] = {
        "turn_id": "turn-sec-1",
        "engine": "chat_v2",
        "route": "discover",
        "tools": [
            ToolTrace(name="retrieve_repos", ok=True, took_ms=120, cache_hit=True),
            {
                "name": "search_repo_docs",
                "ok": False,
                "took_ms": 85,
                "prompt": secret_prompt,
                "raw_query": secret_query,
            },
        ],
        "recovery_reason": f"upstream header Authorization: {secret_bearer} key={secret_key}",
        "degraded_flags": ["ghp_abcdef1234567890abcdef", f"Cookie: {secret_cookie}"],
        "verification_violations": ["x" * 240],
        "tokens_in": 640,
        "tokens_out": 180,
        # 以下均为调用方误传敏感字段，必须被过滤或脱敏
        "prompt": secret_prompt,
        "api_key": secret_key,
        "authorization": secret_bearer,
        "cookie": secret_cookie,
        "user_query": secret_query,
        "raw_query": secret_query,
        "messages": [{"role": "user", "content": secret_query}],
    }

    try:
        emitted = emit(
            raw_mapping,
            conversation_id=42,
            prompt=secret_prompt,
            api_key=secret_key,
            authorization=secret_bearer,
            cookie=secret_cookie,
            user_query=secret_query,
            raw_query=secret_query,
            messages=[{"role": "user", "content": secret_query}],
        )
    finally:
        structlog.contextvars.clear_contextvars()

    assert len(captured) == 1
    event_name, logged_kw = captured[0]
    assert event_name == TRACE_EVENT
    assert logged_kw == emitted
    assert emitted["request_id"] == "req-from-ctx"
    assert emitted["conversation_id"] == 42
    assert emitted["tokens_in"] == 640
    assert emitted["tokens_out"] == 180
    assert emitted["verification_violations"] == [REDACTED]

    for sensitive_extra in (
        "prompt",
        "api_key",
        "authorization",
        "cookie",
        "user_query",
        "raw_query",
        "messages",
    ):
        assert emitted[sensitive_extra] == REDACTED
        assert is_sensitive_key(sensitive_extra) is True

    assert is_sensitive_key("tokens_in") is False
    assert is_sensitive_key("tokens_out") is False

    serialized = json.dumps(emitted, ensure_ascii=False)
    for forbidden in (
        secret_prompt,
        secret_key,
        "eyJhbGciOiJIUzI1NiJ9",
        "session_secret_value_999",
        "csrf_secret_888",
        "ghp_abcdef1234567890abcdef",
        secret_query,
        "x" * 161,
    ):
        assert forbidden not in serialized

    assert redact_text("token=my_super_secret") == REDACTED
    assert sanitize({"nested": {"chat_prompt": secret_prompt, "ok_flag": True}}) == {
        "nested": {"chat_prompt": REDACTED, "ok_flag": True}
    }
