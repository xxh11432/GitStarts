from __future__ import annotations

import asyncio
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.cookiejar import CookieJar, DefaultCookiePolicy
from typing import Any

import httpx
import structlog

from app.core.config import Settings

logger = structlog.get_logger("embedding")

_PASSAGE_PREFIX = "passage: "
_QUERY_PREFIX = "query: "

# 进程级连接池：索引/匹配会高频调用 embedding 接口，复用 keep-alive 连接避免重复 TLS 握手。
# 每次请求仍显式传入 settings 中的超时，客户端默认值只是兜底。
_HTTP_LIMITS = httpx.Limits(max_connections=32, max_keepalive_connections=16, keepalive_expiry=30.0)
_HTTP_DEFAULT_TIMEOUT = httpx.Timeout(120.0)

_http_client: httpx.AsyncClient | None = None
_http_client_loop: asyncio.AbstractEventLoop | None = None
_http_client_lock = threading.Lock()


def _new_http_client() -> httpx.AsyncClient:
    # 拒收所有 Cookie：保持与"每请求新建客户端"一致的无状态语义，避免供应商 Cookie 跨请求串用
    jar = CookieJar(policy=DefaultCookiePolicy(allowed_domains=[]))
    return httpx.AsyncClient(limits=_HTTP_LIMITS, timeout=_HTTP_DEFAULT_TIMEOUT, cookies=jar)


def _get_http_client() -> httpx.AsyncClient:
    """返回绑定当前 event loop 的共享 AsyncClient；loop 切换或已关闭时懒重建。

    httpx 连接绑定创建时的 event loop，跨 loop 复用会触发 "Event loop is closed"；
    pytest-asyncio 每个用例、worker 多次 asyncio.run 都会换 loop，因此按 loop 检测。
    """
    global _http_client, _http_client_loop
    loop = asyncio.get_running_loop()
    with _http_client_lock:
        client = _http_client
        if client is None or client.is_closed or _http_client_loop is not loop:
            if client is not None and not client.is_closed:
                # 旧 loop 上的连接无法在当前 loop 关闭，只丢弃引用
                logger.debug("embedding_http_client_rebound")
            client = _new_http_client()
            _http_client = client
            _http_client_loop = loop
        return client


async def aclose_embedding_client() -> None:
    """关闭共享连接池（幂等）；供应用 lifespan / worker 退出时调用。"""
    global _http_client, _http_client_loop
    with _http_client_lock:
        client, owner_loop = _http_client, _http_client_loop
        _http_client = None
        _http_client_loop = None
    if client is None or client.is_closed:
        return
    if owner_loop is asyncio.get_running_loop():
        await client.aclose()
    else:
        # 属于其他（通常已关闭的）loop，跨 loop 关闭会报错，交给 GC 回收
        logger.debug("embedding_http_client_dropped")


@contextmanager
def _model_init_lock(cache_dir: str | None) -> Iterator[None]:
    """跨进程文件锁：llm-service 与 ingest-worker 首次启动时只允许一个进程下载/初始化模型。"""
    if not cache_dir:
        yield
        return
    try:
        os.makedirs(cache_dir, exist_ok=True)
        import fcntl
    except (OSError, ImportError):
        # 本地 Windows 开发没有 fcntl，退化为无锁
        yield
        return
    lock_path = os.path.join(cache_dir, ".fastembed-init.lock")
    try:
        handle = os.open(lock_path, os.O_CREAT | os.O_WRONLY, 0o600)
    except OSError:
        yield
        return
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(handle, fcntl.LOCK_UN)
        finally:
            os.close(handle)


class EmbeddingError(RuntimeError):
    """Embedding 生成失败。"""


class EmbeddingInputError(EmbeddingError):
    """供应商拒绝单条输入（超长、非法字符等），与整体服务不可用区分。"""


class EmbeddingService:
    """本地 fastembed 或供应商 API 的统一入口。

    fastembed 的 e5 系列模型要求 passage/query 前缀；其他模型不加前缀。
    实例通过 get_embedding_service 进程内复用，避免每个请求都重新加载 ONNX 模型。
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._model: Any = None
        self._is_e5 = "e5" in settings.llm_embedding_model.lower()
        # fastembed 的模型对象不是线程安全的：to_thread 并发调用时串行化
        self._embed_lock = threading.Lock()

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        prepared = [self._passage(text) for text in texts]
        return await self._embed(prepared)

    async def embed_query(self, text: str) -> list[float]:
        vectors = await self._embed([self._query(text)])
        return vectors[0]

    async def embed_queries(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return await self._embed([self._query(text) for text in texts])

    def _passage(self, text: str) -> str:
        return f"{_PASSAGE_PREFIX}{text}" if self._is_e5 else text

    def _query(self, text: str) -> str:
        return f"{_QUERY_PREFIX}{text}" if self._is_e5 else text

    async def _embed(self, texts: list[str]) -> list[list[float]]:
        if self._settings.embedding_provider == "api":
            return await self._embed_api(texts)
        return await asyncio.to_thread(self._embed_fastembed, texts)

    def _embed_fastembed(self, texts: list[str]) -> list[list[float]]:
        try:
            from fastembed import TextEmbedding
        except ImportError as exc:  # pragma: no cover - 依赖缺失时给出明确错误
            raise EmbeddingError("fastembed 未安装") from exc

        cache_dir = self._settings.fastembed_cache or None
        with self._embed_lock:
            if self._model is None:
                # 首次初始化可能触发模型下载；用文件锁避免 llm-service / worker 并发下载
                with _model_init_lock(cache_dir):
                    if self._model is None:
                        self._model = TextEmbedding(
                            model_name=self._settings.llm_embedding_model,
                            cache_dir=cache_dir,
                        )

            vectors: list[list[float]] = []
            batch = max(1, self._settings.embedding_batch_size)
            for start in range(0, len(texts), batch):
                chunk = texts[start : start + batch]
                for vector in self._model.embed(chunk):
                    values = [float(value) for value in vector]
                    if len(values) != self._settings.llm_embedding_dim:
                        raise EmbeddingError(
                            f"embedding 维度不匹配：期望 {self._settings.llm_embedding_dim}，"
                            f"实际 {len(values)}"
                        )
                    vectors.append(values)
            return vectors

    async def _embed_api(self, texts: list[str]) -> list[list[float]]:
        # embedding 使用独立配置（如硅基流动），缺省时才回落到对话供应商
        base_url = (self._settings.embedding_base_url or self._settings.llm_base_url).rstrip("/")
        api_key = self._settings.embedding_api_key or self._settings.llm_api_key
        if not api_key:
            raise EmbeddingError("EMBEDDING_PROVIDER=api 但缺少 EMBEDDING_API_KEY")

        url = f"{base_url}/embeddings"
        headers = {"Authorization": f"Bearer {api_key}"}
        vectors: list[list[float]] = []
        batch = max(1, self._settings.embedding_batch_size)
        client = _get_http_client()
        for start in range(0, len(texts), batch):
            chunk = texts[start : start + batch]
            vectors.extend(await self._embed_batch(client, url, headers, chunk))
        return vectors

    async def _embed_batch(
        self,
        client: httpx.AsyncClient,
        url: str,
        headers: dict[str, str],
        texts: list[str],
    ) -> list[list[float]]:
        """单批 embedding；4xx 输入错误时二分定位，避免一条坏数据拖垮整仓。"""
        if not texts:
            return []
        response = None
        # 供应商限流/抖动时短暂退避重试，避免整批索引因单次 429 失败
        for attempt in range(3):
            response = await client.post(
                url,
                headers=headers,
                json={"model": self._settings.llm_embedding_model, "input": texts},
                timeout=self._settings.request_timeout_seconds,
            )
            if response.status_code not in (429, 500, 502, 503, 504):
                break
            if attempt < 2:
                await asyncio.sleep(float(attempt + 1))
        if response is None:
            raise EmbeddingError("embedding 接口无响应")

        # 400/413/422 通常是输入本身有问题（超长、控制字符等）；二分后只跳过坏输入
        if response.status_code in (400, 413, 422):
            if len(texts) > 1:
                middle = len(texts) // 2
                return [
                    *await self._embed_batch(client, url, headers, texts[:middle]),
                    *await self._embed_batch(client, url, headers, texts[middle:]),
                ]
            detail = (response.text or "").replace("\n", " ")[:300]
            raise EmbeddingInputError(
                f"embedding 接口拒绝输入（{response.status_code}，{len(texts[0])} 字符）：{detail}"
            )

        if response.status_code >= 400:
            detail = (response.text or "").replace("\n", " ")[:300]
            raise EmbeddingError(f"embedding 接口返回 {response.status_code}：{detail}")

        body = response.json()
        data = body.get("data") if isinstance(body, dict) else None
        if not isinstance(data, list):
            raise EmbeddingError("embedding 接口响应格式异常")
        ordered = sorted(data, key=lambda item: item.get("index", 0))
        vectors: list[list[float]] = []
        for item in ordered:
            values = [float(value) for value in item.get("embedding", [])]
            if len(values) != self._settings.llm_embedding_dim:
                raise EmbeddingError(
                    f"embedding 维度不匹配：期望 {self._settings.llm_embedding_dim}，"
                    f"实际 {len(values)}"
                )
            vectors.append(values)
        if len(vectors) != len(texts):
            raise EmbeddingError(
                f"embedding 返回条数不匹配：期望 {len(texts)}，实际 {len(vectors)}"
            )
        return vectors


_services: dict[tuple[str, str, int, str], EmbeddingService] = {}
_services_lock = threading.Lock()


def get_embedding_service(settings: Settings) -> EmbeddingService:
    """进程内共享模型实例：启动预热与请求处理使用同一个 ONNX 会话。"""
    key = (
        settings.embedding_provider,
        settings.llm_embedding_model,
        settings.llm_embedding_dim,
        settings.fastembed_cache or "",
    )
    with _services_lock:
        service = _services.get(key)
        if service is None:
            service = EmbeddingService(settings)
            _services[key] = service
        return service
