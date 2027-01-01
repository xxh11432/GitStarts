"""离线录制 / 确定性回放适配器（Wave 1 W1-1：Runtime & Eval Harness ⑥ 层）。

职责：
1. 使 LangGraph 图单测与离线评测完全脱离真实 Qdrant / GitHub / backend / LLM / Rerank 运行。
2. 键规范化 + 确定性匹配：忽略字典键顺序、临时 request_id / turn_id / 消息 UUID 与鉴权头。
3. 缺失键显式报错：在 `replay` 模式下未命中立即抛出 `ReplayMissError`，拒绝静默返回空结果。
4. 落盘自动脱敏：对 `authorization`、`api_key`、`cookie`、`x-internal-token` 等敏感键名
   以及 `Bearer`、`sk-`、`ghp_`、JWT、Cookie 键值等敏感模式统一替换为 `[REDACTED]`。
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, is_dataclass
from pathlib import Path
from typing import Any, Literal

import httpx
from langchain_core.callbacks import AsyncCallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.runnables import Runnable, RunnableLambda

from app.clients.backend import BackendError, QuotaExceededError
from app.clients.vector import VectorGroup, VectorHit

ReplayMode = Literal["replay", "record"]

REDACTED = "[REDACTED]"
FIXTURE_SCHEMA_VERSION = 1

# 参与键规范化时需剔除的易变或鉴权字段（避免每次运行因 UUID / Token 变化导致回放失配）
_VOLATILE_KEY_FIELDS: frozenset[str] = frozenset(
    {
        "request_id",
        "requestid",
        "x_request_id",
        "turn_id",
        "turnid",
        "client_key",
        "clientkey",
        "idem_key",
        "idemkey",
        "dedup_key",
        "dedupkey",
        "timestamp",
        "authorization",
        "proxy_authorization",
        "api_key",
        "apikey",
        "cookie",
        "cookies",
        "set_cookie",
        "x_internal_token",
        "internal_token",
        "github_token",
        "access_token",
        "refresh_token",
    }
)

# 落盘脱敏的敏感字段集合（统一小写、`-` 转 `_` 后匹配）
_SENSITIVE_FIELD_NAMES: frozenset[str] = frozenset(
    {
        "authorization",
        "proxy_authorization",
        "api_key",
        "apikey",
        "llm_api_key",
        "llm_fast_api_key",
        "embedding_api_key",
        "rerank_api_key",
        "qdrant_api_key",
        "openai_api_key",
        "cookie",
        "cookies",
        "set_cookie",
        "x_internal_token",
        "internal_token",
        "x_xsrf_token",
        "xsrf_token",
        "csrf_token",
        "github_token",
        "access_token",
        "refresh_token",
        "id_token",
        "client_secret",
        "secret",
        "password",
        "passwd",
        "token",
        "credentials",
    }
)

_SENSITIVE_FIELD_PARTS: tuple[str, ...] = (
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "password",
    "passwd",
    "secret",
    "internal_token",
    "xsrf_token",
    "csrf_token",
    "github_token",
    "access_token",
    "refresh_token",
    "bearer",
    "credential",
)

# Token 用量计数字段名虽含 token，但属于安全数值元数据，不应被误脱敏
_SAFE_TOKEN_COUNTERS: frozenset[str] = frozenset(
    {
        "tokens",
        "tokens_in",
        "tokens_out",
        "tokensin",
        "tokensout",
        "input_tokens",
        "output_tokens",
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "token_count",
        "tokencount",
        "max_tokens",
        "index_chunk_target_tokens",
        "index_chunk_min_tokens",
        "index_chunk_max_tokens",
        "index_chunk_overlap_tokens",
    }
)

_SECRET_VALUE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)\b(?:bearer|basic)\s+[A-Za-z0-9._~+/=-]{6,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{6,}"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{12,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{12,}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]*"),
    re.compile(r"(?i)\b(?:set-cookie|cookie)\s*:\s*[^\r\n]+"),
    re.compile(
        r"(?i)\b(?:jsessionid|session_id|sessionid|sid|xsrf[_-]token|csrf[_-]token)"
        r"\s*=\s*[^\s,;&\"']+"
    ),
    re.compile(
        r"(?i)\b(?:x-internal-token|internal[_-]?token|api[_-]?key|access[_-]?token|"
        r"refresh[_-]?token|github[_-]?token|client[_-]?secret|password|authorization|cookie|token)"
        r"""["']?\s*[:=]\s*["']?[^\s,;&"']+"""
    ),
)

_WHITESPACE_RE = re.compile(r"[ \t]+")


def _norm_field_name(key: object) -> str:
    return str(key).strip().lower().replace("-", "_")


def is_sensitive_field(key: object) -> bool:
    """判断字段名是否为需强制脱敏的凭证/密钥/Cookie 字段。"""
    normalized = _norm_field_name(key)
    if normalized in _SAFE_TOKEN_COUNTERS:
        return False
    if normalized.endswith("token"):
        return True
    return normalized in _SENSITIVE_FIELD_NAMES or any(
        part in normalized for part in _SENSITIVE_FIELD_PARTS
    )


def redact_secret_string(text: str) -> str:
    """替换字符串中出现的 Bearer / sk- / GitHub PAT / JWT / Cookie 等密钥文本。"""
    cleaned = text
    for pattern in _SECRET_VALUE_PATTERNS:
        cleaned = pattern.sub(REDACTED, cleaned)
    return cleaned


def redact_fixture_data(value: Any) -> Any:
    """递归脱敏录制载荷，确保写盘 JSON 不包含任何 API Key、Cookie 或真实 Token。"""
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return round(value, 6) if math.isfinite(value) else 0.0
    if isinstance(value, str):
        return redact_secret_string(value)
    if is_dataclass(value) and not isinstance(value, type):
        return redact_fixture_data(asdict(value))
    if hasattr(value, "model_dump") and callable(value.model_dump):
        return redact_fixture_data(value.model_dump())
    if isinstance(value, Mapping):
        sanitized: dict[str, Any] = {}
        for raw_key, item in value.items():
            key_str = redact_secret_string(str(raw_key))
            if is_sensitive_field(key_str):
                sanitized[key_str] = REDACTED
            else:
                sanitized[key_str] = redact_fixture_data(item)
        return sanitized
    if isinstance(value, (list, tuple, set, frozenset)):
        items = sorted(value, key=repr) if isinstance(value, (set, frozenset)) else list(value)
        return [redact_fixture_data(item) for item in items]
    return redact_secret_string(str(value))


def _normalize_for_key(value: Any) -> Any:
    """将任意请求参数规范化为可确定性 JSON 序列化的结构。"""
    if value is None or isinstance(value, (bool, int)):
        return value
    if isinstance(value, float):
        return round(value, 6) if math.isfinite(value) else 0.0
    if isinstance(value, str):
        normalized = value.replace("\r\n", "\n").strip()
        return _WHITESPACE_RE.sub(" ", redact_secret_string(normalized))
    if is_dataclass(value) and not isinstance(value, type):
        return _normalize_for_key(asdict(value))
    if hasattr(value, "model_dump") and callable(value.model_dump):
        return _normalize_for_key(value.model_dump(exclude_none=True))
    if isinstance(value, Mapping):
        cleaned: dict[str, Any] = {}
        for raw_key in sorted(value.keys(), key=lambda k: str(k)):
            key_str = redact_secret_string(str(raw_key))
            norm_key = _norm_field_name(key_str)
            if norm_key in _VOLATILE_KEY_FIELDS or is_sensitive_field(key_str):
                continue
            item = value[raw_key]
            if item is None or item == "" or item == [] or item == {}:
                continue
            cleaned[key_str] = _normalize_for_key(item)
        return cleaned
    if isinstance(value, (set, frozenset)):
        normalized_items = [_normalize_for_key(item) for item in value]
        return sorted(
            normalized_items,
            key=lambda item: json.dumps(item, ensure_ascii=False, sort_keys=True),
        )
    if isinstance(value, (list, tuple)):
        return [_normalize_for_key(item) for item in value]
    return _normalize_for_key(str(value))


def canonicalize_key(namespace: str, request: Any) -> str:
    """生成可读的规范化 JSON 键字符串（排序键名、剥离易变字段、统一空白）。"""
    clean_ns = namespace.strip().lower()
    if not clean_ns:
        raise ValueError("Replay namespace must not be empty")
    normalized = _normalize_for_key(request)
    canonical_payload = json.dumps(
        normalized,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return f"{clean_ns}::{canonical_payload}"


def make_replay_key(namespace: str, request: Any) -> str:
    """生成定长确定性回放键：`<namespace>:<sha256前24位>`。"""
    canonical = canonicalize_key(namespace, request)
    ns = namespace.strip().lower()
    digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]
    return f"{ns}:{digest}"


class ReplayMissError(KeyError):
    """离线回放未命中时显式抛出的异常，携带命名空间、规范键与已脱敏请求摘要。"""

    def __init__(
        self,
        *,
        namespace: str,
        replay_key: str,
        canonical_key: str,
        request_preview: Any,
        available_keys: Sequence[str] = (),
    ) -> None:
        self.namespace = namespace
        self.replay_key = replay_key
        self.canonical_key = canonical_key
        self.request_preview = redact_fixture_data(request_preview)
        self.available_keys = tuple(available_keys[:10])
        hint = ", ".join(self.available_keys[:5]) if self.available_keys else "<empty>"
        super().__init__(
            f"Replay fixture miss in namespace={namespace!r} key={replay_key!r} "
            f"available_in_ns=[{hint}]"
        )


@dataclass
class FixtureRecord:
    """单键录制记录：支持同键单值幂等回放或多轮顺序序列回放。"""

    key: str
    namespace: str
    canonical: str
    request: Any
    responses: list[Any] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "namespace": self.namespace,
            "canonical": redact_secret_string(self.canonical),
            "request": redact_fixture_data(self.request),
            "responses": [redact_fixture_data(item) for item in self.responses],
        }

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> FixtureRecord:
        responses_raw = raw.get("responses")
        if isinstance(responses_raw, list):
            responses = [redact_fixture_data(item) for item in responses_raw]
        elif "response" in raw:
            responses = [redact_fixture_data(raw["response"])]
        else:
            responses = []
        return cls(
            key=str(raw["key"]),
            namespace=str(raw["namespace"]),
            canonical=redact_secret_string(str(raw.get("canonical") or "")),
            request=redact_fixture_data(raw.get("request")),
            responses=responses,
        )


class ReplayStore:
    """JSON 离线录制/回放仓库。"""

    def __init__(
        self,
        *,
        mode: ReplayMode = "replay",
        strict_sequence: bool = False,
    ) -> None:
        if mode not in ("replay", "record"):
            raise ValueError(f"Unsupported ReplayStore mode: {mode!r}")
        self.mode: ReplayMode = mode
        self.strict_sequence = strict_sequence
        self._records: dict[str, FixtureRecord] = {}
        self._cursors: dict[str, int] = {}
        self.hits: int = 0
        self.misses: int = 0
        self.last_missing_key: str | None = None

    def __len__(self) -> int:
        return len(self._records)

    def reset_cursors(self) -> None:
        """重置多序列游标与命中计数，便于同一套 Fixture 重复重放。"""
        self._cursors.clear()
        self.hits = 0
        self.misses = 0
        self.last_missing_key = None

    def keys(self, namespace: str | None = None) -> list[str]:
        ns = namespace.strip().lower() if namespace else None
        return sorted(
            key for key, rec in self._records.items() if ns is None or rec.namespace == ns
        )

    def has(self, namespace: str, request: Any) -> bool:
        """检查规范化键是否已在本地存储中注册（不推进游标、不计入 hit/miss）。"""
        key = make_replay_key(namespace.strip().lower(), request)
        rec = self._records.get(key)
        return bool(rec and rec.responses)

    def record(self, namespace: str, request: Any, response: Any) -> str:
        """写入一条录制数据（请求与响应均立即脱敏）。"""
        clean_ns = namespace.strip().lower()
        key = make_replay_key(clean_ns, request)
        canonical = canonicalize_key(clean_ns, request)
        safe_req = redact_fixture_data(request)
        safe_resp = redact_fixture_data(response)
        existing = self._records.get(key)
        if existing is None:
            self._records[key] = FixtureRecord(
                key=key,
                namespace=clean_ns,
                canonical=canonical,
                request=safe_req,
                responses=[safe_resp],
            )
        else:
            existing.responses.append(safe_resp)
        return key

    def put(self, namespace: str, request: Any, response: Any) -> str:
        """覆盖设置单条确定性响应（供测试构造基线 Fixture 使用）。"""
        clean_ns = namespace.strip().lower()
        key = make_replay_key(clean_ns, request)
        canonical = canonicalize_key(clean_ns, request)
        self._records[key] = FixtureRecord(
            key=key,
            namespace=clean_ns,
            canonical=canonical,
            request=redact_fixture_data(request),
            responses=[redact_fixture_data(response)],
        )
        self._cursors.pop(key, None)
        return key

    def put_qdrant_search(
        self,
        query_text: str,
        *,
        limit: int,
        hits: Sequence[VectorHit],
        query_filter: Any = None,
        dim: int = 8,
    ) -> str:
        """按查询文本与过滤条件注册确定性 `qdrant.search` Fixture。"""
        vec = _deterministic_vector(query_text, dim)
        self.put("embedding.embed", {"texts": [query_text], "kind": "query"}, [vec])
        req = {
            "vector": vec,
            "limit": limit,
            "filter": _serialize_qdrant_filter(query_filter),
        }
        return self.put("qdrant.search", req, [asdict(hit) for hit in hits])

    def put_qdrant_groups(
        self,
        query_text: str,
        *,
        limit: int,
        groups: Sequence[VectorGroup],
        group_size: int = 2,
        query_filter: Any = None,
        dim: int = 8,
    ) -> str:
        """按查询文本与过滤条件注册确定性 `qdrant.search_groups` Fixture。"""
        vec = _deterministic_vector(query_text, dim)
        self.put("embedding.embed", {"texts": [query_text], "kind": "query"}, [vec])
        req = {
            "vector": vec,
            "limit": limit,
            "group_size": group_size,
            "filter": _serialize_qdrant_filter(query_filter),
        }
        return self.put("qdrant.search_groups", req, [asdict(group) for group in groups])

    def replay(self, namespace: str, request: Any) -> Any:
        """按规范化键回放响应；未命中时显式抛出 `ReplayMissError`。"""
        clean_ns = namespace.strip().lower()
        key = make_replay_key(clean_ns, request)
        canonical = canonicalize_key(clean_ns, request)
        rec = self._records.get(key)
        if rec is None or not rec.responses:
            self.misses += 1
            self.last_missing_key = key
            raise ReplayMissError(
                namespace=clean_ns,
                replay_key=key,
                canonical_key=canonical,
                request_preview=request,
                available_keys=self.keys(clean_ns),
            )
        idx = self._cursors.get(key, 0)
        if idx >= len(rec.responses):
            if self.strict_sequence:
                self.misses += 1
                self.last_missing_key = key
                raise ReplayMissError(
                    namespace=clean_ns,
                    replay_key=key,
                    canonical_key=f"{canonical}#seq={idx}",
                    request_preview=request,
                    available_keys=self.keys(clean_ns),
                )
            idx = len(rec.responses) - 1
        self._cursors[key] = idx + 1
        self.hits += 1
        # 返回深拷贝避免调用方原地修改污染后续重放
        return json.loads(json.dumps(rec.responses[idx], ensure_ascii=False))

    async def execute_or_replay(
        self,
        namespace: str,
        request: Any,
        live_call: Callable[[], Any] | None = None,
    ) -> Any:
        """统一调度：`replay` 模式只查本地存储；`record` 模式调用真实函数并脱敏落库。"""
        if self.mode == "replay":
            return self.replay(namespace, request)
        if live_call is None:
            raise RuntimeError(
                f"ReplayStore is in 'record' mode for {namespace!r}, but no live_call was provided"
            )
        outcome = live_call()
        if hasattr(outcome, "__await__"):
            outcome = await outcome
        self.record(namespace, request, outcome)
        return outcome

    def to_dict(self) -> dict[str, Any]:
        ordered = [self._records[k].to_dict() for k in sorted(self._records)]
        return {
            "schemaVersion": FIXTURE_SCHEMA_VERSION,
            "count": len(ordered),
            "records": ordered,
        }

    def save(self, path: Path | str) -> Path:
        """将当前全部 Fixture 脱敏序列化写入 JSON 文件。"""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = redact_fixture_data(self.to_dict())
        target.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        return target

    @classmethod
    def load(
        cls,
        path: Path | str,
        *,
        mode: ReplayMode = "replay",
        strict_sequence: bool = False,
    ) -> ReplayStore:
        target = Path(path)
        raw = json.loads(target.read_text(encoding="utf-8"))
        store = cls(mode=mode, strict_sequence=strict_sequence)
        records = raw.get("records") if isinstance(raw, Mapping) else None
        if not isinstance(records, list):
            raise ValueError(f"Invalid replay fixture file format: {target}")
        for entry in records:
            if not isinstance(entry, Mapping):
                continue
            record = FixtureRecord.from_dict(entry)
            store._records[record.key] = record
        return store


# ---------------------------------------------------------------------------
# LLM / Backend / GitHub / Qdrant / Embedding / Rerank / HTTP 离线适配器
# ---------------------------------------------------------------------------


def serialize_messages_for_key(messages: Sequence[BaseMessage]) -> list[dict[str, Any]]:
    """把 LangChain 消息链规范化为稳定字典列表（剥离随机 message.id）。"""
    normalized: list[dict[str, Any]] = []
    for msg in messages:
        role = msg.type
        content = (
            msg.content
            if isinstance(msg.content, str)
            else json.dumps(msg.content, ensure_ascii=False)
        )
        entry: dict[str, Any] = {"role": role, "content": content}
        tool_calls = getattr(msg, "tool_calls", None)
        if tool_calls:
            entry["tool_calls"] = [
                {
                    "name": str(tc.get("name") or ""),
                    "args": tc.get("args") or {},
                    "id": str(tc.get("id") or ""),
                }
                for tc in tool_calls
            ]
        if isinstance(msg, ToolMessage):
            entry["name"] = str(msg.name or "")
            entry["tool_call_id"] = str(msg.tool_call_id or "")
        normalized.append(entry)
    return normalized


def extract_turn_step_key(
    messages: Sequence[BaseMessage],
    *,
    schema_name: str | None = None,
) -> dict[str, Any]:
    """提取跨引擎（react / legacy / v2）通用的轮次步骤回放键。

    识别内部指代改写调用、结构化解析调用与主对话生成轮次（含当前轮已收到的工具结果轮数）。
    """
    sys_texts = [
        msg.content if isinstance(msg.content, str) else ""
        for msg in messages
        if isinstance(msg, SystemMessage)
    ]
    joined_sys = "\n".join(sys_texts)

    if schema_name:
        last_human = next(
            (
                msg.content if isinstance(msg.content, str) else str(msg.content)
                for msg in reversed(messages)
                if isinstance(msg, HumanMessage)
            ),
            "",
        )
        return {"kind": f"structured:{schema_name}", "user": last_human}

    if "指代改写助手" in joined_sys:
        last_human = next(
            (
                msg.content if isinstance(msg.content, str) else str(msg.content)
                for msg in reversed(messages)
                if isinstance(msg, HumanMessage)
            ),
            "",
        )
        latest_user_line = last_human.rsplit("用户: ", 1)[-1].strip()
        return {"kind": "rewrite", "latest_user": latest_user_line}

    last_human_idx = -1
    last_human_text = ""
    for idx, msg in enumerate(messages):
        if isinstance(msg, HumanMessage):
            last_human_idx = idx
            last_human_text = (
                msg.content if isinstance(msg.content, str) else json.dumps(msg.content)
            )

    tool_messages_after = 0
    if last_human_idx >= 0:
        for msg in messages[last_human_idx + 1 :]:
            if isinstance(msg, ToolMessage):
                tool_messages_after += 1

    human_turn_count = sum(1 for msg in messages if isinstance(msg, HumanMessage))
    return {
        "kind": "chat",
        "turn": human_turn_count,
        "user": last_human_text,
        "tool_results": tool_messages_after,
    }


class ReplayChatModel(BaseChatModel):
    """兼容 `ReactChatExecutor`、`ChatRunner` 与 `MatchRunner` 的录制/回放模型适配器。"""

    store: ReplayStore
    live_model: Any = None
    namespace: str = "llm.chat"
    bound_tool_names: tuple[str, ...] = ()
    chunk_size: int = 24

    model_config = {"arbitrary_types_allowed": True}

    @property
    def _llm_type(self) -> str:
        return "replay_chat_model"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Runnable[Any, Any]:
        names: list[str] = []
        for tool in tools:
            if isinstance(tool, Mapping):
                fn = tool.get("function") or {}
                name = fn.get("name") or tool.get("name") or ""
            else:
                name = getattr(tool, "name", "") or ""
            if name:
                names.append(str(name))
        return ReplayChatModel(
            store=self.store,
            live_model=(
                self.live_model.bind_tools(tools, **kwargs)
                if self.live_model is not None and hasattr(self.live_model, "bind_tools")
                else self.live_model
            ),
            namespace=self.namespace,
            bound_tool_names=tuple(sorted(set(names))),
            chunk_size=self.chunk_size,
        )

    def with_structured_output(
        self,
        schema: Any,
        *,
        include_raw: bool = False,
        **kwargs: Any,
    ) -> Runnable[Any, Any]:
        schema_name = getattr(schema, "__name__", "dict")

        async def _invoke_structured_replay(input_val: Any) -> Any:
            msgs: list[BaseMessage]
            if isinstance(input_val, Sequence) and not isinstance(input_val, (str, bytes)):
                msgs = list(input_val)
            else:
                msgs = [HumanMessage(content=str(input_val))]

            req = {
                "schema": schema_name,
                "messages": serialize_messages_for_key(msgs),
            }
            step_req = extract_turn_step_key(msgs, schema_name=schema_name)

            if self.store.mode == "replay":
                if self.store.has("llm.structured", req):
                    raw_data = self.store.replay("llm.structured", req)
                elif self.store.has("llm.turn_step", step_req):
                    raw_data = self.store.replay("llm.turn_step", step_req)
                else:
                    raw_data = self.store.replay("llm.structured", req)
                if isinstance(raw_data, str):
                    raw_data = json.loads(raw_data)
                parsed = (
                    schema.model_validate(raw_data)
                    if hasattr(schema, "model_validate")
                    else raw_data
                )
                if include_raw:
                    raw_msg = AIMessage(
                        content=json.dumps(raw_data, ensure_ascii=False),
                        usage_metadata=None,
                    )
                    return {"raw": raw_msg, "parsed": parsed, "parsing_error": None}
                return parsed

            if self.live_model is None:
                raise RuntimeError(
                    "ReplayChatModel.with_structured_output in 'record' mode requires live_model"
                )
            live_runnable = self.live_model.with_structured_output(
                schema, include_raw=include_raw, **kwargs
            )
            outcome = await live_runnable.ainvoke(msgs)
            serializable = outcome
            if include_raw and isinstance(outcome, Mapping):
                parsed_obj = outcome.get("parsed")
                serializable = (
                    parsed_obj.model_dump() if hasattr(parsed_obj, "model_dump") else parsed_obj
                )
            elif hasattr(outcome, "model_dump"):
                serializable = outcome.model_dump()
            self.store.record("llm.structured", req, serializable)
            return outcome

        return RunnableLambda(_invoke_structured_replay)

    def _request_payload(self, messages: Sequence[BaseMessage]) -> dict[str, Any]:
        payload: dict[str, Any] = {"messages": serialize_messages_for_key(messages)}
        if self.bound_tool_names:
            payload["tools"] = list(self.bound_tool_names)
        return payload

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        raise NotImplementedError("ReplayChatModel 仅支持异步调用")

    async def _resolve_payload(self, messages: Sequence[BaseMessage]) -> dict[str, Any]:
        req = self._request_payload(messages)
        if self.store.mode == "replay":
            if self.store.has(self.namespace, req):
                raw = self.store.replay(self.namespace, req)
            else:
                step_req = extract_turn_step_key(messages)
                if self.store.has("llm.turn_step", step_req):
                    raw = self.store.replay("llm.turn_step", step_req)
                else:
                    # 显式走 self.namespace 触发标准 ReplayMissError
                    raw = self.store.replay(self.namespace, req)
            return dict(raw) if isinstance(raw, Mapping) else {"content": str(raw)}

        if self.live_model is None:
            raise RuntimeError("ReplayChatModel in 'record' mode requires live_model")
        msg = await self.live_model.ainvoke(list(messages))
        recorded = {
            "content": msg.content if isinstance(msg.content, str) else "",
            "tool_calls": [
                {
                    "name": str(tc.get("name") or ""),
                    "args": dict(tc.get("args") or {}),
                    "id": str(tc.get("id") or f"call_{idx + 1}"),
                }
                for idx, tc in enumerate(getattr(msg, "tool_calls", None) or [])
            ],
            "usage_metadata": dict(getattr(msg, "usage_metadata", None) or {}),
        }
        self.store.record(self.namespace, req, recorded)
        return recorded

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        payload = await self._resolve_payload(messages)
        usage = payload.get("usage_metadata") or None
        tool_calls = list(payload.get("tool_calls") or [])
        msg = AIMessage(
            content=str(payload.get("content") or ""),
            tool_calls=tool_calls,
            usage_metadata=usage,
        )
        return ChatResult(generations=[ChatGeneration(message=msg)])

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        payload = await self._resolve_payload(messages)
        usage = payload.get("usage_metadata") or None
        tool_calls = list(payload.get("tool_calls") or [])
        content = str(payload.get("content") or "")

        if tool_calls:
            tc_chunks = [
                {
                    "name": str(tc.get("name") or ""),
                    "args": json.dumps(tc.get("args") or {}, ensure_ascii=False),
                    "id": str(tc.get("id") or f"call_{idx + 1}"),
                    "index": idx,
                }
                for idx, tc in enumerate(tool_calls)
            ]
            chunk = AIMessageChunk(
                content=content,
                tool_call_chunks=tc_chunks,
                usage_metadata=usage,
            )
            if content and run_manager:
                await run_manager.on_llm_new_token(content)
            yield ChatGenerationChunk(message=chunk)
            return

        if not content:
            yield ChatGenerationChunk(message=AIMessageChunk(content="", usage_metadata=usage))
            return

        step = max(1, self.chunk_size)
        slices = [content[pos : pos + step] for pos in range(0, len(content), step)]
        for idx, piece in enumerate(slices):
            is_last = idx == len(slices) - 1
            msg_chunk = AIMessageChunk(
                content=piece,
                usage_metadata=usage if is_last else None,
            )
            if run_manager and piece:
                await run_manager.on_llm_new_token(piece)
            yield ChatGenerationChunk(message=msg_chunk)


class ReplayBackendClient:
    """`BackendClient` 离线录制/回放替身（含仓库检索、排行榜、GitHub 联网补充与配额/会话记账）。"""

    def __init__(
        self,
        store: ReplayStore,
        *,
        live_backend: Any = None,
        quota_error: QuotaExceededError | None = None,
    ) -> None:
        self.store = store
        self._live = live_backend
        self.quota_error = quota_error
        self.conversations: list[dict[str, Any]] = []
        self.messages: list[dict[str, Any]] = []
        self.reserves: list[dict[str, Any]] = []
        self.commits: list[dict[str, Any]] = []
        self.releases: list[dict[str, Any]] = []
        self.metrics: list[dict[str, Any]] = []
        self._dedup: dict[tuple[int, str], int] = {}

    async def search_repos(self, **kwargs: Any) -> list[dict[str, Any]]:
        live = (lambda: self._live.search_repos(**kwargs)) if self._live is not None else None
        result = await self.store.execute_or_replay("backend.search_repos", kwargs, live)
        return list(result)

    async def get_repo(self, full_name: str) -> dict[str, Any]:
        req = {"fullName": full_name}
        if self.store.mode == "replay":
            result = self.store.replay("backend.get_repo", req)
            if isinstance(result, Mapping) and result.get("__error__"):
                raise BackendError(
                    str(result.get("message") or "repo not found"),
                    status=int(result.get("status") or 404),
                )
            return dict(result)

        if self._live is None:
            raise RuntimeError("ReplayBackendClient in 'record' mode requires live_backend")
        try:
            repo = await self._live.get_repo(full_name)
        except BackendError as exc:
            self.store.record(
                "backend.get_repo",
                req,
                {"__error__": True, "status": exc.status or 404, "message": str(exc)},
            )
            raise
        self.store.record("backend.get_repo", req, repo)
        return dict(repo)

    async def get_repos_batch(self, full_names: list[str]) -> list[dict[str, Any]]:
        req = {"fullNames": sorted(full_names)}
        live = (lambda: self._live.get_repos_batch(full_names)) if self._live is not None else None
        result = await self.store.execute_or_replay("backend.get_repos_batch", req, live)
        return list(result)

    async def get_rank(
        self,
        *,
        rank_type: str = "total",
        language: str | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        req = {"type": rank_type, "language": language, "limit": limit}
        live = (
            (lambda: self._live.get_rank(rank_type=rank_type, language=language, limit=limit))
            if self._live is not None
            else None
        )
        result = await self.store.execute_or_replay("backend.get_rank", req, live)
        return list(result)

    async def search_github(self, *, query: str, limit: int = 6) -> list[dict[str, Any]]:
        req = {"query": query, "limit": limit}
        live = (
            (lambda: self._live.search_github(query=query, limit=limit))
            if self._live is not None
            else None
        )
        result = await self.store.execute_or_replay("github.search_repositories", req, live)
        return list(result)

    # ---- 会话 / 配额 / 指标本地确定性账本 -----------------------------------

    async def reserve_chat_quota(
        self,
        user_id: int,
        *,
        client_key: str,
        fingerprint: str,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        if self.quota_error is not None:
            raise self.quota_error
        self.reserves.append(
            {
                "user_id": user_id,
                "client_key": client_key,
                "fingerprint": fingerprint,
                "request_id": request_id,
            }
        )
        used = len(self.reserves)
        return {
            "allowed": True,
            "used": used,
            "limit": 30,
            "remaining": max(0, 30 - used),
            "idemKey": f"replay-idem-{used}",
            "replayed": False,
        }

    async def commit_quota(self, **kwargs: Any) -> bool:
        self.commits.append(kwargs)
        return True

    async def release_quota(self, **kwargs: Any) -> bool:
        self.releases.append(kwargs)
        return True

    async def record_ai_metric(self, **kwargs: Any) -> None:
        self.metrics.append(kwargs)

    async def get_conversation(self, conversation_id: int, *, user_id: int) -> dict[str, Any]:
        return {"id": conversation_id, "userId": user_id}

    async def create_conversation(self, **kwargs: Any) -> int:
        self.conversations.append(kwargs)
        return 1000 + len(self.conversations)

    async def append_message(self, **kwargs: Any) -> int:
        dedup_key = kwargs.get("dedup_key")
        conv_id = int(kwargs["conversation_id"])
        if dedup_key:
            pair = (conv_id, str(dedup_key))
            if pair in self._dedup:
                return self._dedup[pair]
            msg_id = len(self.messages) + 1
            self._dedup[pair] = msg_id
            self.messages.append(kwargs)
            return msg_id
        self.messages.append(kwargs)
        return len(self.messages)

    async def create_idea(self, **kwargs: Any) -> int:
        return 1


def _deterministic_vector(text: str, dim: int) -> list[float]:
    """由文本哈希派生确定性浮点向量（首元素编码哈希签名，便于离线关联查询文本）。"""
    digest = hashlib.sha256(text.strip().encode("utf-8")).digest()
    values: list[float] = []
    for idx in range(max(1, dim)):
        byte_val = digest[idx % len(digest)]
        values.append(round((byte_val / 127.5) - 1.0, 6))
    return values


class ReplayEmbeddingService:
    """`EmbeddingService` 离线录制/回放适配器。"""

    def __init__(
        self,
        store: ReplayStore,
        *,
        dim: int = 8,
        deterministic_fallback: bool = False,
        live_embedding: Any = None,
    ) -> None:
        self.store = store
        self.dim = dim
        self.deterministic_fallback = deterministic_fallback
        self._live = live_embedding

    async def embed_query(self, text: str) -> list[float]:
        vectors = await self.embed_queries([text])
        return vectors[0]

    async def embed_queries(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        req = {"texts": texts, "kind": "query"}
        if self.store.mode == "record":
            if self._live is None:
                raise RuntimeError("ReplayEmbeddingService in 'record' mode requires live service")
            vectors = await self._live.embed_queries(texts)
            self.store.record("embedding.embed", req, vectors)
            return [list(vec) for vec in vectors]

        try:
            recorded = self.store.replay("embedding.embed", req)
            return [[float(v) for v in vec] for vec in recorded]
        except ReplayMissError:
            if not self.deterministic_fallback:
                raise
            return [_deterministic_vector(text, self.dim) for text in texts]

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        req = {"texts": texts, "kind": "document"}
        if self.store.mode == "record":
            if self._live is None:
                raise RuntimeError("ReplayEmbeddingService in 'record' mode requires live service")
            vectors = await self._live.embed_documents(texts)
            self.store.record("embedding.embed", req, vectors)
            return [list(vec) for vec in vectors]
        recorded = self.store.replay("embedding.embed", req)
        return [[float(v) for v in vec] for vec in recorded]


def _serialize_qdrant_filter(query_filter: Any) -> Any:
    if query_filter is None:
        return None
    if hasattr(query_filter, "model_dump"):
        return query_filter.model_dump(exclude_none=True)
    return query_filter


class ReplayVectorStore:
    """`VectorStore`（Qdrant）离线录制/回放适配器。"""

    def __init__(self, store: ReplayStore, *, live_vector: Any = None) -> None:
        self.store = store
        self._live = live_vector

    async def search(
        self,
        vector: list[float],
        *,
        limit: int,
        query_filter: Any = None,
    ) -> list[VectorHit]:
        req = {
            "vector": vector,
            "limit": limit,
            "filter": _serialize_qdrant_filter(query_filter),
        }
        if self.store.mode == "record":
            if self._live is None:
                raise RuntimeError("ReplayVectorStore in 'record' mode requires live_vector")
            hits = await self._live.search(vector, limit=limit, query_filter=query_filter)
            self.store.record("qdrant.search", req, [asdict(hit) for hit in hits])
            return list(hits)

        raw_hits = self.store.replay("qdrant.search", req)
        return [VectorHit(**item) for item in raw_hits]

    async def search_groups(
        self,
        vector: list[float],
        *,
        limit: int,
        group_size: int = 2,
        query_filter: Any = None,
    ) -> list[VectorGroup]:
        req = {
            "vector": vector,
            "limit": limit,
            "group_size": group_size,
            "filter": _serialize_qdrant_filter(query_filter),
        }
        if self.store.mode == "record":
            if self._live is None:
                raise RuntimeError("ReplayVectorStore in 'record' mode requires live_vector")
            groups = await self._live.search_groups(
                vector,
                limit=limit,
                group_size=group_size,
                query_filter=query_filter,
            )
            self.store.record("qdrant.search_groups", req, [asdict(group) for group in groups])
            return list(groups)

        raw_groups = self.store.replay("qdrant.search_groups", req)
        return [
            VectorGroup(
                repo_id=int(group["repo_id"]),
                full_name=str(group["full_name"]),
                best_score=float(group["best_score"]),
                hits=[VectorHit(**hit) for hit in group.get("hits", [])],
            )
            for group in raw_groups
        ]

    async def count(self) -> int:
        return 0

    async def close(self) -> None:
        if self._live is not None and hasattr(self._live, "close"):
            await self._live.close()


class ReplayRerankClient:
    """`RerankClient` 离线录制/回放适配器。"""

    def __init__(
        self,
        store: ReplayStore,
        *,
        enabled: bool = True,
        live_reranker: Any = None,
    ) -> None:
        self.store = store
        self.enabled = enabled
        self._live = live_reranker

    async def score(self, query: str, documents: list[str]) -> list[float]:
        if not documents:
            return []
        req = {"query": query, "documents": documents}
        live = (lambda: self._live.score(query, documents)) if self._live is not None else None
        scores = await self.store.execute_or_replay("rerank.score", req, live)
        return [float(val) for val in scores]


def build_httpx_replay_transport(store: ReplayStore) -> httpx.MockTransport:
    """构造 `httpx.MockTransport`：对任意 HTTP 请求按 method+url+body 确定性回放。"""

    def _handler(request: httpx.Request) -> httpx.Response:
        raw_body = request.content.decode("utf-8", errors="replace") if request.content else ""
        parsed_body: Any = raw_body
        if raw_body:
            try:
                parsed_body = json.loads(raw_body)
            except ValueError:
                parsed_body = raw_body
        key_payload = {
            "method": request.method.upper(),
            "url": str(request.url),
            "headers": dict(request.headers),
            "body": parsed_body,
        }
        entry = store.replay("http.exchange", key_payload)
        status_code = int(entry.get("status", 200))
        headers = {
            k: v for k, v in (entry.get("headers") or {}).items() if not is_sensitive_field(k)
        }
        if "json" in entry:
            return httpx.Response(status_code=status_code, headers=headers, json=entry["json"])
        return httpx.Response(
            status_code=status_code,
            headers=headers,
            text=str(entry.get("text") or ""),
        )

    return httpx.MockTransport(_handler)


def build_langchain_message(role: str, content: str) -> BaseMessage:
    """辅助构造标准 LangChain 消息对象。"""
    if role == "system":
        return SystemMessage(content=content)
    if role == "assistant":
        return AIMessage(content=content)
    return HumanMessage(content=content)
