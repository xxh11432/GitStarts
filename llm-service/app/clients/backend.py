from __future__ import annotations

from typing import Any

import httpx
import structlog
from structlog.contextvars import get_contextvars

from app.core.config import Settings

logger = structlog.get_logger("backend")

_shared_client: httpx.AsyncClient | None = None


def _http_client(timeout: float) -> httpx.AsyncClient:
    """进程内复用连接池：对话每轮工具调用都会访问 backend，避免反复建连。"""
    global _shared_client
    if _shared_client is None or _shared_client.is_closed:
        _shared_client = httpx.AsyncClient(timeout=timeout)
    return _shared_client


class BackendError(RuntimeError):
    """backend 内部接口调用失败。"""

    def __init__(
        self, message: str, *, status: int | None = None, code: str = "backend_error"
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code


class QuotaExceededError(BackendError):
    def __init__(
        self,
        message: str,
        *,
        code: str = "quota_exceeded",
        used: int | None = None,
        limit: int | None = None,
        reset_at: str | None = None,
    ) -> None:
        super().__init__(message, status=429, code=code)
        self.used = used
        self.limit = limit
        self.reset_at = reset_at


class BackendClient:
    """仓库检索、配额与会话落库的唯一出口。

    llm-service 不直连 MySQL，所有业务数据都通过 backend 内部接口获取。
    """

    def __init__(self, settings: Settings) -> None:
        self._base_url = f"{settings.backend_url.rstrip('/')}/api"
        self._internal_token = settings.internal_token
        self._timeout = settings.backend_timeout_seconds
        self._index_target = settings.catalog_index_target_version

    def _headers(self) -> dict[str, str]:
        headers = {"X-Internal-Token": self._internal_token}
        # 把当前请求 ID 带给 backend，保证内部调用的日志也能按同一 ID 关联
        request_id = get_contextvars().get("request_id")
        if request_id:
            headers["X-Request-Id"] = str(request_id)
        return headers

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{self._base_url}{path}"
        try:
            response = await _http_client(self._timeout).request(
                method,
                url,
                params=_clean_params(params),
                json=json_body,
                headers=self._headers(),
            )
        except httpx.HTTPError as exc:
            raise BackendError(f"backend 请求失败：{exc}") from exc

        if response.status_code == 429:
            body = _json_or_empty(response)
            raise QuotaExceededError(
                str(body.get("message") or "今日配额已用完"),
                code=str(body.get("code") or "quota_exceeded"),
                used=body.get("used"),
                limit=body.get("limit"),
                reset_at=body.get("resetAt"),
            )

        if response.status_code >= 400:
            body = _json_or_empty(response)
            raise BackendError(
                str(body.get("message") or f"backend 返回 {response.status_code}"),
                status=response.status_code,
                code=str(body.get("code") or "backend_error"),
            )

        if response.status_code == 204 or not response.content:
            return None
        return response.json()

    async def reserve_quota(
        self,
        user_id: int,
        kind: str,
        *,
        client_key: str,
        fingerprint: str,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        """幂等预留：同一 (userId, kind, clientKey, fingerprint) 重试只扣一次。"""
        return await self._request(
            "POST",
            "/internal/quota/reserve",
            json_body={
                "userId": user_id,
                "kind": kind,
                "clientKey": client_key,
                "fingerprint": fingerprint,
                "requestId": request_id,
            },
        )

    async def reserve_chat_quota(
        self,
        user_id: int,
        *,
        client_key: str,
        fingerprint: str,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        return await self.reserve_quota(
            user_id,
            "chat",
            client_key=client_key,
            fingerprint=fingerprint,
            request_id=request_id,
        )

    async def reserve_compare_quota(
        self,
        user_id: int,
        *,
        client_key: str,
        fingerprint: str,
        request_id: str | None = None,
    ) -> dict[str, Any]:
        return await self.reserve_quota(
            user_id,
            "compare",
            client_key=client_key,
            fingerprint=fingerprint,
            request_id=request_id,
        )

    async def commit_quota(
        self,
        *,
        user_id: int,
        kind: str,
        idem_key: str,
        tokens_in: int = 0,
        tokens_out: int = 0,
        request_id: str | None = None,
    ) -> bool:
        """返回后端是否接受结算；ok=false 表示账本状态已变，需告警而不是静默忽略。"""
        body = await self._request(
            "POST",
            "/internal/quota/commit",
            json_body={
                "userId": user_id,
                "kind": kind,
                "idemKey": idem_key,
                "tokensIn": tokens_in,
                "tokensOut": tokens_out,
                "requestId": request_id,
            },
        )
        return isinstance(body, dict) and bool(body.get("ok"))

    async def release_quota(
        self,
        *,
        user_id: int,
        kind: str,
        idem_key: str,
        reason: str | None = None,
    ) -> bool:
        """返回后端是否接受归还；ok=false 表示账本行不存在或状态不可归还。"""
        body = await self._request(
            "POST",
            "/internal/quota/release",
            json_body={
                "userId": user_id,
                "kind": kind,
                "idemKey": idem_key,
                "reason": reason,
            },
        )
        return isinstance(body, dict) and bool(body.get("ok"))

    async def get_conversation(self, conversation_id: int, *, user_id: int) -> dict[str, Any]:
        """扣费前的会话归属校验；不存在或不属于该用户时抛 404。"""
        return await self._request(
            "GET",
            f"/internal/conversations/{conversation_id}",
            params={"userId": user_id},
        )

    async def create_comparison(
        self,
        *,
        user_id: int,
        idea_id: int | None,
        repo_keys: list[str],
        schema_version: str,
        result: dict[str, Any],
        cache_key: str,
    ) -> int:
        body = await self._request(
            "POST",
            "/internal/comparisons",
            json_body={
                "userId": user_id,
                "ideaId": idea_id,
                "repoKeys": repo_keys,
                "schemaVersion": schema_version,
                "result": result,
                "cacheKey": cache_key,
            },
        )
        return int(body["id"])

    async def search_repos(
        self,
        *,
        q: str | None = None,
        language: str | None = None,
        category: str | None = None,
        license: str | None = None,
        platform: str | None = None,
        min_stars: int | None = None,
        pool_type: str | None = None,
        track: str | None = None,
        difficulty: str | None = None,
        has_docker_compose: bool | None = None,
        in_catalog: bool | None = None,
        sort: str = "stars",
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        return await self._request(
            "GET",
            "/internal/repos/search",
            params={
                "q": q,
                "language": language,
                "category": category,
                "license": license,
                "platform": platform,
                "minStars": min_stars,
                "poolType": pool_type,
                "track": track,
                "difficulty": difficulty,
                "hasDockerCompose": has_docker_compose,
                "inCatalog": in_catalog,
                "sort": sort,
                "limit": limit,
            },
        )

    async def search_github(
        self, *, query: str, limit: int = 6
    ) -> list[dict[str, Any]]:
        """联网补充检索：经 backend 统一使用 GitHub Token 与限流。"""
        body = await self._request(
            "POST",
            "/internal/repos/search-github",
            json_body={"query": query, "limit": limit},
        )
        return body if isinstance(body, list) else []

    async def get_repos_batch(self, full_names: list[str]) -> list[dict[str, Any]]:
        return await self._request(
            "POST",
            "/internal/repos/batch",
            json_body={"fullNames": full_names},
        )

    async def list_index_repos(
        self, *, cursor: int | None = None, limit: int = 100
    ) -> dict[str, Any]:
        return await self._request(
            "GET",
            "/internal/index/repos",
            params={"cursor": cursor, "limit": limit, "targetCatalogVersion": self._index_target},
        )

    async def upsert_repo_document(
        self,
        *,
        repo_id: int,
        kind: str,
        source_url: str | None,
        sha: str | None,
        etag: str | None,
        content: str,
        token_count: int,
        lang: int | None = None,
    ) -> int:
        body = await self._request(
            "POST",
            "/internal/repo-documents",
            json_body={
                "repoId": repo_id,
                "kind": kind,
                "sourceUrl": source_url,
                "sha": sha,
                "etag": etag,
                "content": content,
                "tokenCount": token_count,
                "lang": lang,
            },
        )
        return int(body["id"])

    async def get_repo_readme(self, repo_id: int) -> dict[str, Any]:
        """读取已存 README（服务端截断到 8000 字符），供摘要回填使用。"""
        return await self._request("GET", f"/internal/repo-documents/{repo_id}")

    async def update_repo_summary(self, repo_id: int, summary: str) -> None:
        """回写仓库档案摘要（≤500 字符），供 match 的 rerank 文档使用。"""
        await self._request(
            "POST",
            f"/internal/repos/{repo_id}/summary",
            json_body={"summary": summary},
        )

    async def update_repo_description_zh(
        self, repo_id: int, description_zh: str, source_hash: str
    ) -> None:
        await self._request(
            "POST",
            f"/internal/repos/{repo_id}/description-zh",
            json_body={"descriptionZh": description_zh, "sourceHash": source_hash},
        )

    async def list_pending_docs(
        self, *, cursor: int | None = None, limit: int = 10
    ) -> dict[str, Any]:
        """待语言检测 / 翻译失败的 README（存量回填）。"""
        return await self._request(
            "GET",
            "/internal/repo-documents/pending",
            params={"cursor": cursor, "limit": limit, "targetCatalogVersion": self._index_target},
        )

    async def mark_indexed(self, repo_ids: list[int]) -> None:
        if not repo_ids:
            return
        await self._request("POST", "/internal/index/mark", json_body={"repoIds": repo_ids})

    async def create_idea(
        self,
        *,
        user_id: int,
        raw_text: str,
        structured: dict[str, Any],
        title: str | None = None,
    ) -> int:
        body = await self._request(
            "POST",
            "/internal/ideas",
            json_body={
                "userId": user_id,
                "rawText": raw_text,
                "structured": structured,
                "title": title,
            },
        )
        return int(body["id"])

    async def get_idea(self, idea_id: int, *, user_id: int) -> dict[str, Any]:
        return await self._request(
            "GET",
            f"/internal/ideas/{idea_id}",
            params={"userId": user_id},
        )

    async def update_idea(self, idea_id: int, structured: dict[str, Any]) -> dict[str, Any]:
        return await self._request(
            "PATCH",
            f"/internal/ideas/{idea_id}",
            json_body={"structured": structured},
        )

    async def get_repo(self, full_name: str) -> dict[str, Any]:
        return await self._request("GET", f"/internal/repos/{full_name}")

    async def get_rank(
        self,
        *,
        rank_type: str = "total",
        language: str | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        return await self._request(
            "GET",
            "/internal/repos/rank",
            params={"type": rank_type, "language": language, "limit": limit},
        )

    async def create_conversation(
        self,
        *,
        user_id: int,
        mode: str = "chat",
        idea_id: int | None = None,
        title: str | None = None,
    ) -> int:
        body = await self._request(
            "POST",
            "/internal/conversations",
            json_body={"userId": user_id, "mode": mode, "ideaId": idea_id, "title": title},
        )
        return int(body["id"])

    async def record_ai_metric(
        self,
        *,
        kind: str,
        status: str,
        latency_ms: int,
        tokens_in: int = 0,
        tokens_out: int = 0,
        cached: bool = False,
    ) -> None:
        await self._request(
            "POST",
            "/internal/ai-metrics",
            json_body={
                "kind": kind,
                "status": status,
                "latencyMs": latency_ms,
                "tokensIn": tokens_in,
                "tokensOut": tokens_out,
                "cached": cached,
            },
        )

    async def append_message(
        self,
        *,
        conversation_id: int,
        user_id: int,
        role: str,
        content: str,
        tool_trace: list[dict[str, Any]] | None = None,
        refs: list[dict[str, Any]] | None = None,
        tokens_in: int | None = None,
        tokens_out: int | None = None,
        dedup_key: str | None = None,
    ) -> int:
        body = await self._request(
            "POST",
            "/internal/messages",
            json_body={
                "conversationId": conversation_id,
                "userId": user_id,
                "role": role,
                "content": content,
                "toolTrace": tool_trace or [],
                "refs": refs or [],
                "tokensIn": tokens_in,
                "tokensOut": tokens_out,
                "dedupKey": dedup_key,
            },
        )
        return int(body["id"])


def _clean_params(params: dict[str, Any] | None) -> dict[str, Any] | None:
    if params is None:
        return None
    return {key: value for key, value in params.items() if value is not None and value != ""}


def _json_or_empty(response: httpx.Response) -> dict[str, Any]:
    try:
        body = response.json()
    except ValueError:
        return {}
    return body if isinstance(body, dict) else {}
