import json
from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from collector import rules
from collector.collect import select, audit, write_bundle, QUOTAS, group
from collector.github_client import probe_query, queries
from collector.import_stage import STAGE, SHADOW, STAGE_SQL, SHADOW_SQL, validate, prepare, load, overlay

DAY = date(2026, 12, 25)


def fixture(**overrides):
    r = dict(
        full_name="alice/runtime-demo",
        language="Python",
        language_count=1,
        description="Build a small RAG app in Python",
        topics=["rag"],
        sources=["agent"],
        pushed_at="2026-12-20T00:00:00Z",
        created_at="2026-12-01T00:00:00Z",
        readme="Quick start\n" + "demo " * 300,
        readme_bytes=1512,
        stars=1000,
        license="MIT",
        archived=False,
        disabled=False,
        is_fork=False,
        is_template=False,
        size_kb=2500,
        files=[
            "compose.yaml",
            "Dockerfile",
            "pyproject.toml",
            ".env.example",
            "tests",
            "Makefile",
        ],
        forks=100,
        watchers=1000,
        open_issues=5,
        default_branch="main",
        homepage=None,
        latest_release_tag=None,
        latest_release_at=None,
    )
    r.update(overrides)
    return r


def bundle():
    rows = []
    for key, count in QUOTAS.items():
        files = fixture()["files"]
        if key == "skill":
            files.append("SKILL.md")
        descriptions = {
            "agent": "Build a small RAG app in Python",
            "backend": "Run a standalone API server",
            "fullstack": "Full-stack inventory web app with authentication",
            "skill": "Install a Claude Code skill",
            "trending": "New desktop audio editor",
        }
        r = rules.classify(
            fixture(
                sources=[key], files=files, topics=[key], description=descriptions[key]
            ),
            DAY,
        )[0]
        for i in range(count):
            rows.append(
                dict(
                    r,
                    full_name="a/a" if key == "agent" and not i else f"demo/{key}-{i}",
                )
            )
    return rows


class Rules(unittest.TestCase):
    def test_word_boundaries(self):
        for term in (
            "container",
            "train",
            "email",
            "main",
            "detail",
            "chain",
            "available",
            "contain",
            "chair",
            "build",
            "emailing",
        ):
            self.assertEqual(
                "其他", rules.categorize(fixture(description=term, topics=[]))
            )

    def test_lists(self):
        for name in (
            "free-programming-books",
            "developer-roadmap",
            "awesome",
            "coding-interview-university",
            "awesome_selfhosted",
            "papers",
            "ebooks",
            "public-apis",
        ):
            r = fixture(full_name="org/" + name, topics=["ai", "backend"])
            self.assertEqual("其他", rules.categorize(r))
            self.assertIsNone(rules.classify(r, DAY)[0])

    def test_labels(self):
        self.assertEqual(
            "后端开发", rules.categorize(fixture(topics=["fastapi"], description="ai"))
        )
        self.assertEqual("AI Agent", rules.categorize(fixture(topics=["ai"])))
        self.assertEqual("Agent Skill", rules.categorize(fixture(pool_type="skill")))
        self.assertEqual("全栈开发", rules.categorize(fixture(track="fullstack")))

    def test_slugs(self):
        self.assertEqual(
            [
                rules.slugify(k)
                for k in [
                    "C",
                    "C++",
                    "C#",
                    "F#",
                    "Objective-C",
                    "Shell",
                    "Jupyter Notebook",
                ]
            ],
            [
                "c",
                "cpp",
                "csharp",
                "fsharp",
                "objective-c",
                "shell",
                "jupyter-notebook",
            ],
        )

    def test_topics(self):
        self.assertEqual(
            rules.topics(
                [
                    "AI-agent",
                    "agents",
                    "agent",
                    "selfhosted",
                    "self-hosted",
                    "hacktoberfest",
                    "golang",
                ]
            ),
            ["ai-agents", "go", "self-hosted"],
        )

    def test_blocked(self):
        for term in [
            ".cursor/rules",
            "cursor-rules",
            "CursorRules",
            ".cursorrules",
            "Dify-Workflow",
            "dify 工作流",
            "dify workflow pack",
            "公益中转",
            "签到福利",
            "账号拼车",
            "免费额度",
        ]:
            for r in (
                fixture(files=["SKILL.md", term]),
                fixture(description=term, topics=["agent-skills"]),
                fixture(readme=term + "x" * 500, files=["SKILL.md"]),
            ):
                self.assertIsNone(rules.skill_kind(r), term)
                self.assertIsNone(rules.classify(r, DAY)[0], term)

    def test_skill_promotions(self):
        for term in (
            "赞助商提供 API 中转服务",
            "模型网关充值优惠",
            "sponsored AI API gateway",
            "Providing API relay for major models",
            "推广码",
            "优惠码",
            "公益站",
            "自营代充",
            "成品号",
            "卖号",
            "防封实战",
            "Claude account safety and risk",
        ):
            for field in ("description", "readme"):
                with self.subTest(term=term, field=field):
                    raw = fixture(
                        sources=["skill"],
                        files=["SKILL.md"],
                        **{field: term + " " * 3 + "demo " * 100},
                    )
                    self.assertIsNone(rules.skill_kind(raw))
                    self.assertIsNone(rules.classify(raw, DAY)[0])

    def test_gateway_documentation(self):
        for text in (
            "Self-host the API gateway on localhost",
            "配置自托管模型网关",
            "MCP server with local API relay",
        ):
            raw = fixture(sources=["skill"], description=text, topics=["mcp-server"])
            self.assertEqual("mcp_server", rules.classify(raw, DAY)[0]["skill_kind"])

    def test_esoteric_skills(self):
        for term in (
            "nihaixia",
            "nihaisha-nishi-tcm",
            "中医",
            "紫微斗数",
            "风水",
            "八字",
            "算命",
            "divination",
            "feng shui",
        ):
            raw = fixture(description=term, sources=["skill"], files=["SKILL.md"])
            self.assertEqual((None, "esoteric"), rules.classify(raw, DAY))

    def test_ambiguous_trending_provenance(self):
        for text in (
            "adapted from a trending project",
            "Mirror. Create issues/pr at upstream",
        ):
            self.assertEqual(
                (None, "unverified_mirror"),
                rules.classify(fixture(sources=["trending"], description=text), DAY),
            )
        raw = fixture(
            sources=["trending"],
            description="Mobile application for managing projects",
            files=["requirements.txt"],
            readme="docs/assets/banner.svg - Essential Tutorial Docs" + " demo" * 100,
        )
        self.assertEqual((None, "unverified_mirror"), rules.classify(raw, DAY))
        raw["readme"] = "Essential Tutorial Docs" + " demo" * 100
        self.assertEqual("trending", rules.classify(raw, DAY)[0]["pool_type"])

    def test_primary_deliverable(self):
        cases = {
            "agent": [
                "Web crawler for LLM agents",
                "Scripted chatbot component",
                "Reinforcement learning framework",
                "RL training toolkit",
                "Agent coding guidelines",
                "Commercial data API client for agents",
                "Coding agent API traffic viewer",
                "Agent remote access plugin",
            ],
            "backend": [
                "Rust client bindings for NATS",
                "Kubernetes database operator",
                "Serverless plugin for custom domains",
                "后台管理系统的前端模块",
                "Express middleware",
                "Redis client",
                "Static scanner for backend services",
                "Cryptographic framework for storage",
                "OpenAPI schema generation",
            ],
            "fullstack": [
                "Full-stack testing PHP framework",
                "Mock for PrismaClient",
                "Next.js portfolio",
                "Frontend-only project",
                "Full-stack guide",
                "Object generator for testing",
                "React 前端项目",
                "Static landing page",
                "Component based web UIs for Rails",
                "Virtual machine in WebAssembly",
            ],
        }
        for track, descriptions in cases.items():
            for desc in descriptions:
                with self.subTest(track=track, desc=desc):
                    raw = fixture(sources=[track], topics=[track], description=desc)
                    self.assertIsNone(rules.classify(raw, DAY)[0])

    def test_embedded_sdk_needs_a_client(self):
        raw = fixture(
            sources=["fullstack"],
            description="Embedded billing integration",
            topics=["saas", "sdk"],
            files=["package.json", "packages"],
        )
        self.assertIsNone(rules.classify(raw, DAY)[0])
        raw["files"].extend(["frontend", "backend"])
        self.assertEqual("fullstack", group(rules.classify(raw, DAY)[0]))

    def test_archived_agent_and_generic_bot(self):
        for text in (
            "# Archived reference",
            "This project is no longer maintained",
            "This repository has been archived",
            "It is not maintained.",
        ):
            raw = fixture(readme=text + "\n" + "demo " * 100)
            self.assertIsNone(rules.classify(raw, DAY)[0])
        for desc in (
            "Cross-platform chatbot framework",
            "Library for Ollama",
            "Generic bot framework",
        ):
            raw = fixture(description=desc, topics=["chatbot", "ollama"])
            self.assertIsNone(rules.classify(raw, DAY)[0])
        raw = fixture(description="LLM chatbot framework with MCP tools", topics=[])
        self.assertEqual("agent", group(rules.classify(raw, DAY)[0]))

    def test_service_evidence(self):
        for desc in (
            "Cross-platform keyring interface",
            "Utility library for login",
            "Access library",
            "Third party login library",
            "Client bindings for Redis",
            "Triton backend for ONNX",
            "Model adapter module",
            "Django push messaging extension",
            "Rails push notifications",
            "WASM frontend framework",
        ):
            with self.subTest(desc=desc):
                raw = fixture(sources=["backend"], topics=["backend"], description=desc)
                self.assertIsNone(rules.classify(raw, DAY)[0])
        raw = fixture(
            description="Utilities",
            sources=["backend"],
            topics=["spring-boot"],
            files=["pom.xml"],
        )
        self.assertIsNone(rules.classify(raw, DAY)[0])
        raw["description"] = "Inventory"
        self.assertIsNone(rules.classify(raw, DAY)[0])
        for signal in (
            "server",
            "cmd",
            "api",
            "src/main",
            "Dockerfile",
            "compose.yaml",
        ):
            item = dict(raw, files=["pom.xml", signal])
            self.assertEqual("backend", group(rules.classify(item, DAY)[0]), signal)
        raw["description"] = "A standalone REST API"
        self.assertEqual("backend", group(rules.classify(raw, DAY)[0]))

    def test_separate_backend_and_lite_template(self):
        raw = fixture(
            sources=["fullstack"],
            topics=["fullstack"],
            files=["package.json", "app"],
            description="Full-stack ecommerce site",
        )
        for text in ("配套后端代码仓库地址", "The backend is in a separate repository"):
            self.assertIsNone(rules.classify(dict(raw, readme=text), DAY)[0])
        raw["description"] = "Lite Next.js SaaS starter"
        self.assertIsNone(rules.classify(raw, DAY)[0])
        raw["files"].append("prisma")
        self.assertEqual("fullstack", group(rules.classify(raw, DAY)[0]))

    def test_backend_prefers_combined_evidence(self):
        strong = fixture(
            sources=["backend"],
            topics=[],
            description="REST API",
            stars=100,
            files=["server", "go.mod", "Dockerfile"],
        )
        weak = fixture(
            sources=["backend"],
            topics=[],
            description="Admin platform",
            full_name="alice/dashboard",
            files=["go.mod", "tests"],
        )
        rows, _ = select([weak, strong], DAY, {"backend": 1})
        self.assertEqual(strong["full_name"], rows[0]["full_name"])

    def test_cross_query_evidence(self):
        raw = fixture(sources=["skill"], description="An AI agent with tool calling")
        self.assertEqual("agent", group(rules.classify(raw, DAY)[0]))
        raw = fixture(
            sources=["fullstack"],
            description="Standalone backend API server",
            topics=[],
            files=["server", "go.mod"],
        )
        self.assertEqual("backend", group(rules.classify(raw, DAY)[0]))
        raw = fixture(
            sources=["fullstack"],
            description="Inventory",
            topics=[],
            files=["backend", "frontend", "package.json"],
        )
        self.assertEqual("fullstack", group(rules.classify(raw, DAY)[0]))
        raw["files"] = ["package.json", "next.config.js"]
        self.assertIsNone(rules.classify(raw, DAY)[0])

    def test_skill_types(self):
        for expected, files, topics in [
            ("single_skill", ["SKILL.md"], []),
            ("skill_pack", ["skills"], ["claude-skills"]),
            ("mcp_server", ["package.json"], ["mcp-server"]),
            ("coding_harness", [".claude-plugin"], ["claude-code"]),
        ]:
            r = rules.classify(
                fixture(files=files, topics=topics, sources=["skill"], stars=50), DAY
            )[0]
            self.assertEqual(r["skill_kind"], expected)

    def test_skill_requirements(self):
        for args in (
            dict(readme="short"),
            dict(stars=49),
            dict(files=["server.json"]),
            dict(pushed_at="2025-12-01"),
        ):
            self.assertIsNone(
                rules.classify(
                    fixture(sources=["skill"], **{"files": ["SKILL.md"], **args}), DAY
                )[0]
            )

    def test_star_bounds(self):
        for stars, compose, ok in (
            (79, True, False),
            (80, False, True),
            (30000, False, True),
            (30001, False, False),
            (30001, True, True),
            (50000, True, True),
            (50001, True, False),
        ):
            row = fixture(
                stars=stars,
                files=["go.mod"] + (["docker-compose.yml"] if compose else []),
            )
            self.assertEqual(rules.classify(row, DAY)[0] is not None, ok)

    def test_quality_gates(self):
        for arg in (
            dict(size_kb=99),
            dict(size_kb=153601),
            dict(files=[]),
            dict(language="Markdown"),
            dict(is_fork=True),
            dict(archived=True),
            dict(disabled=True),
            dict(pushed_at="2026-01-01"),
            dict(is_template=True, readme="none"),
            dict(full_name="apache/demo"),
        ):
            self.assertIsNone(rules.classify(fixture(**arg), DAY)[0])
        self.assertIsNotNone(rules.classify(fixture(is_template=True), DAY)[0])

    def test_signals(self):
        r = rules.classify(fixture(), DAY)[0]
        self.assertEqual(rules.local_score(r), 35)
        self.assertTrue(all(r["local_signals"].values()))
        self.assertEqual(len(r["local_signals"]), 6)
        self.assertFalse(
            rules.local_signals([], "a" * 8192 + "installation")["has_readme_setup"]
        )
        self.assertTrue(rules.local_signals(["src/test"], "部署")["has_tests"])

    def test_formula(self):
        r = rules.classify(fixture(), DAY)[0]
        self.assertEqual(100, r["learn_score"])
        for stars, score in [
            (80, 7),
            (200, 12),
            (500, 15),
            (5000, 15),
            (12000, 12),
            (20000, 8),
            (30000, 4),
            (30001, 1),
        ]:
            self.assertEqual(85 + score, rules.learn_score(dict(r, stars=stars)))
        for size, score in [(100, 3), (300, 14), (1024, 20), (30721, 15), (81921, 8)]:
            self.assertEqual(80 + score, rules.learn_score(dict(r, size_kb=size)))
        for age, score in [(30, 15), (90, 12), (180, 8), (365, 4), (366, 0)]:
            self.assertEqual(85 + score, rules.learn_score(dict(r, inactive_days=age)))
        weak = fixture(
            full_name="alice/rag",
            files=["go.mod"],
            readme="",
            readme_bytes=0,
            description="",
            license="NOASSERTION",
        )
        self.assertEqual(6 + 20 + 15 + 15, rules.classify(weak, DAY)[0]["learn_score"])

    def test_difficulty(self):
        self.assertEqual("beginner", rules.difficulty(fixture()))
        self.assertEqual("intermediate", rules.difficulty(fixture(language_count=2)))
        self.assertEqual("advanced", rules.difficulty(fixture(topics=["multi-agent"])))
        self.assertEqual("advanced", rules.difficulty(fixture(size_kb=40961)))

    def test_deploy_mode(self):
        for files, expected in [
            (["compose.yml"], "docker-compose"),
            (["Dockerfile"], "docker"),
            (["go.mod"], "local-dev"),
            (["go.mod", "cmd"], "local-cli"),
            (["cmd", "Dockerfile"], "hybrid"),
        ]:
            self.assertEqual(
                expected, rules.classify(fixture(files=files), DAY)[0]["deploy_mode"]
            )

    def test_dedup_and_delta(self):
        rows, _ = select(
            [fixture(sources=["trending"]), fixture(full_name="ALICE/runtime-demo")],
            DAY,
        )
        self.assertEqual(len(rows), 1)
        self.assertEqual((group(rows[0]), rows[0]["is_hot_featured"]), ("agent", 1))
        self.assertEqual(rows[0]["star_delta_7d"], 292)
        self.assertEqual(rows[0]["delta_source"], "estimated")
        old = rules.classify(fixture(created_at="2025-01-01"), DAY)[0]
        self.assertEqual(old["delta_source"], "pending")
        self.assertIsNone(old["star_delta_7d"])


class Pipeline(unittest.TestCase):
    def test_api(self):
        self.assertEqual(set(QUOTAS), {g for g, q, p in queries(DAY)})
        self.assertEqual(50, probe_query(["org/demo"] * 50).count(":repository("))
        with self.assertRaises(ValueError):
            probe_query(["org/demo"] * 51)

    def test_audit(self):
        rows = bundle()
        validate(rows)
        report = audit(rows, {}, DAY, {"a/a"})
        self.assertEqual(report["baseline_overlap"], 1)
        self.assertEqual(len(report["samples"]), 100)
        with tempfile.TemporaryDirectory(dir=".") as path:
            write_bundle(Path(path), rows, report)
            self.assertEqual(
                len(
                    (Path(path) / "catalog_v2.jsonl")
                    .read_text(encoding="utf8")
                    .splitlines()
                ),
                3000,
            )

    def test_invalid_batch(self):
        with self.assertRaises(ValueError):
            validate([])
        with self.assertRaises(ValueError):
            validate(bundle() + bundle()[:1])

    def test_dry_sql(self):
        stage, shadow = prepare(bundle()[0], False)
        self.assertEqual(stage[-1], "pending")
        self.assertEqual(json.loads(stage[-2])["in_catalog"], 0)
        self.assertEqual(len(stage), STAGE_SQL.count("%s"))
        self.assertEqual(len(shadow), SHADOW_SQL.count("%s"))
        updates = SHADOW_SQL.split("ON DUPLICATE KEY UPDATE ")[1].split(",")
        for field in (
            "catalog_version", "pool_type", "track", "tracks", "skill_kind",
            "difficulty", "deploy_mode", "learn_score", "has_docker_compose",
        ):
            self.assertIn(f"{field}=new.{field}", updates)
        protected = {"id", "full_name", "in_catalog", "description", "repo_summary", "docs_indexed_at"}
        self.assertFalse(protected.intersection(u.split("=")[0] for u in updates))

    def test_enriched_import_keeps_audited_fields(self):
        row = bundle()[0]
        stage, shadow = prepare(row, True)
        self.assertIsNone(stage[STAGE.index("description_zh")])
        self.assertIsNone(shadow[SHADOW.index("description_zh_at")])
        with self.assertRaises(ValueError):
            overlay([row], [{**row, "stars": 999999}])
        with self.assertRaises(ValueError):
            overlay([row], [])
        overlay([row], [{**row, "description_zh": "构建 RAG 应用"}])
        stage, shadow = prepare(row, True)
        self.assertEqual(stage[STAGE.index("description_zh")], "构建 RAG 应用")
        self.assertEqual(len(shadow[SHADOW.index("description_zh_hash")]), 64)
        self.assertIsNotNone(shadow[SHADOW.index("description_zh_at")])
        self.assertEqual(shadow[SHADOW.index("description")], row["description"])
        with self.assertRaises(ValueError):
            prepare({**row, "description_zh_hash": "stale"}, True)

    def test_shadow_rejects_incomplete_or_stale_ids(self):
        db = MagicMock()
        cur = db.cursor.return_value.__enter__.return_value
        for counts in ((2999, 2999), (3000, 2999), (3001, 3000)):
            cur.fetchone.side_effect = [("staging",), (3000,), counts]
            with self.assertRaisesRegex(ValueError, "Shadow IDs"):
                load(db, [prepare(bundle()[0], True)], "{}", True, True, 50, 200)
        db.commit.assert_not_called()

    @patch("collector.import_stage.time.sleep")
    def test_pacing(self, sleep):
        db = MagicMock()
        cur = db.cursor.return_value.__enter__.return_value
        cur.fetchone.side_effect = [("staging",), ("staging",), (3000,), (3000, 3000)]
        load(db, [prepare(bundle()[0], True)] * 51, "{}", True, True, 50, 200)
        self.assertEqual(db.commit.call_count, 2)
        sleep.assert_called_once_with(0.2)

    def test_schema(self):
        root = Path(__file__).resolve().parents[1]
        sql = (root / "01_expand_schema.sql").read_text(encoding="utf8")
        self.assertIn(
            sql[sql.index("-- Catalog V2") :].strip(),
            (root.parent / "init.sql").read_text(encoding="utf8"),
        )
        self.assertNotIn("ADD COLUMN IF NOT EXISTS", sql)
        for path in root.glob("*.sql"):
            text = path.read_text(encoding="utf8")
            self.assertEqual(text.count("("), text.count(")"), path)
