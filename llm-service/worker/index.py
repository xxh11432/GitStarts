"""Qdrant 写入：幂等 upsert，README 变更时先清理旧分块。"""

from __future__ import annotations

import hashlib
from typing import Any

import structlog

from app.clients.vector import ChunkPoint, VectorStore
from app.core.config import Settings
from app.services.intent_routing import docker_compose
from worker.chunk import (
    Chunk,
    chunk_markdown,
    contextual_embedding_text,
    estimate_tokens,
    summary_chunk,
)
from worker.embed import EmbeddingCache
from worker.fetch_docs import extract_manifest_summary
from worker.summarize import SUMMARY_LIMIT

logger = structlog.get_logger("index")


def index_visible(settings: Settings, repo: dict[str, Any]) -> bool:
    """A shadow collection uses future membership. Missing versions must fail closed."""
    target = settings.catalog_index_target_version
    if target is not None:
        return repo.get("catalogVersion") == target
    return repo.get("inCatalog") is not False


def summary_only(settings: Settings, repo: dict[str, Any]) -> bool:
    return repo.get("poolType") in {
        p.strip() for p in settings.catalog_summary_only_pools.split(",") if p.strip()
    }


def build_payload(
    repo: dict[str, Any],
    sha: str | None,
    source_url: str | None,
    *,
    chunk_type: str = "readme",
) -> dict[str, Any]:
    payload = {
        "repo_id": int(repo.get("repoId") or repo.get("id") or 0),
        "full_name": repo.get("fullName"),
        "chunk_type": chunk_type,
        "source_url": source_url,
        "sha": sha,
        "pushed_at": repo.get("pushedAt"),
        "language": repo.get("language"),
        "category": repo.get("category"),
        "license": repo.get("license"),
        "platform": repo.get("platform"),
        "stars": repo.get("stars"),
        "pool_type": repo.get("poolType"),
        "track": repo.get("track"),
        "tracks": repo.get("tracks"),
        "deploy_mode": repo.get("deployMode"),
        "catalog_version": repo.get("catalogVersion"),
        "difficulty": repo.get("difficulty"),
        "skill_kind": repo.get("skillKind"),
        "has_docker_compose": docker_compose(repo),
        "learn_score": repo.get("learnScore"),
        "in_catalog": repo.get("inCatalog") is not False,
    }
    return payload


def build_points(
    *,
    repo: dict[str, Any],
    chunks: list[Chunk],
    vectors: dict[str, list[float]],
    sha: str | None,
    source_url: str | None,
    chunk_type: str = "readme",
) -> list[ChunkPoint]:
    payload = build_payload(repo, sha, source_url, chunk_type=chunk_type)
    if chunk_type == "manifest" and chunks:
        first_line = chunks[0].content.split("\n", 1)[0].strip()
        filename = first_line.lstrip("#").strip() if first_line.startswith("#") else "manifest"
        summary = extract_manifest_summary(filename, "\n".join(chunk.content for chunk in chunks))
        payload["manifest_summary"] = summary
    points: list[ChunkPoint] = []
    for chunk in chunks:
        vector = vectors.get(chunk.chunk_hash)
        if not vector:
            continue
        points.append(
            ChunkPoint(
                repo_id=int(payload["repo_id"]),
                full_name=str(payload.get("full_name") or ""),
                section=chunk.section,
                content=chunk.content,
                chunk_hash=chunk.chunk_hash,
                source_url=source_url or "",
                sha=sha or "",
                vector=vector,
                payload={
                    **payload,
                    "section": chunk.section,
                    "content": chunk.content,
                    "chunk_hash": chunk.chunk_hash,
                },
            )
        )
    return points


def _contextual_chunks(
    chunks: list[Chunk], repo: dict[str, Any]
) -> tuple[list[Chunk], dict[str, str]]:
    """Create embedding-only chunks and map their cache keys back to original hashes."""
    contextual: list[Chunk] = []
    key_map: dict[str, str] = {}
    full_name = str(repo.get("fullName") or repo.get("full_name") or "")
    for chunk in chunks:
        text = contextual_embedding_text(chunk, repo)
        key = hashlib.sha256(f"{full_name}\n{chunk.chunk_hash}\n{text}".encode()).hexdigest()[:32]
        contextual.append(Chunk(chunk.section, text, estimate_tokens(text), key))
        key_map[key] = chunk.chunk_hash
    return contextual, key_map


async def index_readme(
    settings: Settings,
    vector_store: VectorStore,
    embedding_cache: EmbeddingCache,
    *,
    repo: dict[str, Any],
    content: str,
    sha: str | None,
    source_url: str | None,
    chunk_type: str = "readme",
) -> int:
    repo_id = int(repo.get("repoId") or repo.get("id") or 0)
    if not repo_id:
        raise ValueError("仓库缺少 repoId")

    if not index_visible(settings, repo):
        await vector_store.delete_repo(repo_id)
        return 0
    if settings.catalog_index_target_version is not None:
        repo = {**repo, "inCatalog": True}
    only_summary = summary_only(settings, repo)
    if only_summary and chunk_type != "repo_summary":
        return 0
    if chunk_type == "repo_summary":
        text = " ".join(content.split())[:SUMMARY_LIMIT]
        chunks = [summary_chunk(text)] if text else []
    else:
        chunks = chunk_markdown(
            content,
            target_tokens=settings.index_chunk_target_tokens,
            min_tokens=settings.index_chunk_min_tokens,
            max_tokens=settings.index_chunk_max_tokens,
            overlap_tokens=settings.index_chunk_overlap_tokens,
        )
    if not chunks:
        await vector_store.delete_repo(repo_id, chunk_type=chunk_type)
        logger.info(
            "document_empty",
            repo=repo.get("fullName"),
            repo_id=repo_id,
            chunk_type=chunk_type,
        )
        return 0

    # 先向量化再删旧分块：embedding 失败时保留旧索引，避免把已成功索引的内容清空
    embedding_chunks, key_map = _contextual_chunks(chunks, repo)
    embedded_vectors = await embedding_cache.embed(embedding_chunks)
    vectors = {key_map[key]: vector for key, vector in embedded_vectors.items() if key in key_map}
    points = build_points(
        repo=repo,
        chunks=chunks,
        vectors=vectors,
        sha=sha,
        source_url=source_url,
        chunk_type=chunk_type,
    )
    if not points:
        logger.warning(
            "document_embedding_empty",
            repo=repo.get("fullName"),
            repo_id=repo_id,
            chunk_type=chunk_type,
        )
        return 0
    # A move to trending also retires any previous README and manifest points.
    await vector_store.delete_repo(repo_id, chunk_type=None if only_summary else chunk_type)
    count = await vector_store.upsert_chunks(points)
    logger.info(
        "repo_indexed",
        repo=repo.get("fullName"),
        chunks=len(chunks),
        points=count,
        chunk_type=chunk_type,
    )
    return count
