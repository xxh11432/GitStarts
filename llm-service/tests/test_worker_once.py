from unittest.mock import AsyncMock, Mock, create_autospec

import pytest

import worker.__main__ as worker
from app.core.config import Settings

CLIENTS = ("ReadmeFetcher", "VectorStore", "CacheClient", "ReadmeTranslator", "RepoSummarizer")


@pytest.fixture
def jobs(monkeypatch: pytest.MonkeyPatch) -> Mock:
    mocks = Mock()
    for name in (*CLIENTS, "BackendClient"):
        factory = Mock(return_value=AsyncMock())
        monkeypatch.setattr(worker, name, factory)
        setattr(mocks, name, factory)
    for name in (
        "bootstrap_index",
        "run_incremental",
        "translate_backfill",
        "aclose_embedding_client",
    ):
        job = create_autospec(getattr(worker, name))
        monkeypatch.setattr(worker, name, job)
        setattr(mocks, name, job)
    monkeypatch.setattr(worker, "configure_logging", Mock())
    monkeypatch.setattr(worker, "build_scheduler", Mock(side_effect=AssertionError))
    mocks.settings = Settings(
        environment="test",
        worker_enabled=True,
        index_on_startup=False,
        index_full_rebuild=False,
        index_interval_minutes=60,
        readme_translate_enabled=True,
    )
    monkeypatch.setattr(worker, "get_settings", lambda: mocks.settings)
    return mocks


@pytest.mark.parametrize(
    ("startup", "rebuild", "interval", "translate", "expected"),
    [
        (False, False, 60, True, "run_incremental"),
        (True, False, 60, False, "bootstrap_index"),
        (False, True, 0, True, "bootstrap_index"),
        (False, False, 0, True, None),
    ],
)
async def test_once_selects_jobs(
    jobs: Mock, startup: bool, rebuild: bool, interval: int, translate: bool, expected: str | None
) -> None:
    jobs.settings.index_on_startup = startup
    jobs.settings.index_full_rebuild = rebuild
    jobs.settings.index_interval_minutes = interval
    jobs.settings.readme_translate_enabled = translate
    assert await worker.main(once=True) == 0
    for name in ("bootstrap_index", "run_incremental"):
        assert getattr(jobs, name).await_count == int(name == expected)
    assert jobs.translate_backfill.await_count == int(translate)
    jobs.aclose_embedding_client.assert_awaited_once_with()


@pytest.mark.parametrize("failing_job", ["run_incremental", "translate_backfill"])
async def test_once_reports_failure_after_all_jobs_and_cleanup(
    jobs: Mock, failing_job: str
) -> None:
    getattr(jobs, failing_job).side_effect = RuntimeError("job failed")
    jobs.ReadmeFetcher.return_value.close.side_effect = OSError("close failed")
    assert await worker.main(once=True) == 1
    jobs.run_incremental.assert_awaited_once()
    jobs.translate_backfill.assert_awaited_once()
    for name in CLIENTS:
        getattr(jobs, name).return_value.close.assert_awaited_once_with()
    jobs.aclose_embedding_client.assert_awaited_once_with()


async def test_once_disabled_skips_clients(jobs: Mock) -> None:
    jobs.settings.worker_enabled = False
    assert await worker.main(once=True) == 0
    for name in (*CLIENTS, "BackendClient"):
        getattr(jobs, name).assert_not_called()
    jobs.aclose_embedding_client.assert_not_awaited()
