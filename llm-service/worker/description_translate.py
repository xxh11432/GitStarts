"""Batched Chinese descriptions, independent of README indexing and translation."""

import asyncio
import time
from typing import Any

import httpx
import structlog

from app.clients.backend import BackendClient, BackendError
from app.core.config import Settings
from worker.description_format import parse_response, plan, request_body
from worker.index import index_visible

logger = structlog.get_logger("description_translate")


class DescriptionTranslator:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._next_call = 0.0

    async def _translate(self, sources: dict[int, str]) -> dict[int, str]:
        settings = self.settings
        if not settings.llm_api_key:
            raise ValueError("description translation requires LLM_API_KEY")
        delay = self._next_call - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)
        self._next_call = time.monotonic() + 1.0
        body = request_body(settings.llm_chat_model, sources)
        if settings.llm_thinking_mode != "auto":
            body["thinking"] = {"type": settings.llm_thinking_mode}
        async with httpx.AsyncClient(timeout=settings.llm_timeout_seconds) as client:
            response = await client.post(
                f"{settings.llm_base_url.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {settings.llm_api_key}"},
                json=body,
            )
            response.raise_for_status()
            return parse_response(response.json(), sources)

    async def backfill(self, items: list[dict[str, Any]], backend: BackendClient) -> None:
        pending: dict[int, str] = {}
        translations: dict[int, str] = {}
        hashes: dict[int, str] = {}
        for item in items:
            repo_id = item.get("repoId")
            if not repo_id or not index_visible(self.settings, item):
                continue
            source = (item.get("description") or "").strip()
            task = plan(source, item.get("descriptionZhHash"))
            if task is None:
                continue
            hashes[repo_id], local = task
            if local is not None:
                translations[repo_id] = local
            else:
                pending[repo_id] = source

        size = self.settings.description_translate_batch_size
        keys = list(pending)
        for start in range(0, len(keys), size):
            batch = {key: pending[key] for key in keys[start : start + size]}
            try:
                translations.update(await self._translate(batch))
            except (httpx.HTTPError, ValueError) as exc:
                # Unwritten hashes are naturally retried on the next index pass.
                logger.warning(
                    "description_batch_failed", count=len(batch), error=type(exc).__name__
                )
        for key, text in translations.items():
            try:
                await backend.update_repo_description_zh(key, text, hashes[key])
            except BackendError:
                logger.warning("description_write_failed", repo_id=key)
