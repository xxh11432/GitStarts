"""单轮时间与调用预算（Runtime Harness ① 契约与资源护栏层）。

`TurnBudget` 只做计时与计数，不发起任何 I/O；调用方在每次工具 / 模型调用前询问
`can_*`，调用后 `record_*`，决定是否触发恢复时询问 `can_recover()`。
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

# 方案 4.1：剩余时间 ≥ 4s 才允许触发一次 replan/recover，避免恢复拖垮首包与总耗时
RECOVERY_MIN_REMAINING_MS = 4000
DEFAULT_MAX_TOOL_CALLS = 8
DEFAULT_MAX_LLM_CALLS = 4
DEFAULT_MAX_RECOVERIES = 1


@dataclass
class TurnBudget:
    """单轮预算：时间窗口 + 工具 / LLM / 恢复次数上限。

    时间使用单调时钟；`clock` 可注入，便于测试确定性推进时间。
    """

    total_ms: int
    max_tool_calls: int = DEFAULT_MAX_TOOL_CALLS
    max_llm_calls: int = DEFAULT_MAX_LLM_CALLS
    max_recoveries: int = DEFAULT_MAX_RECOVERIES
    recovery_min_remaining_ms: int = RECOVERY_MIN_REMAINING_MS
    clock: Callable[[], float] = field(default=time.monotonic, repr=False, compare=False)

    started_at: float = field(init=False)
    tool_calls: int = field(default=0, init=False)
    llm_calls: int = field(default=0, init=False)
    recoveries: int = field(default=0, init=False)
    tokens_in: int = field(default=0, init=False)
    tokens_out: int = field(default=0, init=False)
    llm_ms: int = field(default=0, init=False)

    def __post_init__(self) -> None:
        if self.total_ms <= 0:
            raise ValueError("TurnBudget.total_ms must be positive")
        for name in (
            "max_tool_calls",
            "max_llm_calls",
            "max_recoveries",
            "recovery_min_remaining_ms",
        ):
            if getattr(self, name) < 0:
                raise ValueError(f"TurnBudget.{name} must be >= 0")
        self.started_at = self.clock()

    @classmethod
    def from_seconds(cls, seconds: float, **kwargs: Any) -> TurnBudget:
        return cls(total_ms=int(seconds * 1000), **kwargs)

    # ---- time -------------------------------------------------------------

    def elapsed_ms(self) -> int:
        return max(0, round((self.clock() - self.started_at) * 1000))

    def remaining_ms(self) -> int:
        return max(0, self.total_ms - self.elapsed_ms())

    def remaining_seconds(self) -> float:
        return self.remaining_ms() / 1000

    @property
    def expired(self) -> bool:
        return self.remaining_ms() <= 0

    def clamp_timeout(self, timeout_s: float | None) -> float:
        """把单次调用超时裁剪到剩余预算内，保证单轮总耗时不越界。"""
        remaining = self.remaining_seconds()
        if timeout_s is None:
            return remaining
        return max(0.0, min(timeout_s, remaining))

    # ---- gates ------------------------------------------------------------

    def can_call_tool(self) -> bool:
        return not self.expired and self.tool_calls < self.max_tool_calls

    def can_call_llm(self) -> bool:
        return not self.expired and self.llm_calls < self.max_llm_calls

    def can_recover(self) -> bool:
        """恢复门槛：次数未用尽且剩余时间 ≥ recovery_min_remaining_ms（默认 4s）。"""
        return (
            self.recoveries < self.max_recoveries
            and self.remaining_ms() >= self.recovery_min_remaining_ms
        )

    # ---- counters ---------------------------------------------------------

    def record_tool_call(self) -> None:
        self.tool_calls += 1

    def record_llm_call(self, *, took_ms: int = 0, tokens_in: int = 0, tokens_out: int = 0) -> None:
        self.llm_calls += 1
        self.llm_ms += max(0, int(took_ms))
        self.tokens_in += max(0, int(tokens_in))
        self.tokens_out += max(0, int(tokens_out))

    def record_recovery(self) -> None:
        self.recoveries += 1

    def consume_recovery(self) -> bool:
        """原子化“判断 + 计数”：允许恢复时计数并返回 True，否则不计数返回 False。"""
        if not self.can_recover():
            return False
        self.record_recovery()
        return True

    def snapshot(self) -> dict[str, int | bool]:
        """结构化快照，供 HarnessTrace / 日志使用（只含数字，不含任何内容）。"""
        return {
            "total_ms": self.total_ms,
            "elapsed_ms": self.elapsed_ms(),
            "remaining_ms": self.remaining_ms(),
            "expired": self.expired,
            "tool_calls": self.tool_calls,
            "llm_calls": self.llm_calls,
            "recoveries": self.recoveries,
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "llm_ms": self.llm_ms,
        }
