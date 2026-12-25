from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest

from app.core.config import Settings
from tests.test_worker_index import FakeCache, FakeEmbedding, FakeReadmeFetcher
from worker.index import build_payload, index_readme
from worker.pipeline import _pending_repo, _repo_payload, run_index_pass, run_translation_backfill
from worker.summarize import _SYSTEM_PROMPT, SUMMARY_LIMIT, build_metadata, fallback_summary
from worker.summary_index import run_summary_index_backfill

REPO = {
    "repoId": 12,
    "fullName": "lab/demo",
    "poolType": "learnable",
    "track": "agent",
    "tracks": ["agent", "fullstack"],
    "difficulty": "beginner",
    "deployMode": "docker-compose",
    "learnScore": 80,
    "sizeKb": 512,
    "localSignals": {"hasDockerCompose": True},
    "docsIndexedAt": "2026-11-01",
}


@pytest.mark.parametrize(
    ("pool", "kind", "tags", "form"),
    [
        ("learnable", None, [], "learning-project"),
        ("learnable", None, ["boilerplate"], "starter-kit"),
        ("skill", "single_skill", [], "agent-skill"),
        ("skill", "skill_pack", [], "agent-skill"),
        ("skill", "mcp_server", [], "mcp-server"),
        ("skill", "coding_harness", [], "coding-harness"),
        ("trending", None, [], "trending-app"),
    ],
)
def test_dossier(pool: str, kind: str | None, tags: list[str], form: str) -> None:
    item = {
        **REPO,
        "poolType": pool,
        "skillKind": kind,
        "topics": tags,
        "description": "A small project.\n" * 100,
        "license": "MIT",
        "stars": 0,
    }
    metadata = build_metadata(item)
    for key in (
        "poolType",
        "track",
        "tracks",
        "skillKind",
        "difficulty",
        "deployMode",
        "learnScore",
        "sizeKb",
    ):
        assert metadata[key] == item[key]
    assert metadata["hasDockerCompose"] is True
    text = fallback_summary(metadata)
    assert "\n" not in text and len(text) <= SUMMARY_LIMIT
    assert form in _SYSTEM_PROMPT and text.startswith(form)
    for value in (
        pool,
        kind or "unknown",
        "agent",
        "fullstack",
        "beginner",
        "docker-compose",
        "80",
        "512 KB",
        "True",
        "0 stars",
        "MIT",
    ):
        assert value in text
    assert "unknown" in fallback_summary(build_metadata({}))


def test_payload_all_paths() -> None:
    repo = {**REPO, "skillKind": "mcp_server", "learnScore": 0, "hasDockerCompose": False}
    for source in (repo, _repo_payload(repo), _pending_repo(repo)):
        payload = build_payload(source, None, None)
        assert (
            payload.items()
            >= {
                "pool_type": "learnable",
                "track": "agent",
                "difficulty": "beginner",
                "skill_kind": "mcp_server",
                "learn_score": 0,
                "has_docker_compose": False,
                "in_catalog": True,
            }.items()
        )
    assert build_payload({}, None, None)["in_catalog"] is True
    assert build_payload(_pending_repo(REPO), None, None)["has_docker_compose"] is True


@pytest.mark.parametrize("pool", ["trending", "skill"])
async def test_summary_only_replaces_existing_chunks(pool: str) -> None:
    settings = Settings(
        catalog_summary_only_pools="trending, skill",
        index_manifests_enabled=True,
        index_chunk_max_tokens=5,
    )
    cache = FakeCache()
    backend, vector, fetcher = AsyncMock(), AsyncMock(), AsyncMock()
    vector.upsert_chunks.return_value = 1
    row = {**REPO, "poolType": pool, "repoSummary": "Small project.\n" * 80}
    backend.list_index_repos.return_value = {"items": [row]}
    kwargs: dict[str, Any] = dict(
        backend=backend, vector=vector, fetcher=fetcher, embedding=FakeEmbedding(), cache=cache
    )
    stats = await run_index_pass(settings, **kwargs)
    assert stats.indexed == 1
    fetcher.fetch_readme.assert_not_awaited()
    fetcher.fetch_manifest.assert_not_awaited()
    vector.delete_repo.assert_awaited_once_with(12, chunk_type=None)
    (point,) = vector.upsert_chunks.await_args.args[0]
    assert point.payload["chunk_type"] == "repo_summary"
    assert point.payload["pool_type"] == pool
    assert len(point.content) <= SUMMARY_LIMIT
    assert (await run_index_pass(settings, **kwargs)).skipped == 1
    vector.upsert_chunks.assert_awaited_once()

    row["inCatalog"] = False
    assert (await run_index_pass(settings, **kwargs)).skipped == 1
    vector.delete_repo.assert_awaited_with(12)
    vector.upsert_chunks.assert_awaited_once()
    backend.mark_indexed.assert_awaited_once()
    row["inCatalog"] = True
    assert (await run_index_pass(settings, **kwargs)).indexed == 1


async def test_new_trending_dossier_without_readme_vectors() -> None:
    backend, vector, summarizer, translator = AsyncMock(), AsyncMock(), AsyncMock(), AsyncMock()
    backend.list_index_repos.return_value = {"items": [{**REPO, "poolType": "trending"}]}
    summarizer.summarize.return_value = "trending-app for students"
    stats = await run_index_pass(
        Settings(),
        backend=backend,
        vector=vector,
        cache=FakeCache(),
        embedding=FakeEmbedding(),
        fetcher=FakeReadmeFetcher("学习项目" * 500),
        summarizer=summarizer,
        translator=translator,
        full=True,
    )
    assert stats.indexed == 1
    translator.translate.assert_not_awaited()
    backend.update_repo_summary.assert_awaited_once_with(12, "trending-app for students")
    (point,) = vector.upsert_chunks.await_args.args[0]
    assert point.content == "trending-app for students"


async def test_deleted_and_trending_backfills() -> None:
    backend, vector, embedding, translator = AsyncMock(), AsyncMock(), AsyncMock(), AsyncMock()
    hidden = {**REPO, "inCatalog": False}
    trending = {**REPO, "repoId": 13, "poolType": "trending", "content": "项目" * 100}
    backend.list_pending_docs.return_value = {"items": [hidden, trending]}
    await run_translation_backfill(
        Settings(readme_translate_enabled=True),
        backend=backend,
        vector=vector,
        cache=FakeCache(),
        embedding=embedding,
        translator=translator,
    )
    vector.delete_repo.assert_awaited_once_with(12)
    translator.translate.assert_not_awaited()
    embedding.embed.assert_not_awaited()
    backend.list_index_repos.return_value = {
        "items": [hidden, {**trending, "repoSummary": "trending-app for students"}]
    }
    stats = await run_summary_index_backfill(
        Settings(),
        backend=backend,
        vector=vector,
        embedding=FakeEmbedding(),
        force=True,
    )
    assert stats["indexed"] == stats["skipped"] == 1
    (point,) = vector.upsert_chunks.await_args.args[0]
    assert point.payload["pool_type"] == "trending"
    assert vector.delete_repo.await_count == 3


async def test_index_guard_applies_before_embedding() -> None:
    vector, embedding = AsyncMock(), AsyncMock()
    for repo in ({**REPO, "inCatalog": False}, {**REPO, "poolType": "trending"}):
        assert (
            await index_readme(
                Settings(),
                vector,
                embedding,
                repo=repo,
                content="readme",
                sha=None,
                source_url=None,
            )
            == 0
        )
    vector.delete_repo.assert_awaited_once_with(12)
    embedding.embed.assert_not_awaited()
