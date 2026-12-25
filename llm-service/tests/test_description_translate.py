import json
from unittest.mock import AsyncMock, call

import pytest
import respx

from app.clients.backend import BackendClient
from app.core.config import Settings
from app.tools.repo_tools import repo_ref
from tests.test_worker_index import FakeCache, FakeEmbedding, FakeVector
from worker.description_format import parse_response, source_hash
from worker.description_translate import DescriptionTranslator
from worker.pipeline import run_index_pass


def response(content: str) -> dict:
    return {"choices": [{"message": {"content": content}}]}


def test_hash_and_ref() -> None:
    assert (
        source_hash(" abc\n") == "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )
    repo = {"description": "A CLI", "descriptionZh": "命令行工具"}
    assert repo_ref(repo) == repo
    assert "descriptionZh" not in repo_ref({"descriptionZh": None})
    assert not Settings().description_translate_enabled
    assert Settings().description_translate_batch_size == 20


async def test_local_copy_and_hash_skip_without_model() -> None:
    translator = DescriptionTranslator(Settings(llm_api_key=""))
    translator._translate = AsyncMock()
    backend = AsyncMock()
    chinese = "中文简介" * 300
    await translator.backfill(
        [
            {"repoId": 1, "description": " " + chinese},
            {"repoId": 2, "description": " hello ", "descriptionZhHash": source_hash("hello")},
            {"repoId": 3, "description": " "},
            {"repoId": 4, "description": "hidden", "inCatalog": False},
        ],
        backend,
    )
    translator._translate.assert_not_awaited()
    backend.update_repo_description_zh.assert_awaited_once_with(
        1, chinese[:1000], source_hash(chinese)
    )


async def test_batch_and_throttle(monkeypatch: pytest.MonkeyPatch) -> None:
    translator = DescriptionTranslator(
        Settings(
            llm_api_key="test",
            llm_base_url="https://model.test/v1",
            description_translate_batch_size=2,
        )
    )
    backend = AsyncMock()
    sleep = AsyncMock()
    monkeypatch.setattr("worker.description_translate.asyncio.sleep", sleep)
    rows = [{"repoId": i, "description": f"CLI {i}"} for i in range(1, 4)]
    with respx.mock() as http:
        route = http.post("https://model.test/v1/chat/completions")
        route.side_effect = [
            respx.MockResponse(
                200,
                json=response(
                    json.dumps(
                        [
                            {"repoId": 2, "descriptionZh": "CLI 二"},
                            {"repoId": 1, "descriptionZh": "CLI 一"},
                        ]
                    )
                ),
            ),
            respx.MockResponse(200, json=response(json.dumps({"3": "CLI " + "三" * 1000}))),
        ]
        await translator.backfill(rows, backend)
        assert route.call_count == 2
        first = json.loads(route.calls[0].request.content)
        assert json.loads(first["messages"][1]["content"]) == rows[:2]
    sleep.assert_awaited_once()
    backend.update_repo_description_zh.assert_has_awaits(
        [
            call(1, "CLI 一", source_hash("CLI 1")),
            call(2, "CLI 二", source_hash("CLI 2")),
            call(3, "CLI " + "三" * 996, source_hash("CLI 3")),
        ],
        any_order=True,
    )


@pytest.mark.parametrize(
    "content",
    [
        "not JSON",
        "[]",
        '{"2":"MCP"}',
        '{"1":" "}',
        '{"1":"工具"}',
        '{"1":"MCP","1":"MCP"}',
        '[{"repoId":1,"descriptionZh":"MCP"},{"repoId":1,"descriptionZh":"MCP"}]',
    ],
)
def test_reject_malformed_or_misattributed_batch(content: str) -> None:
    with pytest.raises(ValueError):
        parse_response(response(content), {1: "MCP"})


async def test_shadow_trending_even_when_readme_unchanged_and_failures_are_retryable() -> None:
    settings = Settings(
        description_translate_enabled=True,
        catalog_index_target_version=2,
        qdrant_collection="repo_chunks_v2",
        llm_api_key="test",
        llm_base_url="https://model.test",
    )
    backend = AsyncMock()
    row = {
        "repoId": 7,
        "description": "An Agent",
        "descriptionZh": "旧",
        "descriptionZhHash": "old",
        "inCatalog": False,
        "catalogVersion": 2,
        "fullName": "o/r",
        "poolType": "trending",
        "docsIndexedAt": "2026-01-01",
        "repoSummary": "Agent",
    }
    backend.list_index_repos.return_value = {
        "items": [
            row,
            {**row, "repoId": 8, "catalogVersion": 1, "inCatalog": True},
        ]
    }
    cache = FakeCache()
    cache.values["index:mode:7:repo_chunks_v2"] = "summary:trending"
    with respx.mock() as http:
        route = http.post("https://model.test/chat/completions")
        for content in ("invalid", '{"7":"一个 Agent"}'):
            route.respond(200, json=response(content))
            stats = await run_index_pass(
                settings,
                backend=backend,
                cache=cache,
                fetcher=AsyncMock(),
                vector=FakeVector(),
                embedding=FakeEmbedding(),
            )
            assert stats.skipped == 2 and stats.failed == 0
        assert route.call_count == 2
    backend.update_repo_description_zh.assert_awaited_once_with(
        7, "一个 Agent", source_hash("An Agent")
    )


async def test_write_contract() -> None:
    backend = BackendClient(Settings(backend_url="http://backend.test", internal_token="test"))
    with respx.mock() as http:
        route = http.post("http://backend.test/api/internal/repos/7/description-zh").respond(
            200, json={"id": 7}
        )
        await backend.update_repo_description_zh(7, "中文", "a" * 64)
        assert route.calls.last.request.headers["X-Internal-Token"] == "test"
        assert json.loads(route.calls.last.request.content) == {
            "descriptionZh": "中文",
            "sourceHash": "a" * 64,
        }
