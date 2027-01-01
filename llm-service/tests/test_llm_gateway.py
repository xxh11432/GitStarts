from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx
import pytest

from app.clients.llm import LlmNotConfiguredError
from app.core.budget import TurnBudget
from app.core.config import Settings
from app.services.llm_gateway import (
    LlmBudgetExhaustedError,
    LlmGateway,
    LlmGatewayError,
    LlmRateLimitError,
    LlmTimeoutError,
    extract_token_usage,
    get_llm_gateway,
    is_rate_limit_error,
    reset_llm_gateway,
    resolve_model_config,
)


def _settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {
        "environment": "test",
        "llm_base_url": "https://llm.primary.test/v1",
        "llm_api_key": "primary-test-key",
        "llm_chat_model": "deepseek-v4-flash",
        "llm_max_concurrency": 2,
        "llm_fast_model": "",
        "llm_fast_base_url": "",
        "llm_fast_api_key": "",
        "llm_timeout_seconds": 15.0,
    }
    base.update(overrides)
    return Settings(**base)


@pytest.fixture(autouse=True)
async def _cleanup_singleton() -> AsyncIterator[None]:
    reset_llm_gateway()
    yield
    reset_llm_gateway()


class FakeOpenAIRateLimitError(Exception):
    """模拟类名含 RateLimit 的供应商限流异常。"""


@dataclass
class FakeMessage:
    content: str
    usage_metadata: dict[str, int] | None = None


async def test_concurrency_three_requests_caps_in_flight_at_two() -> None:
    gateway = LlmGateway(_settings(llm_max_concurrency=2))
    in_flight = 0
    max_in_flight = 0
    gate = asyncio.Event()

    async def worker(idx: int) -> str:
        nonlocal in_flight, max_in_flight
        in_flight += 1
        max_in_flight = max(max_in_flight, in_flight)
        try:
            if idx < 2 and max_in_flight == 2:
                gate.set()
            await asyncio.sleep(0.03)
            return f"ok-{idx}"
        finally:
            in_flight -= 1

    results = await asyncio.gather(
        *(gateway.call(lambda i=idx: worker(i), role="chat") for idx in range(3))
    )

    assert gate.is_set()
    assert max_in_flight <= 2
    assert max_in_flight == 2
    assert gateway.peak_in_flight == 2
    assert gateway.in_flight == 0
    assert [item.ok for item in results] == [True, True, True]
    assert [item.degraded for item in results] == [False, False, False]
    assert [item.value for item in results] == ["ok-0", "ok-1", "ok-2"]


def test_gateway_rebinds_semaphore_across_event_loops() -> None:
    gateway = LlmGateway(_settings(llm_max_concurrency=2))

    async def burst() -> list[Any]:
        async def job(idx: int) -> int:
            await asyncio.sleep(0.01)
            return idx

        results = await asyncio.gather(*(gateway.call(lambda i=i: job(i)) for i in range(3)))
        return [item.value for item in results]

    for _ in range(2):
        loop = asyncio.new_event_loop()
        try:
            values = loop.run_until_complete(burst())
            assert values == [0, 1, 2]
            assert gateway.peak_in_flight <= 2
        finally:
            loop.close()


async def test_rate_limit_429_exponential_backoff_then_succeeds() -> None:
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    gateway = LlmGateway(
        _settings(),
        max_retries=3,
        base_backoff_s=0.5,
        max_backoff_s=4.0,
        jitter_ratio=0.2,
        sleep=fake_sleep,
        random_fn=lambda: 0.5,
    )
    budget = TurnBudget(total_ms=15_000)
    calls = 0

    async def flaky_call() -> FakeMessage:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise FakeOpenAIRateLimitError("429 Too Many Requests")
        if calls == 2:
            req = httpx.Request("POST", "https://llm.primary.test/v1/chat/completions")
            resp = httpx.Response(429, request=req)
            raise httpx.HTTPStatusError("rate limited", request=req, response=resp)
        return FakeMessage(
            content="structured answer",
            usage_metadata={"input_tokens": 210, "output_tokens": 55},
        )

    result = await gateway.call(flaky_call, role="fast", budget=budget)

    assert result.ok is True
    assert result.degraded is False
    assert result.degraded_reason is None
    assert result.attempts == 3
    assert result.retries == 2
    assert len(sleeps) == 2
    assert sleeps[0] == pytest.approx(0.55)
    assert sleeps[1] == pytest.approx(1.10)
    assert sleeps[0] < sleeps[1]
    assert result.tokens_in == 210
    assert result.tokens_out == 55
    assert result.unwrap().content == "structured answer"
    assert budget.llm_calls == 1
    assert budget.tokens_in == 210
    assert budget.tokens_out == 55


async def test_rate_limit_exhausted_returns_and_raises_explicit_degraded() -> None:
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    gateway = LlmGateway(
        _settings(),
        max_retries=2,
        base_backoff_s=0.2,
        max_backoff_s=1.0,
        jitter_ratio=0.0,
        sleep=fake_sleep,
    )

    async def always_429() -> str:
        raise FakeOpenAIRateLimitError("upstream 429 for key sk-secret123456789")

    result = await gateway.call(always_429, role="chat")

    assert result.ok is False
    assert result.degraded is True
    assert result.degraded_reason == "rate_limited"
    assert result.value is None
    assert result.value != ""
    assert result.attempts == 3
    assert result.retries == 2
    assert sleeps == [0.2, 0.4]
    assert result.error_type == "FakeOpenAIRateLimitError"
    assert result.error_message is not None
    assert "sk-secret123456789" not in result.error_message
    assert "[REDACTED]" in result.error_message

    with pytest.raises(LlmRateLimitError) as exc_info:
        result.unwrap()
    assert exc_info.value.degraded is True
    assert exc_info.value.degraded_reason == "rate_limited"

    with pytest.raises(LlmRateLimitError) as direct_exc:
        await gateway.call_or_raise(always_429, role="chat")
    assert direct_exc.value.degraded is True
    assert direct_exc.value.attempts == 3


async def test_non_rate_limit_error_and_timeout_do_not_spin_retries() -> None:
    sleeps: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    gateway = LlmGateway(_settings(), max_retries=2, sleep=fake_sleep)

    req = httpx.Request("POST", "https://llm.primary.test/v1/chat/completions")
    resp_500 = httpx.Response(500, request=req)
    err_500 = httpx.HTTPStatusError("server error", request=req, response=resp_500)
    assert is_rate_limit_error(err_500) is False

    async def fail_500() -> str:
        raise err_500

    res_500 = await gateway.call(fail_500)
    assert res_500.ok is False
    assert res_500.degraded is True
    assert res_500.degraded_reason == "llm_error"
    assert res_500.attempts == 1
    assert sleeps == []

    async def hang() -> str:
        await asyncio.sleep(0.5)
        return "never"

    res_timeout = await gateway.call(hang, timeout_s=0.02)
    assert res_timeout.ok is False
    assert res_timeout.degraded is True
    assert res_timeout.degraded_reason == "timeout"
    assert res_timeout.value is None
    with pytest.raises(LlmTimeoutError):
        res_timeout.unwrap()


async def test_budget_exhausted_short_circuits_without_invoking_model() -> None:
    gateway = LlmGateway(_settings())
    budget = TurnBudget(total_ms=5_000, max_llm_calls=1)
    budget.record_llm_call(took_ms=100, tokens_in=10, tokens_out=5)

    called = 0

    async def should_not_run() -> str:
        nonlocal called
        called += 1
        return "unexpected"

    result = await gateway.call(should_not_run, budget=budget)
    assert called == 0
    assert result.ok is False
    assert result.degraded is True
    assert result.degraded_reason == "budget_exhausted"
    assert result.attempts == 0

    with pytest.raises(LlmBudgetExhaustedError) as exc_info:
        await gateway.call(should_not_run, budget=budget, raise_on_error=True)
    assert isinstance(exc_info.value, LlmGatewayError)
    assert exc_info.value.degraded is True


def test_dual_model_config_fallback_and_isolation() -> None:
    default_settings = _settings()
    chat_cfg = resolve_model_config(default_settings, "chat")
    fast_fallback = resolve_model_config(default_settings, "fast")

    assert chat_cfg.model == "deepseek-v4-flash"
    assert fast_fallback.model == "deepseek-v4-flash"
    assert fast_fallback.base_url == "https://llm.primary.test/v1"
    assert fast_fallback.api_key == "primary-test-key"
    assert fast_fallback.used_fallback is True
    assert "primary-test-key" not in repr(fast_fallback)

    isolated = _settings(
        llm_fast_model="qwen-turbo-fast",
        llm_fast_base_url="https://llm.fast.test/v1",
        llm_fast_api_key="",
    )
    fast_cfg = resolve_model_config(isolated, "fast")
    assert fast_cfg.model == "qwen-turbo-fast"
    assert fast_cfg.base_url == "https://llm.fast.test/v1"
    assert fast_cfg.api_key == "primary-test-key"
    assert fast_cfg.used_fallback is False

    unconfigured = LlmGateway(_settings(llm_api_key="", llm_fast_api_key=""))
    with pytest.raises(LlmNotConfiguredError):
        unconfigured.build_chat_model("chat")
    with pytest.raises(LlmNotConfiguredError):
        unconfigured.get_model("fast")

    configured = LlmGateway(isolated)
    fast_model = configured.get_model("fast")
    assert fast_model is configured.get_model("fast")
    assert fast_model.model_name == "qwen-turbo-fast"
    assert fast_model.max_retries == 0


def test_extract_token_usage_variants_and_singleton() -> None:
    assert extract_token_usage(
        {"raw": FakeMessage("hi", {"input_tokens": 80, "output_tokens": 20})}
    ) == (80, 20)
    assert extract_token_usage({"usage": {"prompt_tokens": 33, "completion_tokens": 11}}) == (
        33,
        11,
    )
    assert extract_token_usage("plain string") == (0, 0)

    g1 = get_llm_gateway(_settings(llm_max_concurrency=2))
    g2 = get_llm_gateway(_settings(llm_max_concurrency=2))
    g3 = get_llm_gateway(_settings(llm_max_concurrency=3))
    assert g1 is g2
    assert g3 is not g1
    assert g3.max_concurrency == 3
