FROM python:3.12-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.11.6 /uv /uvx /bin/

ARG PREWARM_MODELS=false

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# Dependency layer first: code changes do not invalidate the resolved env.
# 生产默认走 API，跳过 fastembed、onnxruntime 和 Pillow。
COPY pyproject.toml uv.lock .python-version ./
RUN if [ "$PREWARM_MODELS" = "true" ]; then \
        uv sync --frozen --no-dev --no-install-project --extra local-embed; \
    else \
        uv sync --frozen --no-dev --no-install-project; \
    fi

COPY app ./app
COPY worker ./worker
RUN if [ "$PREWARM_MODELS" = "true" ]; then \
        uv sync --frozen --no-dev --extra local-embed; \
    else \
        uv sync --frozen --no-dev; \
    fi

FROM python:3.12-slim AS runtime

# PREWARM_MODELS=true 时安装本地依赖并下载模型，启动时优先复用 /models 缓存。
# fastembed 没有 BAAI/bge-m3 的 ONNX 版本，本地默认使用 1024 维多语言模型。
ARG PREWARM_MODELS=false
ARG LLM_EMBEDDING_MODEL=intfloat/multilingual-e5-large

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH" \
    FASTEMBED_CACHE=/models \
    LLM_EMBEDDING_MODEL=${LLM_EMBEDDING_MODEL}

WORKDIR /app

RUN groupadd --system app \
    && useradd --system --gid app app \
    && mkdir -p /models \
    && chown app:app /models

COPY --from=builder /app/.venv /app/.venv
COPY app ./app
COPY worker ./worker
COPY docker-entrypoint.sh /app/docker-entrypoint.sh

RUN chmod +x /app/docker-entrypoint.sh \
    && if [ "$PREWARM_MODELS" = "true" ]; then \
        python -c "from fastembed import TextEmbedding; TextEmbedding(model_name='${LLM_EMBEDDING_MODEL}', cache_dir='/models')"; \
    else \
        echo "skip embedding warmup: 模型在容器启动时优先复用 /models 缓存"; \
    fi \
    && chown -R app:app /models

USER app

EXPOSE 8081

ENTRYPOINT ["/app/docker-entrypoint.sh"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8081"]
