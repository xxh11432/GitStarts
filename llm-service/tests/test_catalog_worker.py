from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest
import respx

from app.clients.backend import BackendClient
from app.core.config import Settings
from tests.test_worker_index import FakeCache, FakeEmbedding, FakeReadmeFetcher, FakeVector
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
        ("frontier", None, [], "frontier-project"),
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


@pytest.mark.parametrize("target", ["", "2"])
async def test_target_only_sent_to_worker_pages(
    monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    monkeypatch.setenv("CATALOG_INDEX_TARGET_VERSION", target)
    base = "http://backend.test"
    if target:
        with pytest.raises(ValueError, match="repo_chunks_v2"):
            Settings(qdrant_collection="repo_chunks")
    settings = Settings(backend_url=base, qdrant_collection="repo_chunks_v2")
    assert settings.catalog_index_target_version == (2 if target else None)
    backend = BackendClient(settings)
    with respx.mock(base_url=f"{base}/api/internal/") as http:
        for path, get_page in (
            ("index/repos", backend.list_index_repos),
            ("repo-documents/pending", backend.list_pending_docs),
        ):
            route = http.get(path).respond(200, json={"items": []})
            await get_page(cursor=7, limit=5)
            expected = {"cursor": "7", "limit": "5"}
            if target:
                expected["targetCatalogVersion"] = target
            assert dict(route.calls.last.request.url.params) == expected
        search = http.get("repos/search").respond(200, json=[])
        await backend.search_repos(
            pool_type="skill", track="agent", difficulty="beginner",
            has_docker_compose=False, in_catalog=True,
        )
        assert dict(search.calls.last.request.url.params) == {
            "poolType": "skill", "track": "agent", "difficulty": "beginner",
            "hasDockerCompose": "false", "inCatalog": "true", "sort": "stars", "limit": "10",
        }


async def test_shadow_index_and_translation_select_only_target_version() -> None:
    settings = Settings(
        qdrant_collection="repo_chunks_v2", catalog_index_target_version=2,
        readme_translate_enabled=True, index_manifests_enabled=False,
    )
    backend, translator = AsyncMock(), AsyncMock()
    shadow = {**REPO, "catalogVersion": 2, "inCatalog": False, "content": "学习项目" * 500}
    rows = [
        shadow,
        {**shadow, "repoId": 13, "inCatalog": True},
        {**shadow, "repoId": 14, "catalogVersion": 1, "inCatalog": True},
        {**REPO, "repoId": 15},
    ]
    backend.list_index_repos.return_value = backend.list_pending_docs.return_value = {"items": rows}
    vector = FakeVector()
    kwargs: dict[str, Any] = dict(
        backend=backend, vector=vector, cache=FakeCache(), embedding=FakeEmbedding()
    )
    text = "Example project for learning agent workflows. " * 200
    translator.translate.return_value = text
    stats = await run_index_pass(settings, fetcher=FakeReadmeFetcher(text), full=True, **kwargs)
    assert (stats.indexed, stats.skipped, stats.failed) == (2, 2, 0)
    indexed = list(vector.upserted)
    assert {14, 15} <= set(vector.deleted)
    vector.upserted.clear()
    vector.deleted.clear()
    translated = await run_translation_backfill(settings, translator=translator, **kwargs)
    assert (translated.translated, translated.failed) == (2, 0)
    assert {14, 15} <= set(vector.deleted)
    for points in (indexed, vector.upserted):
        assert {point.repo_id for point in points} == {12, 13}
        for point in points:
            assert point.payload.items() >= {
                "in_catalog": True, "catalog_version": 2, "tracks": ["agent", "fullstack"],
                "deploy_mode": "docker-compose", "learn_score": 80, "has_docker_compose": True,
            }.items()
    assert shadow["inCatalog"] is False

    vector.upserted.clear()
    vector.deleted.clear()
    backend.list_index_repos.return_value = {
        "items": [{**row, "repoSummary": "A small agent project"} for row in rows]
    }
    summary = await run_summary_index_backfill(settings, force=True, **kwargs)
    assert summary == {"processed": 4, "indexed": 2, "skipped": 2, "failed": 0}
    assert {14, 15} <= set(vector.deleted)
    assert {point.repo_id for point in vector.upserted} == {12, 13}
    assert all(point.payload["in_catalog"] for point in vector.upserted)


@pytest.mark.parametrize("pool", ["trending", "skill", "frontier"])
async def test_summary_only_replaces_existing_chunks(pool: str) -> None:
    settings = Settings(
        catalog_summary_only_pools="trending, skill, frontier",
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
