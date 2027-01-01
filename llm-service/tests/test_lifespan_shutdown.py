"""W0-2：FastAPI lifespan 与 ingest-worker 退出时关闭共享 HTTP 连接池。"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from fastapi.testclient import TestClient

import app.main as app_main
import worker.__main__ as worker_main
from app.core.config import Settings, get_settings


@pytest.fixture
def _test_env(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.setenv("QDRANT_URL", "http://127.0.0.1:9")
    monkeypatch.setenv("CHAT_CHECKPOINT_ENABLED", "false")
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _patch_closers(
    monkeypatch: pytest.MonkeyPatch,
    calls: list[str],
    *,
    embedding_error: Exception | None = None,
) -> None:
    async def close_embedding() -> None:
        calls.append("embedding")
        if embedding_error is not None:
            raise embedding_error

    async def close_rerank() -> None:
        calls.append("rerank")

    async def no_warm(_: Settings) -> None:
        return None

    monkeypatch.setattr(app_main, "aclose_embedding_client", close_embedding)
    monkeypatch.setattr(app_main, "aclose_rerank_client", close_rerank)
    monkeypatch.setattr(app_main, "_warm_embedding", no_warm)


@pytest.mark.usefixtures("_test_env")
def test_lifespan_closes_shared_clients_on_shutdown(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    _patch_closers(monkeypatch, calls)

    with TestClient(app_main.create_app()) as client:
        assert client.get("/ai/health").status_code == 200
        # 运行期间不得提前关闭连接池
        assert calls == []

    assert calls == ["embedding", "rerank"]


@pytest.mark.usefixtures("_test_env")
def test_lifespan_close_failure_does_not_block_other_closers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    _patch_closers(monkeypatch, calls, embedding_error=RuntimeError("close boom"))

    with TestClient(app_main.create_app()):
        pass

    # embedding 关闭失败只告警，rerank 仍会被关闭，且 shutdown 不抛错
    assert calls == ["embedding", "rerank"]


class _Closable:
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        self.closed = False

    async def close(self) -> None:
        self.closed = True


class _FakeScheduler:
    def start(self) -> None:
        return None

    def get_jobs(self) -> list[Any]:
        return []

    def shutdown(self, wait: bool = True) -> None:
        return None


async def test_worker_main_closes_embedding_client_on_exit(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    started = asyncio.Event()

    async def close_embedding() -> None:
        calls.append("embedding")

    def fake_scheduler(*args: Any, **kwargs: Any) -> _FakeScheduler:
        started.set()
        return _FakeScheduler()

    settings = Settings(environment="test", worker_enabled=True)
    monkeypatch.setattr(worker_main, "get_settings", lambda: settings)
    monkeypatch.setattr(worker_main, "configure_logging", lambda *a, **kw: None)
    for name in (
        "BackendClient",
        "ReadmeFetcher",
        "VectorStore",
        "CacheClient",
        "ReadmeTranslator",
        "RepoSummarizer",
        "EmbeddingService",
        "EmbeddingCache",
    ):
        monkeypatch.setattr(worker_main, name, _Closable)
    monkeypatch.setattr(worker_main, "build_scheduler", fake_scheduler)
    monkeypatch.setattr(worker_main, "aclose_embedding_client", close_embedding)

    task = asyncio.create_task(worker_main.main())
    await asyncio.wait_for(started.wait(), timeout=1.0)
    await asyncio.sleep(0)
    assert calls == []

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert calls == ["embedding"]
