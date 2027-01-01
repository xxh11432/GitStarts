from __future__ import annotations

from dataclasses import dataclass, field
from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AnyMessage, BaseMessage
from langgraph.graph.message import add_messages
from langgraph.managed.is_last_step import RemainingSteps
from pydantic import BaseModel, Field

from app.graphs.working_memory import ActiveCandidate, MemoryEvidence, WorkingMemory
from app.retrieval import RetrievalFilters
from app.tools.repo_tools import RankType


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


class ChatSubTask(BaseModel):
    """并行检索维度，不能由模型任意指定工具或 URL。"""

    query_en: str = Field(default="", max_length=500)
    full_name: str | None = Field(default=None, max_length=150)


class ChatPlan(BaseModel):
    intent: Literal[
        "discover",
        "refine_prev",
        "inspect_repo",
        "rank",
        "compare_handoff",
        "clarify",
        "direct_qa",
    ]
    constraint_patch: dict[str, Any] = Field(default_factory=dict)
    standalone_query_en: str = Field(default="", max_length=500)
    sub_tasks: list[ChatSubTask] = Field(default_factory=list, max_length=4)
    clarify_question: str | None = None
    rank_type: RankType | None = None


EvidenceGrade = Literal["STRONG", "WEAK", "EMPTY", "DEGRADED", "NOT_NEEDED"]


@dataclass
class PlannedCall:
    name: str
    args: dict[str, Any]


class ChatV2State(TypedDict, total=False):
    messages: list[BaseMessage]
    question: str
    memory: WorkingMemory
    reference: ActiveCandidate | None
    plan: ChatPlan
    filters: RetrievalFilters
    calls: list[PlannedCall]
    refs: list[dict[str, Any]]
    evidence: dict[str, list[MemoryEvidence]]
    notes: list[str]
    scores: list[float]
    degraded: bool
    grade: EvidenceGrade
    recovery_count: int
    draft: str
