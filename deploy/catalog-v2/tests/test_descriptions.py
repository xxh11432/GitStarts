import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from collector.translate_descriptions import translate, source_hash


def response(data):
    result = MagicMock()
    result.json.return_value = {"choices": [{"message": {"content": json.dumps(data)}}]}
    return result


class Descriptions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "catalog_v2.jsonl"
        self.output = Path(temp.name) / "catalog_v2.zh.jsonl"
        self.rows = [
            {"full_name": "a/1", "description": "  中文工具  "},
            {"full_name": "a/2", "description": "A CLI"},
            {"full_name": "a/3", "description": "MCP server"},
            {"full_name": "a/4", "description": "A test"},
        ]
        self.write()

    def write(self):
        self.source.write_text(
            "".join(json.dumps(row) + "\n" for row in self.rows), encoding="utf8"
        )

    @patch("collector.translate_descriptions.httpx.Client")
    def test_dry_run_and_local_copy(self, client):
        translate(self.source, self.output)
        self.assertFalse(self.output.exists())
        with self.assertRaises(ValueError):
            translate(self.source, self.source, apply=True)
        self.rows = self.rows[:1]
        self.write()
        translate(self.source, self.output, apply=True)
        client.assert_not_called()
        row = json.loads(self.output.read_text(encoding="utf8"))
        self.assertEqual(row["description_zh"], "中文工具")
        self.assertEqual(row["description_zh_hash"], source_hash("中文工具"))
        self.assertEqual(row["description"], "  中文工具  ")

    @patch.dict(
        os.environ,
        LLM_BASE_URL="https://example.test/v1",
        LLM_API_KEY="dummy",
        LLM_CHAT_MODEL="model",
    )
    @patch("collector.translate_descriptions.time.sleep")
    @patch("collector.translate_descriptions.httpx.Client")
    def test_resume_after_invalid_batch_and_retranslate_only_changes(
        self, client, sleep
    ):
        post = client.return_value.__enter__.return_value.post
        post.side_effect = [
            response({"2": "一个 CLI", "3": "MCP 服务"}),
            response({"77": "错误编号"}),
            response([{"repoId": 4, "descriptionZh": "测试"}]),
            response({"2": "更新的 CLI"}),
        ]
        original = self.source.read_bytes()
        with self.assertRaises(ValueError):
            translate(self.source, self.output, apply=True, batch_size=2)
        self.assertTrue(self.output.exists())
        translate(self.source, self.output, apply=True)
        translate(self.source, self.output, apply=True)
        self.assertEqual(post.call_count, 3)
        self.assertEqual(self.source.read_bytes(), original)
        self.rows[1]["description"] = "Updated CLI"
        self.write()
        translate(self.source, self.output, apply=True)
        request = post.call_args.kwargs["json"]
        self.assertEqual(
            json.loads(request["messages"][1]["content"]),
            [{"repoId": 2, "description": "Updated CLI"}],
        )
        rows = list(
            map(json.loads, self.output.read_text(encoding="utf8").splitlines())
        )
        self.assertEqual(
            [r["description_zh"] for r in rows],
            ["中文工具", "更新的 CLI", "MCP 服务", "测试"],
        )
        for item in rows:
            self.assertEqual(
                item["description_zh_hash"], source_hash(item["description"])
            )

    def test_cutover_and_rollback_guard_source(self):
        root = Path(__file__).resolve().parents[1]
        cutover = (root / "03_cutover_v2.sql").read_text(encoding="utf8")
        self.assertIn("s.description_zh_hash=SHA2(", cutover)
        self.assertIn("description_zh_hash<>SHA2(", cutover)
        rollback = (root / "04_rollback_v1.sql").read_text(encoding="utf8")
        for field in ("description_zh", "description_zh_hash", "description_zh_at"):
            self.assertIn(f"r.{field}=b.{field}", rollback)
