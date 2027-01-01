from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Every value comes from the environment (12-factor)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "llm-service"
    app_version: str = "0.1.0"
    environment: str = "production"
    log_level: str = "INFO"

    # LLM (OpenAI-compatible). Only this service holds the key.
    llm_base_url: str = "https://api.himodels.ai/v1"
    llm_api_key: str = ""
    llm_chat_model: str = "deepseek-v4-flash"
    # 思考模式：HiModels 的 DeepSeek V4 默认输出 reasoning，会挤占 max_tokens
    # 导致正文为空；auto 表示不传该参数，交由供应商默认行为。
    llm_thinking_mode: Literal["auto", "enabled", "disabled"] = "disabled"
    # LlmGateway：进程内全局模型并发上限（含 chat/fast 两类角色），供应商 RPM 有限，默认 2
    llm_max_concurrency: int = Field(default=2, ge=1)
    # 快模型（规划/路由/查询分析/改写）：为空时逐项回落 LLM_CHAT_MODEL / LLM_BASE_URL / LLM_API_KEY
    llm_fast_model: str = ""
    llm_fast_base_url: str = ""
    llm_fast_api_key: str = ""

    # Embedding：默认调用硅基流动（SiliconFlow）的 OpenAI 兼容接口，
    # 进程内不加载本地模型，容器常驻内存约 100 MB。
    # fastembed 仅作为离线备用；embedding_base_url/api_key 为空时回落到 LLM_* 配置。
    embedding_provider: Literal["fastembed", "api"] = "api"
    embedding_base_url: str = "https://api.siliconflow.cn/v1"
    embedding_api_key: str = ""
    llm_embedding_model: str = "BAAI/bge-m3"
    llm_embedding_dim: int = 1024
    fastembed_cache: str = "/models"

    # Rerank：默认复用 embedding 的供应商与 Key（硅基流动 bge-reranker-v2-m3）
    rerank_enabled: bool = True
    rerank_base_url: str = ""  # 空则回落到 EMBEDDING_BASE_URL
    rerank_api_key: str = ""  # 空则回落到 EMBEDDING_API_KEY
    rerank_model: str = "BAAI/bge-reranker-v2-m3"
    rerank_batch_size: int = 32
    rerank_timeout_seconds: float = 20.0

    # Infrastructure
    backend_url: str = "http://localhost:8080"
    backend_timeout_seconds: float = 5.0
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str = ""
    checkpoint_redis_url: str = "redis://localhost:6379/1"
    internal_token: str = ""

    # Service budgets（配额与 token 预算统一由 backend 权威控制）
    compare_concurrency: int = 4
    request_timeout_seconds: float = 120.0

    # Chat graph (M3 + Agent optimization)
    llm_timeout_seconds: float = 45.0
    llm_max_retries: int = 1
    llm_max_tokens: int = 1200
    chat_history_limit: int = 10
    chat_history_char_budget: int = 12000
    chat_tool_round_limit: int = 3
    chat_persist_retries: int = 2
    chat_graph_engine: Literal["react", "v2", "legacy"] = "react"
    chat_memory_ttl_seconds: int = Field(default=86400, ge=60)
    chat_strict_verify_mode: Literal["append", "retry"] = "append"
    chat_recovery_max_rounds: int = Field(default=1, ge=0, le=3)
    # pre_model_hook + agent + post_model_hook + tools = 4 supersteps/round; 3 rounds + final = 15
    chat_recursion_limit: int = 18
    chat_tool_timeout_seconds: float = 5.0
    chat_retrieve_enabled: bool = True
    chat_retrieve_limit: int = 6
    chat_retrieve_timeout_seconds: float = 12.0
    chat_doc_tool_enabled: bool = True
    chat_web_fallback_enabled: bool = True
    chat_web_fallback_min_results: int = 6
    chat_web_fallback_semantic_min: float = 0.35
    chat_web_fallback_max_items: int = 3
    chat_web_fallback_timeout_seconds: float = 4.0
    chat_web_fallback_score_penalty: float = 0.05
    chat_checkpoint_enabled: bool = True
    chat_checkpoint_ttl_seconds: int = 86400
    chat_checkpoint_max_versions: int = 20
    chat_query_rewrite_enabled: bool = True

    # Worker
    worker_enabled: bool = True
    worker_heartbeat_minutes: int = 5
    github_token: str = ""
    github_api_base: str = "https://api.github.com"
    # SSRF 白名单：仅允许向这些主机发起 README / manifest 抓取，逗号分隔
    github_allowed_hosts: str = "api.github.com"
    github_timeout_seconds: float = 20.0
    github_max_retries: int = 3
    github_backoff_seconds: float = 1.0
    # Worker 与 backend 共享同一 Token 配额：限速给采集与业务检索留余量（0 表示不限速）
    github_requests_per_minute: int = 60

    # Semantic index (M4)
    qdrant_collection: str = "repo_chunks"
    # Enable only after switching to the collection with Catalog V2 payloads.
    catalog_filter_in_catalog: bool = False
    catalog_summary_only_pools: str = "trending,frontier"
    catalog_index_target_version: int | None = Field(default=None, ge=1)
    description_translate_enabled: bool = False
    description_translate_batch_size: int = Field(default=20, ge=1)
    # 低内存部署：向量与 HNSW 落盘，避免集合常驻内存随仓库数增长
    qdrant_on_disk: bool = True
    # Qdrant 查询路径：HNSW 图只有几 MB，pinned 后不再随机读盘
    qdrant_hnsw_memory: Literal["cold", "cached", "pinned"] = "pinned"
    # 标量量化：int8 常驻内存，原始 float32 仍落盘用于 rescore
    qdrant_quantization_enabled: bool = False
    qdrant_quantization_quantile: float = 0.99
    qdrant_quantization_memory: Literal["cold", "cached", "pinned"] = "pinned"
    qdrant_quantization_rescore: bool = True
    qdrant_quantization_oversampling: float = 2.0
    embedding_batch_size: int = 16
    index_page_size: int = 100
    index_chunk_target_tokens: int = 600
    index_chunk_min_tokens: int = 400
    index_chunk_max_tokens: int = 800
    index_chunk_overlap_tokens: int = 80
    index_interval_minutes: int = 60
    index_on_startup: bool = True
    index_max_repos: int = 0  # 0 = 不限；用于本地小样本验证
    index_full_rebuild: bool = False
    index_manifests_enabled: bool = True

    # README 语言治理：入库前检测语言，非英文（含中英混排）翻译为英文后再落库/入索引
    readme_translate_enabled: bool = True
    # 单次送给模型的字符上限：过大容易被截断，过小会放大请求数
    readme_translate_window_chars: int = 6000
    readme_translate_max_tokens: int = 6144
    readme_translate_timeout_seconds: float = 60.0
    readme_translate_max_retries: int = 1
    # 存量回填每页条数与执行间隔；backend 内存余量有限，单页不宜过大
    readme_translate_page_size: int = 3
    readme_translate_interval_minutes: int = 60
    # 翻译结果长度上限（backend 单文档上限 2,000,000 字符）
    readme_translate_max_output_chars: int = 1_950_000
    # 仓库摘要回填：供应商按分钟限流 60 rpm，串行发送，rps 控制放行节奏（1.0 = 60/min）
    summary_backfill_rps: float = 1.0

    # Match (M4)
    match_limit_default: int = 6
    match_recall_limit: int = 60
    match_keyword_limit: int = 60
    match_cache_ttl_seconds: int = 600
    # 分组召回：limit 表示仓库数；关闭后回退到 chunk 召回 + 应用层聚合
    match_group_recall_enabled: bool = True
    match_group_size: int = 2
    match_cache_version: str = "v7"
    rag_pipeline_version: Literal["v3", "v4"] = "v3"
    rerank_doc_max_chars: int = Field(default=1000, ge=200, le=4000)
    # rerank 文档构造：summary_plus=摘要+描述+topics（默认，保住产品级细节词）
    rerank_doc_mode: str = "summary_plus"

    # Compare (M5)
    compare_schema_version: str = "v1"
    compare_evidence_topk: int = 6
    compare_cache_ttl_seconds: int = 7 * 24 * 3600
    compare_checkpoint_ttl_seconds: int = 3600
    compare_analysis_cache_ttl_seconds: int = 7 * 24 * 3600
    compare_timeout_seconds: float = 240.0
    compare_cell_value_max_chars: int = 400
    compare_llm_max_tokens: int = 1600

    # Health probes must stay fast and never fail the request.
    health_timeout_seconds: float = Field(default=1.0, ge=0.1, le=5.0)

    @field_validator("catalog_index_target_version", mode="before")
    @classmethod
    def empty_index_target(cls, value: object) -> object:
        return None if isinstance(value, str) and not value.strip() else value

    @model_validator(mode="after")
    def check_shadow_collection(self) -> Self:
        target = self.catalog_index_target_version
        if target is not None and self.qdrant_collection != f"repo_chunks_v{target}":
            raise ValueError(f"Shadow indexing requires QDRANT_COLLECTION=repo_chunks_v{target}")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
