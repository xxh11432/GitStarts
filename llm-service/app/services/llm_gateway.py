"""LlmGateway：进程内全局模型并发闸门、429 指数退避重试、快慢模型分层与显式降级。

Runtime Harness ① 契约与资源护栏层：
- 进程内 `asyncio.Semaphore(LLM_MAX_CONCURRENCY)`（默认 2），按当前 running event loop
  懒绑定，避免跨 loop（如测试或离线脚本）触发 `Semaphore` loop 绑定错误。
- 识别 OpenAI / LangChain / httpx 风格的 429 与 `*RateLimit*` 异常，做有界指数退避 +
  正向抖动重试；重试耗尽、超时、预算耗尽或其它异常均返回结构化 `LlmCallResult`（或按需抛出
  携带 `degraded=True` 的 `LlmGatewayError`），绝不静默返回空字符串吞掉错误。
- 预留 `chat` / `fast` 双角色模型构建与缓存：`LLM_FAST_MODEL` / `LLM_FAST_BASE_URL` /
  `LLM_FAST_API_KEY` 留空时逐项回落到主 `LLM_*` 配置。
- 自动采集每次调用的耗时与 usage metadata token，并可选记入 `TurnBudget`。
"""

from __future__ import annotations

import asyncio
import inspect
import random
import threading
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

import structlog

from app.clients.llm import LlmNotConfiguredError
from app.core.budget import TurnBudget
from app.core.config import Settings, get_settings
from app.core.trace import redact_text

if TYPE_CHECKING:
    from langchain_openai import ChatOpenAI

logger = structlog.get_logger("llm_gateway")

ModelRole = Literal["chat", "fast"]
DegradedReason = Literal["rate_limited", "timeout", "budget_exhausted", "llm_error"]

DEFAULT_MAX_CONCURRENCY = 2
DEFAULT_MAX_RETRIES = 2
DEFAULT_BASE_BACKOFF_S = 0.5
DEFAULT_MAX_BACKOFF_S = 4.0
DEFAULT_JITTER_RATIO = 0.25


@dataclass(frozen=True)
class ModelConfig:
    """解析后的角色模型连接参数（api_key 禁止进入 repr 与日志）。"""

    role: ModelRole
    model: str
    base_url: str
    api_key: str = field(repr=False)
    used_fallback: bool = False


def resolve_model_config(settings: Settings, role: ModelRole = "chat") -> ModelConfig:
    """按 `chat` / `fast` 角色解析模型配置，`fast` 留空字段逐项回落主 `LLM_*`。"""
    if role == "chat":
        return ModelConfig(
            role="chat",
            model=settings.llm_chat_model.strip(),
            base_url=settings.llm_base_url.strip(),
            api_key=settings.llm_api_key.strip(),
            used_fallback=False,
        )
    if role == "fast":
        fast_model = settings.llm_fast_model.strip()
        fast_base_url = settings.llm_fast_base_url.strip()
        fast_api_key = settings.llm_fast_api_key.strip()
        return ModelConfig(
            role="fast",
            model=fast_model or settings.llm_chat_model.strip(),
            base_url=fast_base_url or settings.llm_base_url.strip(),
            api_key=fast_api_key or settings.llm_api_key.strip(),
            used_fallback=not bool(fast_model),
        )
    raise ValueError(f"Unsupported LLM role: {role!r}")


def build_chat_model(
    settings: Settings,
    *,
    role: ModelRole = "chat",
    max_tokens: int | None = None,
    temperature: float = 0.2,
    timeout_s: float | None = None,
) -> ChatOpenAI:
    """按角色构建 `ChatOpenAI`（`max_retries=0`，重试统一由 `LlmGateway` 托管）。"""
    from langchain_openai import ChatOpenAI

    cfg = resolve_model_config(settings, role)
    if not cfg.api_key:
        raise LlmNotConfiguredError("LLM_API_KEY 未配置")

    extra_body: dict[str, object] = {}
    if settings.llm_thinking_mode in ("enabled", "disabled"):
        extra_body["thinking"] = {"type": settings.llm_thinking_mode}

    return ChatOpenAI(
        model=cfg.model,
        api_key=cfg.api_key,
        base_url=cfg.base_url,
        temperature=temperature,
        max_tokens=max_tokens or settings.llm_max_tokens,
        timeout=timeout_s if timeout_s is not None else settings.llm_timeout_seconds,
        max_retries=0,
        extra_body=extra_body or None,
    )


class LlmGatewayError(RuntimeError):
    """模型网关调用失败：显式携带 `degraded=True` 与结构化元数据。"""

    def __init__(
        self,
        message: str,
        *,
        role: ModelRole = "chat",
        model: str = "",
        degraded: bool = True,
        degraded_reason: DegradedReason = "llm_error",
        error_type: str | None = None,
        attempts: int = 1,
        retries: int = 0,
        took_ms: int = 0,
    ) -> None:
        super().__init__(message)
        self.role: ModelRole = role
        self.model = model
        self.degraded = degraded
        self.degraded_reason: DegradedReason = degraded_reason
        self.error_type = error_type or type(self).__name__
        self.attempts = attempts
        self.retries = retries
        self.took_ms = took_ms

    def to_result(self) -> LlmCallResult:
        return LlmCallResult(
            value=None,
            role=self.role,
            model=self.model,
            ok=False,
            degraded=self.degraded,
            degraded_reason=self.degraded_reason,
            error_type=self.error_type,
            error_message=str(self),
            attempts=self.attempts,
            retries=self.retries,
            took_ms=self.took_ms,
        )


class LlmRateLimitError(LlmGatewayError):
    """429 / RateLimit 重试耗尽。"""

    def __init__(self, message: str, **kwargs: Any) -> None:
        kwargs.setdefault("degraded_reason", "rate_limited")
        super().__init__(message, **kwargs)


class LlmTimeoutError(LlmGatewayError):
    """模型调用或排队超时。"""

    def __init__(self, message: str, **kwargs: Any) -> None:
        kwargs.setdefault("degraded_reason", "timeout")
        super().__init__(message, **kwargs)


class LlmBudgetExhaustedError(LlmGatewayError):
    """单轮 `TurnBudget` 时间或模型调用次数已耗尽。"""

    def __init__(self, message: str, **kwargs: Any) -> None:
        kwargs.setdefault("degraded_reason", "budget_exhausted")
        super().__init__(message, **kwargs)


@dataclass(frozen=True)
class LlmCallResult:
    """结构化网关调用结果：失败时 `ok=False, degraded=True, value=None`，绝不返回空串假成功。"""

    value: Any = None
    role: ModelRole = "chat"
    model: str = ""
    ok: bool = True
    degraded: bool = False
    degraded_reason: DegradedReason | None = None
    error_type: str | None = None
    error_message: str | None = None
    attempts: int = 1
    retries: int = 0
    took_ms: int = 0
    tokens_in: int = 0
    tokens_out: int = 0

    def to_error(self) -> LlmGatewayError:
        reason: DegradedReason = self.degraded_reason or "llm_error"
        message = self.error_message or f"LLM call degraded ({reason})"
        cls_map: dict[DegradedReason, type[LlmGatewayError]] = {
            "rate_limited": LlmRateLimitError,
            "timeout": LlmTimeoutError,
            "budget_exhausted": LlmBudgetExhaustedError,
            "llm_error": LlmGatewayError,
        }
        err_cls = cls_map.get(reason, LlmGatewayError)
        return err_cls(
            message,
            role=self.role,
            model=self.model,
            degraded=True,
            degraded_reason=reason,
            error_type=self.error_type,
            attempts=self.attempts,
            retries=self.retries,
            took_ms=self.took_ms,
        )

    def unwrap(self) -> Any:
        """成功时返回原始 `value`，失败时抛出携带 `degraded=True` 的 `LlmGatewayError`。"""
        if not self.ok:
            raise self.to_error()
        return self.value


def is_rate_limit_error(exc: BaseException) -> bool:
    """识别 OpenAI / LangChain / httpx / 自定义异常中的 HTTP 429 与 `*RateLimit*`。"""
    current: BaseException | None = exc
    seen: set[int] = set()
    for _ in range(5):
        if current is None or id(current) in seen:
            break
        seen.add(id(current))
        if any("ratelimit" in cls.__name__.lower() for cls in type(current).__mro__):
            return True
        for attr in ("status_code", "status", "code"):
            code = getattr(current, attr, None)
            if code in (429, "429"):
                return True
        response = getattr(current, "response", None)
        if response is not None and getattr(response, "status_code", None) in (429, "429"):
            return True
        current = current.__cause__ or current.__context__
    return False


def extract_token_usage(result: Any) -> tuple[int, int]:
    """从 AIMessage / ChatCompletion / structured_output raw 字典提取 `(tokens_in, tokens_out)`。"""
    return _extract_usage_inner(result, depth=0)


def _extract_usage_inner(result: Any, *, depth: int) -> tuple[int, int]:
    if result is None or depth > 2:
        return (0, 0)

    for attr in ("usage_metadata", "usage"):
        candidate = getattr(result, attr, None)
        parsed = _parse_usage_pair(candidate)
        if parsed is not None:
            return parsed

    for meta_attr in ("response_metadata", "llm_output"):
        meta = getattr(result, meta_attr, None)
        if isinstance(meta, Mapping):
            for key in ("token_usage", "usage", "usage_metadata"):
                parsed = _parse_usage_pair(meta.get(key))
                if parsed is not None:
                    return parsed

    if isinstance(result, Mapping):
        for key in ("usage_metadata", "token_usage", "usage"):
            parsed = _parse_usage_pair(result.get(key))
            if parsed is not None:
                return parsed
        raw = result.get("raw")
        if raw is not None and raw is not result:
            return _extract_usage_inner(raw, depth=depth + 1)

    return (0, 0)


def _usage_field(usage: Any, primary: str, fallback: str) -> Any:
    if isinstance(usage, Mapping):
        value = usage.get(primary)
        return usage.get(fallback) if value is None else value
    value = getattr(usage, primary, None)
    return getattr(usage, fallback, None) if value is None else value


def _parse_usage_pair(usage: Any) -> tuple[int, int] | None:
    if usage is None:
        return None
    in_val = _usage_field(usage, "input_tokens", "prompt_tokens")
    out_val = _usage_field(usage, "output_tokens", "completion_tokens")

    has_in = isinstance(in_val, (int, float)) and not isinstance(in_val, bool)
    has_out = isinstance(out_val, (int, float)) and not isinstance(out_val, bool)
    if not has_in and not has_out:
        return None
    return (
        max(0, int(in_val)) if has_in else 0,
        max(0, int(out_val)) if has_out else 0,
    )


def _extract_retry_after(exc: BaseException) -> float | None:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None) or getattr(exc, "headers", None)
    if not isinstance(headers, Mapping):
        return None
    raw = headers.get("retry-after") or headers.get("Retry-After")
    if raw is None:
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


async def _run_with_timeout(coro: Awaitable[Any], timeout_s: float | None) -> Any:
    if timeout_s is None:
        return await coro
    if hasattr(asyncio, "timeout"):
        async with asyncio.timeout(timeout_s):
            return await coro
    return await asyncio.wait_for(coro, timeout=timeout_s)


def _close_if_coroutine(target: Any) -> None:
    if inspect.iscoroutine(target):
        target.close()


class LlmGateway:
    """进程内模型调用网关：并发闸门 + 429 指数退避 + `chat`/`fast` 路由 + `TurnBudget` 记账。"""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        max_concurrency: int | None = None,
        default_timeout_s: float | None = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        base_backoff_s: float = DEFAULT_BASE_BACKOFF_S,
        max_backoff_s: float = DEFAULT_MAX_BACKOFF_S,
        jitter_ratio: float = DEFAULT_JITTER_RATIO,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        random_fn: Callable[[], float] = random.random,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        resolved_concurrency = (
            max_concurrency
            if max_concurrency is not None
            else (settings.llm_max_concurrency if settings is not None else DEFAULT_MAX_CONCURRENCY)
        )
        if resolved_concurrency < 1:
            raise ValueError("LlmGateway.max_concurrency must be >= 1")
        if max_retries < 0:
            raise ValueError("LlmGateway.max_retries must be >= 0")
        if base_backoff_s < 0 or max_backoff_s < 0:
            raise ValueError("LlmGateway backoff seconds must be >= 0")

        self._settings = settings
        self._max_concurrency = int(resolved_concurrency)
        self._default_timeout_s = (
            default_timeout_s
            if default_timeout_s is not None
            else (settings.llm_timeout_seconds if settings is not None else None)
        )
        self._max_retries = int(max_retries)
        self._base_backoff_s = float(base_backoff_s)
        self._max_backoff_s = float(max_backoff_s)
        self._jitter_ratio = max(0.0, float(jitter_ratio))
        self._sleep = sleep
        self._random_fn = random_fn
        self._clock = clock

        self._lock = threading.Lock()
        self._semaphore: asyncio.Semaphore | None = None
        self._semaphore_loop: asyncio.AbstractEventLoop | None = None
        self._models: dict[tuple[ModelRole, int | None, float], ChatOpenAI] = {}
        self._models_loop: asyncio.AbstractEventLoop | None = None
        self._in_flight = 0
        self._peak_in_flight = 0

    @property
    def max_concurrency(self) -> int:
        return self._max_concurrency

    @property
    def in_flight(self) -> int:
        return self._in_flight

    @property
    def peak_in_flight(self) -> int:
        return self._peak_in_flight

    # ---- loop-aware semaphore & model routing -----------------------------

    def _get_semaphore(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        with self._lock:
            if self._semaphore is None or self._semaphore_loop is not loop:
                self._semaphore = asyncio.Semaphore(self._max_concurrency)
                self._semaphore_loop = loop
                self._models.clear()
                self._models_loop = loop
            return self._semaphore

    def _active_settings(self) -> Settings:
        if self._settings is None:
            self._settings = get_settings()
        return self._settings

    def _update_settings(self, settings: Settings) -> None:
        with self._lock:
            if self._settings != settings:
                self._settings = settings
                self._models.clear()

    def resolve_model_config(self, role: ModelRole = "chat") -> ModelConfig:
        return resolve_model_config(self._active_settings(), role)

    def build_chat_model(
        self,
        role: ModelRole = "chat",
        *,
        max_tokens: int | None = None,
        temperature: float = 0.2,
        timeout_s: float | None = None,
    ) -> ChatOpenAI:
        return build_chat_model(
            self._active_settings(),
            role=role,
            max_tokens=max_tokens,
            temperature=temperature,
            timeout_s=timeout_s,
        )

    def get_model(
        self,
        role: ModelRole = "chat",
        *,
        max_tokens: int | None = None,
        temperature: float = 0.2,
    ) -> ChatOpenAI:
        """获取按角色与当前 event loop 缓存的 `ChatOpenAI` 实例。"""
        try:
            loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
        except RuntimeError:
            loop = None

        cache_key = (role, max_tokens, temperature)
        with self._lock:
            if loop is not None and self._models_loop is not loop:
                self._models.clear()
                self._models_loop = loop
            cached = self._models.get(cache_key)
            if cached is not None:
                return cached

        built = self.build_chat_model(role, max_tokens=max_tokens, temperature=temperature)
        with self._lock:
            if loop is not None and self._models_loop is None:
                self._models_loop = loop
            self._models[cache_key] = built
        return built

    def _model_name_for(self, role: ModelRole) -> str:
        if role not in ("chat", "fast"):
            raise ValueError(f"Unsupported LLM role: {role!r}")
        if self._settings is None:
            return ""
        return resolve_model_config(self._settings, role).model

    # ---- execution & retry ------------------------------------------------

    def _compute_backoff(self, attempt: int, exc: BaseException) -> float:
        raw = min(self._max_backoff_s, self._base_backoff_s * (2**attempt))
        jitter = raw * self._jitter_ratio * max(0.0, min(1.0, float(self._random_fn())))
        delay = min(self._max_backoff_s, raw + jitter)
        retry_after = _extract_retry_after(exc)
        if retry_after is not None:
            delay = min(self._max_backoff_s, max(delay, retry_after))
        return delay

    def _enter_flight(self) -> None:
        with self._lock:
            self._in_flight += 1
            if self._in_flight > self._peak_in_flight:
                self._peak_in_flight = self._in_flight

    def _exit_flight(self) -> None:
        with self._lock:
            self._in_flight = max(0, self._in_flight - 1)

    async def call(
        self,
        fn_or_coro_factory: Callable[[], Any] | Awaitable[Any],
        *,
        role: ModelRole = "chat",
        timeout_s: float | None = None,
        budget: TurnBudget | None = None,
        max_retries: int | None = None,
        raise_on_error: bool = False,
    ) -> LlmCallResult:
        """在并发闸门内执行异步模型调用；失败时显式标记 `degraded=True`（或按需抛异常）。"""
        model_name = self._model_name_for(role)
        is_factory = callable(fn_or_coro_factory)
        if not is_factory and not inspect.isawaitable(fn_or_coro_factory):
            raise TypeError("fn_or_coro_factory must be a zero-arg callable or awaitable")

        retries_limit = self._max_retries if max_retries is None else max(0, int(max_retries))
        if not is_factory:
            # 单次 coroutine 对象不可重入，命中 429 时无法重放第二次
            retries_limit = 0

        if budget is not None and not budget.can_call_llm():
            _close_if_coroutine(fn_or_coro_factory)
            detail = "turn_budget_expired" if budget.expired else "turn_llm_call_limit_reached"
            return self._finalize_failure(
                role=role,
                model_name=model_name,
                degraded_reason="budget_exhausted",
                error_type="LlmBudgetExhaustedError",
                error_message=detail,
                attempts=0,
                took_ms=0,
                cause=None,
                raise_on_error=raise_on_error,
            )

        sem = self._get_semaphore()
        started_at = self._clock()
        attempts = 0
        degraded_reason: DegradedReason = "llm_error"
        last_exc: BaseException | None = None
        base_timeout = timeout_s if timeout_s is not None else self._default_timeout_s

        async def _acquire_and_invoke() -> Any:
            async with sem:
                self._enter_flight()
                try:
                    target = fn_or_coro_factory() if is_factory else fn_or_coro_factory
                    return await target if inspect.isawaitable(target) else target
                finally:
                    self._exit_flight()

        for attempt in range(retries_limit + 1):
            attempt_timeout = base_timeout
            if budget is not None:
                if budget.expired:
                    _close_if_coroutine(fn_or_coro_factory)
                    if attempts == 0:
                        degraded_reason = "budget_exhausted"
                    break
                attempt_timeout = budget.clamp_timeout(base_timeout)
                if attempt_timeout <= 0:
                    _close_if_coroutine(fn_or_coro_factory)
                    if attempts == 0:
                        degraded_reason = "budget_exhausted"
                    break
            elif attempt_timeout is not None and attempt_timeout <= 0:
                _close_if_coroutine(fn_or_coro_factory)
                degraded_reason = "timeout"
                break

            attempts += 1

            try:
                value = await _run_with_timeout(_acquire_and_invoke(), attempt_timeout)
            except LlmNotConfiguredError:
                raise
            except Exception as exc:
                last_exc = exc
                if isinstance(exc, TimeoutError) or type(exc).__name__ == "TimeoutError":
                    degraded_reason = "timeout"
                    break
                if is_rate_limit_error(exc):
                    degraded_reason = "rate_limited"
                    if attempt < retries_limit:
                        delay = self._compute_backoff(attempt, exc)
                        if budget is not None and budget.remaining_seconds() <= delay:
                            break
                        logger.warning(
                            "llm_rate_limited_retry",
                            role=role,
                            model=model_name,
                            attempt=attempt + 1,
                            max_retries=retries_limit,
                            backoff_ms=round(delay * 1000),
                            error_type=type(exc).__name__,
                        )
                        await self._sleep(delay)
                        continue
                    break
                degraded_reason = "llm_error"
                break

            took_ms = max(0, round((self._clock() - started_at) * 1000))
            tokens_in, tokens_out = extract_token_usage(value)
            if budget is not None:
                budget.record_llm_call(
                    took_ms=took_ms,
                    tokens_in=tokens_in,
                    tokens_out=tokens_out,
                )
            return LlmCallResult(
                value=value,
                role=role,
                model=model_name,
                ok=True,
                degraded=False,
                degraded_reason=None,
                attempts=attempts,
                retries=max(0, attempts - 1),
                took_ms=took_ms,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
            )

        took_ms = max(0, round((self._clock() - started_at) * 1000))
        if budget is not None and attempts > 0:
            budget.record_llm_call(took_ms=took_ms, tokens_in=0, tokens_out=0)

        error_type = type(last_exc).__name__ if last_exc is not None else "LlmGatewayError"
        raw_msg = str(last_exc).strip() if last_exc is not None else ""
        safe_msg = redact_text(raw_msg) if raw_msg else f"LLM call degraded ({degraded_reason})"
        return self._finalize_failure(
            role=role,
            model_name=model_name,
            degraded_reason=degraded_reason,
            error_type=error_type,
            error_message=safe_msg,
            attempts=attempts,
            took_ms=took_ms,
            cause=last_exc,
            raise_on_error=raise_on_error,
        )

    async def call_or_raise(
        self,
        fn_or_coro_factory: Callable[[], Any] | Awaitable[Any],
        *,
        role: ModelRole = "chat",
        timeout_s: float | None = None,
        budget: TurnBudget | None = None,
        max_retries: int | None = None,
    ) -> Any:
        """与 `call(..., raise_on_error=True)` 等价，成功直接返回值，失败抛 `LlmGatewayError`。"""
        result = await self.call(
            fn_or_coro_factory,
            role=role,
            timeout_s=timeout_s,
            budget=budget,
            max_retries=max_retries,
            raise_on_error=True,
        )
        return result.unwrap()

    def _finalize_failure(
        self,
        *,
        role: ModelRole,
        model_name: str,
        degraded_reason: DegradedReason,
        error_type: str,
        error_message: str,
        attempts: int,
        took_ms: int,
        cause: BaseException | None,
        raise_on_error: bool,
    ) -> LlmCallResult:
        retries = max(0, attempts - 1)
        logger.warning(
            "llm_call_degraded",
            role=role,
            model=model_name,
            degraded_reason=degraded_reason,
            attempts=attempts,
            retries=retries,
            took_ms=took_ms,
            error_type=error_type,
        )
        result = LlmCallResult(
            value=None,
            role=role,
            model=model_name,
            ok=False,
            degraded=True,
            degraded_reason=degraded_reason,
            error_type=error_type,
            error_message=error_message,
            attempts=attempts,
            retries=retries,
            took_ms=took_ms,
        )
        if raise_on_error:
            if cause is not None:
                raise result.to_error() from cause
            raise result.to_error()
        return result


_gateway_lock = threading.Lock()
_default_gateway: LlmGateway | None = None


def get_llm_gateway(settings: Settings | None = None) -> LlmGateway:
    """获取进程内共享 `LlmGateway` 单例；`LLM_MAX_CONCURRENCY` 变更时自动重建。"""
    global _default_gateway
    resolved = settings if settings is not None else get_settings()
    with _gateway_lock:
        if (
            _default_gateway is None
            or _default_gateway.max_concurrency != resolved.llm_max_concurrency
        ):
            _default_gateway = LlmGateway(resolved)
        else:
            _default_gateway._update_settings(resolved)
        return _default_gateway


def reset_llm_gateway() -> None:
    """清理进程级默认网关（供单测隔离使用）。"""
    global _default_gateway
    with _gateway_lock:
        _default_gateway = None
