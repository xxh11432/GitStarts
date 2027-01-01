"""HarnessTrace：单轮结构化轨迹 schema + 脱敏日志（Runtime Harness ⑥ 层）。

契约（方案 4.2）：只记录结构化元数据，严禁写入完整 prompt、API Key、Cookie、
用户需求原文。除了 schema 只收元数据外，序列化时再做两层防御：

1. 键名防御：未知顶层字段直接丢弃；嵌套结构中命中敏感键名（prompt / api_key /
   authorization / cookie / user_query / raw_query / messages ...）的值替换为 `[REDACTED]`。
2. 值防御：任意字符串先做密钥模式替换（Bearer / sk- / GitHub token / JWT / key=value），
   超过 `MAX_VALUE_CHARS` 的长文本整体替换为 `[REDACTED:len=N]`，防止原文混入。
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field, fields
from typing import Any

import structlog

logger = structlog.get_logger("harness.trace")

TRACE_EVENT = "harness_turn_trace"
REDACTED = "[REDACTED]"
# 结构化元数据（路由名、降级标记、违规码、ev_id）都很短；超过即视为可能的原文
MAX_VALUE_CHARS = 160
MAX_LIST_ITEMS = 50
MAX_DEPTH = 4

# 方案 4.2 的字段顺序即输出顺序
TRACE_FIELDS: tuple[str, ...] = (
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
TOOL_FIELDS: tuple[str, ...] = ("name", "ok", "took_ms", "cache_hit")

# 完全匹配的敏感键名（统一小写、`-` → `_` 后比较）
_SENSITIVE_KEYS = frozenset(
    {
        "prompt",
        "system_prompt",
        "user_prompt",
        "messages",
        "message",
        "content",
        "query",
        "question",
        "input",
        "user_input",
        "user_query",
        "raw_query",
        "raw_text",
        "rawtext",
        "user_text",
        "requirement",
        "text",
        "api_key",
        "apikey",
        "key",
        "authorization",
        "auth",
        "cookie",
        "cookies",
        "set_cookie",
        "password",
        "passwd",
        "secret",
        "token",
        "access_token",
        "refresh_token",
        "internal_token",
        "x_internal_token",
        "credentials",
        "headers",
    }
)
# 子串匹配：键名里只要出现这些片段就视为敏感（如 `chat_prompt`、`llm_api_key`）
_SENSITIVE_KEY_PARTS: tuple[str, ...] = (
    "prompt",
    "api_key",
    "apikey",
    "secret",
    "password",
    "cookie",
    "authorization",
    "bearer",
    "credential",
    "raw_query",
    "user_query",
    "raw_text",
    "user_text",
    "_token",
)
# 计数类字段名包含 token 但不是密钥
_SAFE_KEYS = frozenset({"tokens_in", "tokens_out", "token_count", "tokens"})

_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{6,}"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{16,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{16,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]*"),
    re.compile(r"(?i)\b(?:set-cookie|cookie)\s*:\s*[^\r\n]+"),
    re.compile(
        r"(?i)\b(?:jsessionid|session_id|sessionid|sid|xsrf[_-]token|csrf[_-]token)"
        r"\s*=\s*[^\s,;&]+"
    ),
    re.compile(
        r"(?i)\b(?:api[_-]?key|access[_-]?token|token|secret|password|cookie|authorization)"
        r"\s*[:=]\s*[^\s,;&]+"
    ),
)


def _normalize_key(key: object) -> str:
    return str(key).strip().lower().replace("-", "_")


def is_sensitive_key(key: object) -> bool:
    normalized = _normalize_key(key)
    if normalized in _SAFE_KEYS:
        return False
    return normalized in _SENSITIVE_KEYS or any(
        part in normalized for part in _SENSITIVE_KEY_PARTS
    )


def redact_text(value: str) -> str:
    """密钥模式替换 + 长文本整体脱敏。"""
    if len(value) > MAX_VALUE_CHARS:
        return REDACTED
    for pattern in _SECRET_PATTERNS:
        value = pattern.sub(REDACTED, value)
    return value


def sanitize(value: Any, *, _depth: int = 0) -> Any:
    """递归脱敏任意结构：敏感键名置 `[REDACTED]`，字符串做模式与长度防御。"""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return redact_text(value)
    if _depth >= MAX_DEPTH:
        return "[TRUNCATED]"
    if isinstance(value, Mapping):
        return {
            str(key): REDACTED if is_sensitive_key(key) else sanitize(item, _depth=_depth + 1)
            for key, item in list(value.items())[:MAX_LIST_ITEMS]
        }
    if isinstance(value, (list, tuple, set, frozenset)):
        return [sanitize(item, _depth=_depth + 1) for item in list(value)[:MAX_LIST_ITEMS]]
    # 未知对象（异常、消息对象等）可能携带原文，只保留类型名
    return f"<{type(value).__name__}>"


@dataclass
class ToolTrace:
    name: str
    ok: bool = True
    took_ms: int = 0
    cache_hit: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": redact_text(str(self.name)),
            "ok": bool(self.ok),
            "took_ms": _as_int(self.took_ms),
            "cache_hit": bool(self.cache_hit),
        }


@dataclass
class HarnessTrace:
    """单轮轨迹，字段与方案 4.2 严格一致；只承载元数据，不承载任何内容原文。"""

    turn_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    request_id: str = ""
    engine: str = ""
    route: str | None = None
    fast_path: bool = False
    tools: list[ToolTrace] = field(default_factory=list)
    ev_ids_used: list[str] = field(default_factory=list)
    grade: str | None = None
    recovery_reason: str | None = None
    degraded_flags: list[str] = field(default_factory=list)
    verification_violations: list[str] = field(default_factory=list)
    llm_calls: int = 0
    tokens_in: int = 0
    tokens_out: int = 0
    ttft_ms: int | None = None
    took_ms: int = 0

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> HarnessTrace:
        """宽松构造：未知字段（含误传的 prompt / api_key / cookie / 原文）一律丢弃。"""
        known = {item.name for item in fields(cls)}
        kwargs = {key: value for key, value in data.items() if key in known}
        tools = kwargs.get("tools")
        if tools is not None:
            kwargs["tools"] = [_coerce_tool(item) for item in tools]
        return cls(**kwargs)

    # ---- builders ---------------------------------------------------------

    def add_tool(
        self, name: str, *, ok: bool = True, took_ms: int = 0, cache_hit: bool = False
    ) -> None:
        self.tools.append(ToolTrace(name=name, ok=ok, took_ms=took_ms, cache_hit=cache_hit))

    def add_degraded(self, flag: str) -> None:
        if flag and flag not in self.degraded_flags:
            self.degraded_flags.append(flag)

    def apply_budget(self, budget: Any) -> None:
        """从 TurnBudget 同步 LLM 次数与 token（鸭子类型，避免循环依赖）。"""
        self.llm_calls = _as_int(getattr(budget, "llm_calls", self.llm_calls))
        self.tokens_in = _as_int(getattr(budget, "tokens_in", self.tokens_in))
        self.tokens_out = _as_int(getattr(budget, "tokens_out", self.tokens_out))
        elapsed = getattr(budget, "elapsed_ms", None)
        if callable(elapsed):
            self.took_ms = _as_int(elapsed())

    # ---- serialization ----------------------------------------------------

    def to_log_dict(self) -> dict[str, Any]:
        """脱敏后的输出：键集合恒等于 TRACE_FIELDS，值经过类型收敛与文本防御。"""
        return {
            "turn_id": redact_text(str(self.turn_id)),
            "request_id": redact_text(str(self.request_id or "")),
            "engine": redact_text(str(self.engine or "")),
            "route": _opt_text(self.route),
            "fast_path": bool(self.fast_path),
            "tools": [_coerce_tool(item).to_dict() for item in self.tools[:MAX_LIST_ITEMS]],
            "ev_ids_used": _text_list(self.ev_ids_used),
            "grade": _opt_text(self.grade),
            "recovery_reason": _opt_text(self.recovery_reason),
            "degraded_flags": _text_list(self.degraded_flags),
            "verification_violations": _text_list(self.verification_violations),
            "llm_calls": _as_int(self.llm_calls),
            "tokens_in": _as_int(self.tokens_in),
            "tokens_out": _as_int(self.tokens_out),
            "ttft_ms": None if self.ttft_ms is None else _as_int(self.ttft_ms),
            "took_ms": _as_int(self.took_ms),
        }


def emit(trace: HarnessTrace | Mapping[str, Any], **extra: Any) -> dict[str, Any]:
    """输出一行 `event="harness_turn_trace"` 结构化日志，返回实际写出的脱敏载荷。

    `extra` 允许附带少量上下文（如 conversation_id），同样逐键脱敏；与 schema 同名的
    键会被忽略，避免覆盖已收敛的字段。
    """
    if not isinstance(trace, HarnessTrace):
        trace = HarnessTrace.from_mapping(trace)
    if not trace.request_id:
        bound = structlog.contextvars.get_contextvars().get("request_id")
        if bound:
            trace.request_id = str(bound)
    payload = trace.to_log_dict()
    for key, value in sanitize(extra).items():
        if key not in payload and key != "event":
            payload[key] = value
    logger.info(TRACE_EVENT, **payload)
    return payload


def _coerce_tool(item: Any) -> ToolTrace:
    if isinstance(item, ToolTrace):
        return item
    if isinstance(item, Mapping):
        return ToolTrace(
            name=str(item.get("name") or "unknown"),
            ok=bool(item.get("ok", True)),
            took_ms=_as_int(item.get("took_ms")),
            cache_hit=bool(item.get("cache_hit", False)),
        )
    return ToolTrace(name=str(getattr(item, "name", "unknown")))


def _as_int(value: Any) -> int:
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


def _opt_text(value: Any) -> str | None:
    return None if value is None else redact_text(str(value))


def _text_list(values: Any) -> list[str]:
    if not values:
        return []
    return [redact_text(str(item)) for item in list(values)[:MAX_LIST_ITEMS]]
