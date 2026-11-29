from __future__ import annotations

from dataclasses import dataclass, field
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage, BaseMessage
from langgraph.graph.message import add_messages
from langgraph.managed.is_last_step import RemainingSteps


@dataclass
class ChatState:
    """Legacy 对话状态：供 CHAT_GRAPH_ENGINE=legacy 回退引擎使用。"""

    messages: list[BaseMessage]
    tool_budget: int = 3
    refs: list[dict[str, Any]] = field(default_factory=list)
    tool_trace: list[dict[str, Any]] = field(default_factory=list)
    answer: str = ""
    tokens_in: int = 0
    tokens_out: int = 0


class AgentChatState(TypedDict, total=False):
    """ReAct 执行器图状态：messages 保留未裁剪完整链，hooks 幂等写入元数据。"""

    messages: Annotated[list[AnyMessage], add_messages]
    remaining_steps: RemainingSteps
    turn_id: str
    rewritten: bool
    standalone_query: str
    emitted_rounds: int
    tool_rounds: int
    refs: list[dict[str, Any]]
    tool_trace: list[dict[str, Any]]
    tokens_in: int
    tokens_out: int
    budget_exhausted: bool
