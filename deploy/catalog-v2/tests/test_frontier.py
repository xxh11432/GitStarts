from datetime import timedelta
import hashlib
import unittest

from collector.import_frontier import frontier_row, render
from collector.rules import classify
from tests.test_catalog import DAY, fixture


class FrontierTests(unittest.TestCase):
    def setUp(self):
        row, _ = classify(fixture(), DAY)
        row.update(
            pool_type="frontier",
            description_zh="小型 RAG 应用",
            description_zh_hash=hashlib.sha256(row["description"].encode()).hexdigest(),
            stars=100000,
        )
        self.row = row
        self.rows = [dict(row, full_name=f"org/repo{i}") for i in range(100)]

    def test_snapshot_boundary(self):
        for age, week in [(0, 700000), (90, 7778), (91, None)]:
            self.row["created_at"] = (DAY - timedelta(days=age)).isoformat()
            row = frontier_row(self.row, DAY)
            self.assertEqual(row["star_delta_7d"], week)
            self.assertEqual(row["delta_source"], "estimated" if week else "pending")
            self.assertIsNone(row["star_delta_30d"])
            self.assertEqual(row["in_catalog"], 1)
            self.assertIsNone(row["track"])

    def test_reject_invalid_artifact(self):
        for patch in [
            {"disabled": True},
            {"description_zh_hash": "wrong"},
            {"full_name": "ORG/REPO1"},
            {"pool_type": "skill"},
            {"pushed_at": "2026-11-20"},
            {"language": None},
        ]:
            with self.assertRaises(ValueError):
                render([dict(self.row, **patch), *self.rows[1:]], DAY)

    def test_staging_and_hidden_only_update(self):
        self.rows[0]["homepage"] = "'; SELECT 55; --"
        dry = render(self.rows, DAY)
        self.assertNotIn("SELECT 55", dry)
        self.assertNotIn("UPDATE repositories", dry)
        self.assertNotIn("INSERT INTO repositories", dry)
        self.assertIn("WHERE r.in_catalog=1", dry)
        self.assertTrue(dry.endswith("ROLLBACK;"))
        sql = render(self.rows, DAY, apply=True)
        self.assertEqual(sql.count("WHERE r.in_catalog=0 AND"), 2)
        self.assertEqual(sql.count("WHERE r.id IS NULL AND"), 2)
        self.assertNotIn("r.id=", sql)
        self.assertTrue(sql.endswith("COMMIT;"))
