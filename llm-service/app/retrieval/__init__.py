"""共享检索运行时（Runtime Harness ④ 工具与检索运行时层）。"""

from __future__ import annotations

from app.retrieval.engine import (
    DEFAULT_PIPELINE_VERSION,
    PipelineHandler,
    RetrievalDiagnostics,
    RetrievalEngine,
    RetrievalFilters,
    RetrievalMode,
    RetrievalRequest,
    RetrievalResult,
    build_retrieval_cache_key,
)
from app.retrieval.fusion import facet_weighted_rrf
from app.retrieval.grader import grade_retrieval_results
from app.retrieval.query_analyzer import QuerySpec, analyze_query, query_spec_from_chat_plan
from app.retrieval.rerank_pipeline import aggregate_scores, build_summary_evidence_doc

__all__ = [
    "QuerySpec",
    "analyze_query",
    "query_spec_from_chat_plan",
    "facet_weighted_rrf",
    "grade_retrieval_results",
    "aggregate_scores",
    "build_summary_evidence_doc",
    "DEFAULT_PIPELINE_VERSION",
    "PipelineHandler",
    "RetrievalDiagnostics",
    "RetrievalEngine",
    "RetrievalFilters",
    "RetrievalMode",
    "RetrievalRequest",
    "RetrievalResult",
    "build_retrieval_cache_key",
]
