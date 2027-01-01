"""跨轮工作记忆（Runtime Harness ② 上下文工程层）。

Schema 与契约严格对齐方案 4.2：
- Redis Key：`chat:mem:{conversation_id}`，默认 TTL `86400` 秒（24h）；
- 字段：`turn_seq`、`active_intent`、`active_constraints`、`active_query_en`、
  `active_candidates`、`evidence_bank`、`rolling_summary`；
- 写入带 `turn_seq` 乐观锁（优先 Redis Lua 原子 CAS，自动回退 WATCH/MULTI 或进程内锁，
  兼容真实 Redis 7 与各类单元测试 mock Redis）；
- Redis 不可用或异常时优雅降级为无跨轮记忆单轮模式（`load` 返回 `None`，`save` 返回 `False`），
  仅输出脱敏结构化告警日志，绝不阻断对话主链路。
"""

from __future__ import annotations

import asyncio
import inspect
import json
import re
import time
import weakref
from collections.abc import Mapping, Sequence
from typing import Any

import structlog
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr
from redis.asyncio import Redis
from redis.exceptions import WatchError

from app.clients.redis import CacheClient
from app.core.config import Settings
from app.core.trace import redact_text

logger = structlog.get_logger("working_memory")

MEMORY_KEY_PREFIX = "chat:mem"
DEFAULT_MEMORY_TTL_SECONDS = 86400

DEFAULT_MAX_EVIDENCE_PER_REPO = 6
DEFAULT_MAX_EVIDENCE_REPOS = 10
DEFAULT_MAX_TOTAL_EVIDENCE = 24
DEFAULT_MAX_SNIPPET_CHARS = 400

_EV_ID_RE = re.compile(r"^E(\d+)$")
_SPLIT_RE = re.compile(r"[,，/|]")

# Redis 7 原子乐观锁脚本：
# KEYS[1] = chat:mem:{conv_id}
# ARGV[1] = 'eq' | 'lt'
# ARGV[2] = expected_turn_seq (mode=='eq') 或 next_turn_seq (mode=='lt')
# ARGV[3] = 序列化 JSON
# ARGV[4] = TTL 秒数
_CAS_SAVE_LUA = """
local raw = redis.call('GET', KEYS[1])
local current_seq = 0
if raw then
    local ok, decoded = pcall(cjson.decode, raw)
    if ok and type(decoded) == 'table' and type(decoded['turn_seq']) == 'number' then
        current_seq = decoded['turn_seq']
    end
end
local mode = ARGV[1]
local bound = tonumber(ARGV[2])
if mode == 'eq' then
    if current_seq ~= bound then
        return 0
    end
else
    if current_seq >= bound then
        return 0
    end
end
redis.call('SET', KEYS[1], ARGV[3], 'EX', tonumber(ARGV[4]))
return 1
"""

_CN_NUMERALS: dict[str, int] = {
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}
_EN_ORDINALS: dict[str, int] = {
    "first": 1,
    "second": 2,
    "third": 3,
    "fourth": 4,
    "fifth": 5,
    "sixth": 6,
    "seventh": 7,
    "eighth": 8,
    "ninth": 9,
    "tenth": 10,
}

_REVERSE_ORDINAL_RE = re.compile(
    r"倒数第\s*([一二两三四五六七八九十]+|\d+)\s*(?:个|款|项|条|名|家|套|种|位|仓库|项目)?"
)
_LAST_REF_RE = re.compile(
    r"最后(?:一\s*)?(?:个|款|项|条|名|那个|仓库|项目)|末尾那个|\bthe\s+last\s+(?:one|repo|project|candidate)\b",
    re.I,
)
_FIRST_ALIAS_RE = re.compile(r"首选(?:的|那个)?|榜首(?:的|那个)?|头一个")
_CN_ORDINAL_RE = re.compile(
    r"(?<!倒数)第\s*([一二两三四五六七八九十]+|\d+)\s*(?:个|款|项|条|名|家|套|种|位|仓库|项目)?"
)
_EN_ORDINAL_RE = re.compile(
    r"\b(?:the\s+)?(?:(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)"
    r"|(\d+)(?:st|nd|rd|th))\b"
    r"(?:\s+(?:one|repo|repository|project|candidate|option|item))?",
    re.I,
)
_PREV_REF_RE = re.compile(
    r"上\s*一\s*(?:个|款|项|条|套|家|仓库|项目)|(?:刚才|刚刚|上面|前面)(?:说的|提到的|推荐的)?那\s*(?:一\s*)?(?:个|款|项|套|仓库|项目)"
    r"|\bthe\s+previous\s+(?:one|repo|repository|project|candidate)\b",
    re.I,
)
_SINGLE_PRONOUN_RE = re.compile(
    r"(?:这\s*(?:一\s*)?(?:个|款|套)|该)\s*(?:项目|仓库|工具|框架|方案)?|(?<![A-Za-z0-9])它(?![们])"
    r"|\bthis\s+(?:repo|repository|project)\b",
    re.I,
)

# 针对无 eval / pipeline 的简易内存 mock Redis，按 (client, key) 维护进程内互斥锁
_FALLBACK_LOCKS: weakref.WeakKeyDictionary[object, dict[str, asyncio.Lock]] = (
    weakref.WeakKeyDictionary()
)
_FALLBACK_GLOBAL_LOCKS: dict[str, asyncio.Lock] = {}


def memory_key(conversation_id: int | str) -> str:
    conv = str(conversation_id).strip()
    if not conv:
        raise ValueError("conversation_id cannot be empty")
    return f"{MEMORY_KEY_PREFIX}:{conv}"


def _parse_cn_or_int(token: str) -> int | None:
    cleaned = token.strip()
    if not cleaned:
        return None
    if cleaned.isdigit():
        value = int(cleaned)
        return value if value > 0 else None
    if cleaned in _CN_NUMERALS:
        return _CN_NUMERALS[cleaned]
    if cleaned.startswith("十") and len(cleaned) == 2 and cleaned[1] in _CN_NUMERALS:
        return 10 + _CN_NUMERALS[cleaned[1]]
    if len(cleaned) == 2 and cleaned[0] in _CN_NUMERALS and cleaned[1] == "十":
        return _CN_NUMERALS[cleaned[0]] * 10
    if (
        len(cleaned) == 3
        and cleaned[0] in _CN_NUMERALS
        and cleaned[1] == "十"
        and cleaned[2] in _CN_NUMERALS
    ):
        return _CN_NUMERALS[cleaned[0]] * 10 + _CN_NUMERALS[cleaned[2]]
    return None


def _to_str_list(value: Any) -> list[str]:
    if value is None or isinstance(value, bool):
        return []
    if isinstance(value, str):
        items = [part.strip() for part in _SPLIT_RE.split(value) if part.strip()]
    elif isinstance(value, Sequence):
        items = []
        for raw in value:
            if raw is None or isinstance(raw, bool):
                continue
            for part in _SPLIT_RE.split(str(raw)):
                cleaned = part.strip()
                if cleaned:
                    items.append(cleaned)
    else:
        text = str(value).strip()
        items = [text] if text else []
    return _dedupe_ci(items)


def _dedupe_ci(values: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in values:
        cleaned = item.strip()
        if not cleaned:
            continue
        lowered = cleaned.lower()
        if lowered in seen:
            continue
        seen.add(lowered)
        result.append(cleaned)
    return result


def _remove_ci(values: Sequence[str], to_remove: Sequence[str]) -> list[str]:
    blocked = {item.strip().lower() for item in to_remove if item and item.strip()}
    if not blocked:
        return list(values)
    return [item for item in values if item.lower() not in blocked]


class ActiveConstraints(BaseModel):
    """当前生效的累积筛选约束（方案 4.2）。"""

    model_config = ConfigDict(extra="ignore")

    language: list[str] = Field(default_factory=list)
    platform: list[str] = Field(default_factory=list)
    license: list[str] = Field(default_factory=list)
    pool_type: str | None = None
    track: str | None = None
    exclude: list[str] = Field(default_factory=list)


class ActiveCandidate(BaseModel):
    """上一轮/当前活跃候选仓库条目（方案 4.2）。"""

    model_config = ConfigDict(extra="ignore")

    idx: int = Field(ge=1)
    repo_id: int | None = None
    full_name: str
    license: str | None = None
    source: str = "index"
    indexed: bool = True


class MemoryEvidence(BaseModel):
    """带稳定递增编号（E1, E2, ...）的仓库证据条目（方案 4.2）。"""

    model_config = ConfigDict(extra="ignore")

    ev_id: str
    section: str = "README"
    snippet: str = ""
    source_url: str | None = None
    chunk_type: str = "readme"


class WorkingMemory(BaseModel):
    """跨轮对话工作记忆（严格对齐方案 4.2 JSON 契约）。"""

    model_config = ConfigDict(extra="ignore")

    turn_seq: int = Field(default=0, ge=0)
    active_intent: str | None = None
    active_constraints: ActiveConstraints = Field(default_factory=ActiveConstraints)
    active_query_en: str = ""
    active_candidates: list[ActiveCandidate] = Field(default_factory=list)
    evidence_bank: dict[str, list[MemoryEvidence]] = Field(default_factory=dict)
    rolling_summary: str = ""

    _last_ev_seq: int = PrivateAttr(default=0)
    _loaded_turn_seq: int | None = PrivateAttr(default=None)

    def model_post_init(self, __context: Any) -> None:
        self._last_ev_seq = max(self._last_ev_seq, self._scan_max_ev_seq())

    def _scan_max_ev_seq(self) -> int:
        highest = 0
        for items in self.evidence_bank.values():
            for item in items:
                match = _EV_ID_RE.match(item.ev_id.strip())
                if match:
                    highest = max(highest, int(match.group(1)))
        return highest


def apply_constraint_patch(
    constraints: ActiveConstraints | Mapping[str, Any] | None,
    patch: ActiveConstraints | Mapping[str, Any] | None,
) -> ActiveConstraints:
    """增量更新筛选约束（纯函数：不修改入参，支持增量覆盖、删除清空与追加排除项）。

    规则：
    - `language` / `platform` / `license`：出现在 `patch` 中且非空时覆盖原值；为 `None`/`[]`/`""`
      或命中 `clear`/`unset` 时清空；支持 `remove_<field>` 按项剔除。
    - `pool_type` / `track`：出现在 `patch` 中时覆盖；为 `None`/`""` 或命中
      `clear`/`unset` 时置 `None`。
    - `exclude`：非空 `exclude`（或 `add_exclude` / `exclude_add`）默认**追加去重**；
      `exclude=None` / `exclude=[]` / `clear=["exclude"]` 清空；`remove_exclude` / `exclude_remove`
      按项剔除；`exclude_replace` 显式全量替换。
    - `reset=True` / `clear_all=True`：先重置为空约束再应用本轮新字段。
    """
    if constraints is None:
        base = ActiveConstraints()
    elif isinstance(constraints, ActiveConstraints):
        base = constraints.model_copy(deep=True)
    else:
        base = ActiveConstraints.model_validate(dict(constraints))

    if patch is None:
        return base

    if isinstance(patch, ActiveConstraints):
        raw_patch: dict[str, Any] = patch.model_dump(exclude_unset=True)
    elif isinstance(patch, Mapping):
        raw_patch = dict(patch)
    else:
        raise TypeError(f"Unsupported constraint patch type: {type(patch).__name__}")

    if not raw_patch:
        return base

    if raw_patch.get("reset") or raw_patch.get("clear_all"):
        language: list[str] = []
        platform: list[str] = []
        license_list: list[str] = []
        pool_type: str | None = None
        track: str | None = None
        exclude: list[str] = []
    else:
        language = _dedupe_ci(base.language)
        platform = _dedupe_ci(base.platform)
        license_list = _dedupe_ci(base.license)
        pool_type = base.pool_type
        track = base.track
        exclude = _dedupe_ci(base.exclude)

    cleared_fields: set[str] = set()
    for clear_key in ("clear", "unset", "delete"):
        if clear_key in raw_patch:
            for field_name in _to_str_list(raw_patch[clear_key]):
                normalized = field_name.strip().lower()
                if normalized == "pooltype":
                    normalized = "pool_type"
                cleared_fields.add(normalized)

    if "language" in cleared_fields or "languages" in cleared_fields:
        language = []
    if "platform" in cleared_fields or "platforms" in cleared_fields:
        platform = []
    if "license" in cleared_fields or "licenses" in cleared_fields:
        license_list = []
    if "pool_type" in cleared_fields:
        pool_type = None
    if "track" in cleared_fields:
        track = None
    if "exclude" in cleared_fields or "excludes" in cleared_fields:
        exclude = []

    # 列表类约束：增量覆盖 / 置空删除
    for key in ("language", "languages"):
        if key in raw_patch:
            language = _to_str_list(raw_patch[key])
    for key in ("platform", "platforms"):
        if key in raw_patch:
            platform = _to_str_list(raw_patch[key])
    for key in ("license", "licenses"):
        if key in raw_patch:
            license_list = _to_str_list(raw_patch[key])

    # 列表类按项删除
    for key in ("remove_language", "language_remove"):
        if key in raw_patch:
            language = _remove_ci(language, _to_str_list(raw_patch[key]))
    for key in ("remove_platform", "platform_remove"):
        if key in raw_patch:
            platform = _remove_ci(platform, _to_str_list(raw_patch[key]))
    for key in ("remove_license", "license_remove"):
        if key in raw_patch:
            license_list = _remove_ci(license_list, _to_str_list(raw_patch[key]))

    # 标量约束：增量覆盖 / 置空删除
    for key in ("pool_type", "poolType"):
        if key in raw_patch:
            val = raw_patch[key]
            cleaned = str(val).strip() if val is not None and not isinstance(val, bool) else ""
            pool_type = cleaned or None
    if "track" in raw_patch:
        val = raw_patch["track"]
        cleaned = str(val).strip() if val is not None and not isinstance(val, bool) else ""
        track = cleaned or None

    # 排除项：全量替换 / 置空清空 / 默认追加 / 按项移除
    for key in ("exclude_replace", "replace_exclude"):
        if key in raw_patch:
            exclude = _to_str_list(raw_patch[key])

    if "exclude" in raw_patch:
        raw_excl = raw_patch["exclude"]
        if (
            raw_excl is None
            or raw_excl == ""
            or (
                isinstance(raw_excl, Sequence)
                and not isinstance(raw_excl, str)
                and len(raw_excl) == 0
            )
        ):
            exclude = []
        else:
            exclude = _dedupe_ci([*exclude, *_to_str_list(raw_excl)])

    for key in ("add_exclude", "exclude_add"):
        if key in raw_patch:
            exclude = _dedupe_ci([*exclude, *_to_str_list(raw_patch[key])])

    for key in ("remove_exclude", "exclude_remove"):
        if key in raw_patch:
            exclude = _remove_ci(exclude, _to_str_list(raw_patch[key]))

    return ActiveConstraints(
        language=language,
        platform=platform,
        license=license_list,
        pool_type=pool_type,
        track=track,
        exclude=exclude,
    )


def resolve_candidate_references(
    memory: WorkingMemory | Mapping[str, Any] | None,
    text: str,
) -> list[ActiveCandidate]:
    """0-LLM 显式指代批量解引用：按正文中出现顺序返回匹配到的候选对象（去重）。"""
    if memory is None or not text or not text.strip():
        return []
    mem = (
        memory if isinstance(memory, WorkingMemory) else WorkingMemory.model_validate(dict(memory))
    )
    if not mem.active_candidates:
        return []

    ordered = sorted(mem.active_candidates, key=lambda item: item.idx)
    by_idx = {item.idx: item for item in ordered}
    query = text.strip()
    lowered_query = query.lower()

    timed_hits: list[tuple[int, ActiveCandidate]] = []

    # 1. 精确 owner/repo 提及
    for candidate in ordered:
        full_lower = candidate.full_name.strip().lower()
        if not full_lower:
            continue
        pos = lowered_query.find(full_lower)
        if pos >= 0:
            timed_hits.append((pos, candidate))

    # 2. 唯一短仓名提及（如 henrygd/beszel -> beszel）
    short_map: dict[str, list[ActiveCandidate]] = {}
    for candidate in ordered:
        parts = candidate.full_name.split("/")
        short = parts[-1].strip().lower() if len(parts) == 2 else ""
        if len(short) >= 2:
            short_map.setdefault(short, []).append(candidate)

    for short, owners in short_map.items():
        if len(owners) != 1:
            continue
        pattern = re.compile(rf"(?<![A-Za-z0-9_/-]){re.escape(short)}(?![A-Za-z0-9_/-])", re.I)
        match = pattern.search(query)
        if match:
            timed_hits.append((match.start(), owners[0]))

    # 3. 倒数序数词（如“倒数第二个”、“倒数第 1 个”）—— 先于正向“第 N 个”结合负向后顾处理
    for match in _REVERSE_ORDINAL_RE.finditer(query):
        offset = _parse_cn_or_int(match.group(1))
        if offset is not None and 1 <= offset <= len(ordered):
            timed_hits.append((match.start(), ordered[-offset]))

    for match in _LAST_REF_RE.finditer(query):
        timed_hits.append((match.start(), ordered[-1]))

    for match in _FIRST_ALIAS_RE.finditer(query):
        timed_hits.append((match.start(), ordered[0]))

    # 4. 正向中文/阿拉伯序数词（如“第 2 个”、“第二个”、“第1款”）
    for match in _CN_ORDINAL_RE.finditer(query):
        ordinal = _parse_cn_or_int(match.group(1))
        if ordinal is None:
            continue
        resolved = by_idx.get(ordinal)
        if resolved is None and 1 <= ordinal <= len(ordered):
            resolved = ordered[ordinal - 1]
        if resolved is not None:
            timed_hits.append((match.start(), resolved))

    # 5. 英文序数词（如 "the second one", "2nd repo"）
    for match in _EN_ORDINAL_RE.finditer(query):
        word_ord, num_ord = match.group(1), match.group(2)
        ordinal = (
            _EN_ORDINALS.get(word_ord.lower()) if word_ord else (int(num_ord) if num_ord else None)
        )
        if ordinal is None:
            continue
        resolved = by_idx.get(ordinal)
        if resolved is None and 1 <= ordinal <= len(ordered):
            resolved = ordered[ordinal - 1]
        if resolved is not None:
            timed_hits.append((match.start(), resolved))

    # 6. 显式“上一个 / 刚才那个”
    for match in _PREV_REF_RE.finditer(query):
        timed_hits.append((match.start(), ordered[0]))

    # 7. 单候选场景下的明确单数代词（多候选时绝不盲猜“这/那”，规避 C5 误触发）
    if not timed_hits and len(ordered) == 1:
        match = _SINGLE_PRONOUN_RE.search(query)
        if match:
            timed_hits.append((match.start(), ordered[0]))

    timed_hits.sort(key=lambda pair: pair[0])
    unique_results: list[ActiveCandidate] = []
    seen_names: set[str] = set()
    for _, candidate in timed_hits:
        key = candidate.full_name.lower()
        if key in seen_names:
            continue
        seen_names.add(key)
        unique_results.append(candidate)
    return unique_results


def resolve_candidate_reference(
    memory: WorkingMemory | Mapping[str, Any] | None,
    text: str,
) -> ActiveCandidate | None:
    """0-LLM 显式指代解引用：返回首个明确指向的候选对象（含 `full_name`），无命中返回 `None`。"""
    matches = resolve_candidate_references(memory, text)
    return matches[0] if matches else None


def register_evidence(
    memory: WorkingMemory,
    full_name: str,
    items: Sequence[MemoryEvidence | Mapping[str, Any]],
    *,
    max_per_repo: int = DEFAULT_MAX_EVIDENCE_PER_REPO,
    max_repos: int = DEFAULT_MAX_EVIDENCE_REPOS,
    max_total_items: int = DEFAULT_MAX_TOTAL_EVIDENCE,
    max_snippet_chars: int = DEFAULT_MAX_SNIPPET_CHARS,
) -> list[MemoryEvidence]:
    """向 `memory.evidence_bank` 注册仓库证据：分配稳定递增 `ev_id`（E1, E2, ...）并按容量裁剪。"""
    repo_name = (full_name or "").strip()
    if not repo_name or not items:
        return []

    per_repo_cap = max(1, int(max_per_repo))
    repos_cap = max(1, int(max_repos))
    total_cap = max(1, int(max_total_items))
    snippet_cap = max(32, int(max_snippet_chars))

    # 统一复用不区分大小写的已有仓名键，并把最新写入的仓库移到插入顺序末尾（LRU 语义）
    canonical_key = next(
        (existing for existing in memory.evidence_bank if existing.lower() == repo_name.lower()),
        repo_name,
    )
    existing_list = list(memory.evidence_bank.pop(canonical_key, []))
    memory._last_ev_seq = max(memory._last_ev_seq, memory._scan_max_ev_seq())

    used_ids: set[str] = {
        ev.ev_id for repo_items in memory.evidence_bank.values() for ev in repo_items
    } | {ev.ev_id for ev in existing_list}

    by_fingerprint: dict[tuple[str, str, str], MemoryEvidence] = {
        (ev.chunk_type, ev.section, ev.snippet[:120]): ev for ev in existing_list
    }

    registered: list[MemoryEvidence] = []
    for raw in items:
        if isinstance(raw, MemoryEvidence):
            section = (raw.section or "README").strip() or "README"
            snippet = (raw.snippet or "").strip()[:snippet_cap]
            source_url = (raw.source_url or "").strip() or None
            chunk_type = (raw.chunk_type or "readme").strip() or "readme"
            proposed_id = raw.ev_id.strip()
        elif isinstance(raw, Mapping):
            section = str(raw.get("section") or "README").strip() or "README"
            snippet = str(raw.get("snippet") or raw.get("content") or "").strip()[:snippet_cap]
            raw_url = raw.get("source_url") if "source_url" in raw else raw.get("sourceUrl")
            source_url = str(raw_url).strip() if raw_url else None
            raw_chunk = raw.get("chunk_type") if "chunk_type" in raw else raw.get("chunkType")
            chunk_type = str(raw_chunk or "readme").strip() or "readme"
            proposed_id = str(raw.get("ev_id") or raw.get("evId") or "").strip()
        else:
            continue

        if not snippet and not source_url:
            continue

        fingerprint = (chunk_type, section, snippet[:120])
        duplicate = by_fingerprint.get(fingerprint)
        if duplicate is not None:
            registered.append(duplicate)
            continue

        ev_id = ""
        id_match = _EV_ID_RE.match(proposed_id)
        if id_match:
            num = int(id_match.group(1))
            if num > memory._last_ev_seq and proposed_id not in used_ids:
                ev_id = proposed_id
                memory._last_ev_seq = num
        if not ev_id:
            memory._last_ev_seq += 1
            ev_id = f"E{memory._last_ev_seq}"

        used_ids.add(ev_id)
        entry = MemoryEvidence(
            ev_id=ev_id,
            section=section,
            snippet=snippet,
            source_url=source_url,
            chunk_type=chunk_type,
        )
        existing_list.append(entry)
        by_fingerprint[fingerprint] = entry
        registered.append(entry)

    # 1. 单仓条数上限裁剪（保留最新）
    if len(existing_list) > per_repo_cap:
        existing_list = existing_list[-per_repo_cap:]
    memory.evidence_bank[canonical_key] = existing_list

    # 2. 仓库总数上限裁剪（优先淘汰最早未活跃的其他仓库）
    while len(memory.evidence_bank) > repos_cap:
        oldest_repo = next(iter(memory.evidence_bank))
        if oldest_repo == canonical_key and len(memory.evidence_bank) > 1:
            keys = list(memory.evidence_bank)
            oldest_repo = keys[1]
        memory.evidence_bank.pop(oldest_repo, None)

    # 3. 全局总条数上限裁剪（避免多仓并发灌满单条 Redis JSON）
    def _total_count() -> int:
        return sum(len(entries) for entries in memory.evidence_bank.values())

    while _total_count() > total_cap:
        victim_repo = next(
            (name for name in memory.evidence_bank if name != canonical_key),
            canonical_key,
        )
        bucket = memory.evidence_bank.get(victim_repo)
        if not bucket:
            memory.evidence_bank.pop(victim_repo, None)
            continue
        bucket.pop(0)
        if not bucket:
            memory.evidence_bank.pop(victim_repo, None)

    return registered


async def _maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


def _get_fallback_lock(client: object, key: str) -> asyncio.Lock:
    try:
        per_client = _FALLBACK_LOCKS.setdefault(client, {})
    except TypeError:
        return _FALLBACK_GLOBAL_LOCKS.setdefault(key, asyncio.Lock())
    return per_client.setdefault(key, asyncio.Lock())


def _extract_stored_turn_seq(raw: str | bytes | dict[str, Any] | None) -> int:
    if raw is None:
        return 0
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    if isinstance(raw, str):
        if not raw.strip():
            return 0
        decoded = json.loads(raw)
    elif isinstance(raw, Mapping):
        decoded = dict(raw)
    else:
        return 0
    if not isinstance(decoded, Mapping):
        return 0
    seq = decoded.get("turn_seq", 0)
    return int(seq) if isinstance(seq, (int, float)) and not isinstance(seq, bool) else 0


def _is_lua_unsupported_error(exc: BaseException) -> bool:
    if isinstance(exc, (NotImplementedError, AttributeError, TypeError)):
        return True
    msg = str(exc).lower()
    return "unknown command" in msg and "eval" in msg


class WorkingMemoryStore:
    """基于 Redis 的 `WorkingMemory` 持久化存储（含 `turn_seq` 乐观锁与故障降级）。"""

    def __init__(
        self,
        redis: Redis | CacheClient | Settings | str | Any | None = None,
        *,
        ttl_seconds: int | None = None,
    ) -> None:
        resolved_ttl = ttl_seconds
        self._owned_redis: Redis | None = None
        self._url: str | None = None
        self._client: Any = None
        self._degraded_until: float = 0.0

        if isinstance(redis, Settings):
            self._url = redis.checkpoint_redis_url
            if resolved_ttl is None:
                resolved_ttl = int(
                    getattr(redis, "chat_memory_ttl_seconds", DEFAULT_MEMORY_TTL_SECONDS)
                )
        elif isinstance(redis, str):
            self._url = redis
        elif isinstance(redis, CacheClient):
            self._client = redis
        else:
            self._client = redis

        self._ttl = max(
            1, int(resolved_ttl if resolved_ttl is not None else DEFAULT_MEMORY_TTL_SECONDS)
        )

    @property
    def ttl_seconds(self) -> int:
        return self._ttl

    def _resolve_backend(self) -> Any:
        if time.monotonic() < self._degraded_until:
            return None
        if self._client is not None:
            if isinstance(self._client, CacheClient):
                return self._client._connect()
            return self._client
        if self._url:
            if self._owned_redis is None:
                self._owned_redis = Redis.from_url(
                    self._url,
                    decode_responses=True,
                    socket_connect_timeout=0.5,
                    socket_timeout=1.0,
                    retry_on_timeout=False,
                )
            return self._owned_redis
        return None

    def _trip_circuit(self) -> None:
        if self._owned_redis is not None:
            self._degraded_until = time.monotonic() + 15.0

    async def load(self, conv_id: int | str | None) -> WorkingMemory | None:
        """读取会话工作记忆；会话未初始化或 Redis 异常时返回 `None`。"""
        if conv_id is None or not str(conv_id).strip():
            return None
        safe_conv = redact_text(str(conv_id).strip())
        key = memory_key(conv_id)

        try:
            backend = self._resolve_backend()
            if backend is None:
                return None
            raw = await self._raw_get(backend, key)
            if raw is None:
                return None
            if isinstance(raw, bytes):
                raw = raw.decode("utf-8")
            data = json.loads(raw) if isinstance(raw, str) else raw
            if not isinstance(data, Mapping):
                return None
            memory = WorkingMemory.model_validate(dict(data))
            memory._loaded_turn_seq = memory.turn_seq
            return memory
        except Exception as exc:
            self._trip_circuit()
            logger.warning(
                "working_memory_load_failed",
                conversation_id=safe_conv,
                error=type(exc).__name__,
            )
            return None

    async def load_or_empty(self, conv_id: int | str | None) -> WorkingMemory:
        """读取会话记忆；未命中或 Redis 降级时返回全新单轮空 `WorkingMemory`。"""
        loaded = await self.load(conv_id)
        return loaded if loaded is not None else WorkingMemory()

    async def save(
        self,
        conv_id: int | str | None,
        memory: WorkingMemory | Mapping[str, Any],
        *,
        expected_turn_seq: int | None = None,
    ) -> bool:
        """带 `turn_seq` 乐观锁写入工作记忆；并发冲突或 Redis 异常时返回 `False`。"""
        if conv_id is None or not str(conv_id).strip():
            return False
        safe_conv = redact_text(str(conv_id).strip())
        key = memory_key(conv_id)

        mem = (
            memory
            if isinstance(memory, WorkingMemory)
            else WorkingMemory.model_validate(dict(memory))
        )

        # 计算乐观锁匹配模式与下一版本号：
        # 1) 显式传入 expected_turn_seq -> 要求远端 turn_seq == expected_turn_seq；
        # 2) 由本 store.load() 读出的对象 -> 默认以其加载时的 _loaded_turn_seq 为期望版本；
        # 3) 全新内存构造对象 -> turn_seq==0 要求远端为空(0)，turn_seq>0 要求远端 < turn_seq。
        effective_expected = (
            expected_turn_seq if expected_turn_seq is not None else mem._loaded_turn_seq
        )
        if effective_expected is not None:
            if effective_expected < 0:
                raise ValueError("expected_turn_seq must be >= 0")
            cas_mode = "eq"
            next_seq = max(mem.turn_seq, effective_expected + 1)
            cas_bound = effective_expected
        elif mem.turn_seq == 0:
            cas_mode = "eq"
            next_seq = 1
            cas_bound = 0
        else:
            cas_mode = "lt"
            next_seq = mem.turn_seq
            cas_bound = next_seq

        candidate_copy = mem.model_copy(update={"turn_seq": next_seq})
        payload_dict = candidate_copy.model_dump()
        payload_json = json.dumps(payload_dict, ensure_ascii=False)

        try:
            backend = self._resolve_backend()
            if backend is None:
                return False

            committed = await self._cas_write(
                backend,
                key=key,
                cas_mode=cas_mode,
                cas_bound=cas_bound,
                payload_json=payload_json,
                payload_dict=payload_dict,
            )
        except Exception as exc:
            self._trip_circuit()
            logger.warning(
                "working_memory_save_failed",
                conversation_id=safe_conv,
                error=type(exc).__name__,
            )
            return False

        if not committed:
            logger.warning(
                "working_memory_conflict",
                conversation_id=safe_conv,
                cas_mode=cas_mode,
                expected_turn_seq=cas_bound,
            )
            return False

        mem.turn_seq = next_seq
        mem._loaded_turn_seq = next_seq
        return True

    async def delete(self, conv_id: int | str | None) -> bool:
        if conv_id is None or not str(conv_id).strip():
            return False
        safe_conv = redact_text(str(conv_id).strip())
        key = memory_key(conv_id)
        try:
            backend = self._resolve_backend()
            if backend is None:
                return False
            if hasattr(backend, "delete"):
                await _maybe_await(backend.delete(key))
                return True
            return False
        except Exception as exc:
            self._trip_circuit()
            logger.warning(
                "working_memory_delete_failed",
                conversation_id=safe_conv,
                error=type(exc).__name__,
            )
            return False

    async def close(self) -> None:
        if self._owned_redis is not None:
            await self._owned_redis.aclose()
            self._owned_redis = None

    async def _raw_get(self, backend: Any, key: str) -> Any:
        if hasattr(backend, "get"):
            return await _maybe_await(backend.get(key))
        if hasattr(backend, "get_text"):
            return await _maybe_await(backend.get_text(key))
        if hasattr(backend, "get_json"):
            return await _maybe_await(backend.get_json(key))
        raise TypeError(f"Unsupported Redis client type: {type(backend).__name__}")

    async def _raw_set(
        self,
        backend: Any,
        key: str,
        payload_json: str,
        payload_dict: dict[str, Any],
    ) -> None:
        if hasattr(backend, "set"):
            try:
                await _maybe_await(backend.set(key, payload_json, ex=self._ttl))
            except TypeError:
                await _maybe_await(backend.set(key, payload_json))
            return
        if hasattr(backend, "set_text"):
            await _maybe_await(backend.set_text(key, payload_json, ttl=self._ttl))
            return
        if hasattr(backend, "set_json"):
            await _maybe_await(backend.set_json(key, payload_dict, ttl=self._ttl))
            return
        raise TypeError(f"Unsupported Redis client type: {type(backend).__name__}")

    async def _cas_write(
        self,
        backend: Any,
        *,
        key: str,
        cas_mode: str,
        cas_bound: int,
        payload_json: str,
        payload_dict: dict[str, Any],
    ) -> bool:
        # 优先路径 1：Redis Lua 脚本单往返原子 CAS
        eval_fn = getattr(backend, "eval", None)
        if callable(eval_fn):
            try:
                res = await _maybe_await(
                    eval_fn(
                        _CAS_SAVE_LUA,
                        1,
                        key,
                        cas_mode,
                        str(cas_bound),
                        payload_json,
                        str(self._ttl),
                    )
                )
                return bool(int(res) == 1)
            except Exception as exc:
                if not _is_lua_unsupported_error(exc):
                    raise

        # 回退路径 2：WATCH / MULTI / EXEC 事务乐观锁
        pipeline_fn = getattr(backend, "pipeline", None)
        if callable(pipeline_fn):
            try:
                return await self._cas_via_watch_pipeline(
                    backend,
                    pipeline_fn=pipeline_fn,
                    key=key,
                    cas_mode=cas_mode,
                    cas_bound=cas_bound,
                    payload_json=payload_json,
                )
            except (NotImplementedError, AttributeError):
                pass

        # 回退路径 3：简易 mock Redis（仅实现 get/set 或 CacheClient 接口），使用进程内键级锁保原子
        lock = _get_fallback_lock(self._client or backend, key)
        async with lock:
            raw = await self._raw_get(backend, key)
            current_seq = _extract_stored_turn_seq(raw)
            if not _check_seq(current_seq, cas_mode=cas_mode, cas_bound=cas_bound):
                return False
            await self._raw_set(backend, key, payload_json, payload_dict)
            return True

    async def _cas_via_watch_pipeline(
        self,
        backend: Any,
        *,
        pipeline_fn: Any,
        key: str,
        cas_mode: str,
        cas_bound: int,
        payload_json: str,
    ) -> bool:
        pipe_ctx = pipeline_fn(transaction=True)
        if hasattr(pipe_ctx, "__aenter__"):
            async with pipe_ctx as pipe:
                return await self._run_watch_transaction(
                    backend,
                    pipe=pipe,
                    key=key,
                    cas_mode=cas_mode,
                    cas_bound=cas_bound,
                    payload_json=payload_json,
                )
        return await self._run_watch_transaction(
            backend,
            pipe=pipe_ctx,
            key=key,
            cas_mode=cas_mode,
            cas_bound=cas_bound,
            payload_json=payload_json,
        )

    async def _run_watch_transaction(
        self,
        backend: Any,
        *,
        pipe: Any,
        key: str,
        cas_mode: str,
        cas_bound: int,
        payload_json: str,
    ) -> bool:
        try:
            await _maybe_await(pipe.watch(key))
            raw = await _maybe_await(pipe.get(key))
            if raw is pipe:
                raw = await self._raw_get(backend, key)
            current_seq = _extract_stored_turn_seq(raw)
            if not _check_seq(current_seq, cas_mode=cas_mode, cas_bound=cas_bound):
                if hasattr(pipe, "unwatch"):
                    await _maybe_await(pipe.unwatch())
                elif hasattr(pipe, "reset"):
                    await _maybe_await(pipe.reset())
                return False
            await _maybe_await(pipe.multi())
            try:
                await _maybe_await(pipe.set(key, payload_json, ex=self._ttl))
            except TypeError:
                await _maybe_await(pipe.set(key, payload_json))
            await _maybe_await(pipe.execute())
            return True
        except WatchError:
            return False


def _check_seq(current_seq: int, *, cas_mode: str, cas_bound: int) -> bool:
    if cas_mode == "eq":
        return current_seq == cas_bound
    return current_seq < cas_bound


async def load(
    conv_id: int | str | None,
    *,
    redis: Any = None,
    ttl_seconds: int = DEFAULT_MEMORY_TTL_SECONDS,
) -> WorkingMemory | None:
    """模块级便捷读取接口（内部委托 `WorkingMemoryStore.load`）。"""
    store = (
        redis
        if isinstance(redis, WorkingMemoryStore)
        else WorkingMemoryStore(redis, ttl_seconds=ttl_seconds)
    )
    return await store.load(conv_id)


async def save(
    conv_id: int | str | None,
    memory: WorkingMemory | Mapping[str, Any],
    *,
    expected_turn_seq: int | None = None,
    redis: Any = None,
    ttl_seconds: int = DEFAULT_MEMORY_TTL_SECONDS,
) -> bool:
    """模块级便捷写入接口（内部委托 `WorkingMemoryStore.save`，保留 `turn_seq` 乐观锁）。"""
    store = (
        redis
        if isinstance(redis, WorkingMemoryStore)
        else WorkingMemoryStore(redis, ttl_seconds=ttl_seconds)
    )
    return await store.save(conv_id, memory, expected_turn_seq=expected_turn_seq)
