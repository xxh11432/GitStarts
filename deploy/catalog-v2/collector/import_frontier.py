"""Emit a reviewed frontier import for the MySQL CLI. Dry run is the default."""

import argparse
from datetime import date, datetime, timezone
import json
import math
from pathlib import Path
import re

from .import_stage import SHADOW, prepare
from .rules import listing

COLUMNS = SHADOW + [
    "archived",
    "disabled",
    "exclude_reason",
    "last_snapshot_date",
    "heat_score",
    "synced_at",
    "repo_summary",
    "summary_generated_at",
]


def frontier_row(repo, today):
    name = repo["full_name"]
    age = (today - date.fromisoformat(repo["created_at"][:10])).days
    idle = (today - date.fromisoformat(repo["pushed_at"][:10])).days
    if (
        not re.fullmatch(r"[\w.-]+/[\w.-]+", name, re.ASCII)
        or repo["pool_type"] != "frontier"
        or repo["catalog_version"] != 2
        or any(repo[k] for k in ("archived", "disabled", "is_fork", "is_template"))
        or (repo.get("language") or "").lower() in ("", "markdown", "tex")
        or listing(repo)
        or not 0 <= idle <= 30
        or age < 0
        or repo["stars"] <= 0
        or not 0 <= repo["learn_score"] <= 100
        or not repo.get("description_zh_hash")
    ):
        raise ValueError("Invalid frontier repository: " + name)
    _, values = prepare(repo, approved=True)
    row = dict(zip(SHADOW, values, strict=True))
    if row["description_zh_hash"] != repo["description_zh_hash"]:
        raise ValueError("Missing or stale translation: " + name)
    # Match SnapshotService.calculate, including Java's positive round-half-up.
    stars = row["stars"]
    week = math.floor(stars * 7 / max(1, age) + 0.5) if age <= 90 else None
    row.update(
        in_catalog=1,
        archived=0,
        disabled=0,
        exclude_reason=None,
        track=None,
        tracks="[]",
        skill_kind=None,
        is_hot_featured=0,
        last_snapshot_date=None,
        star_delta_7d=week,
        star_delta_30d=None,
        delta_source="estimated" if week is not None else "pending",
        velocity_score=math.floor(math.log10(1 + (week or 0)) * 70 + 0.5),
        heat_score=math.floor(math.log10(stars + 1) * 100 + 0.5),
        synced_at=datetime.now(timezone.utc).replace(tzinfo=None),
        repo_summary=None,
        summary_generated_at=None,
    )
    return row


def literal(value):
    # Keep all user-sourced data out of SQL syntax, independent of sql_mode.
    if value is None:
        return "NULL"
    if type(value) is int:
        return str(value)
    return "CONVERT(X'" + str(value).encode().hex() + "' USING utf8mb4)"


def render(repos, today, apply=False):
    if len(repos) != 100 or len({r["full_name"].lower() for r in repos}) != 100:
        raise ValueError("Expected 100 distinct reviewed names")
    rows = [frontier_row(r, today) for r in repos]
    fields = ",".join(COLUMNS)
    # Both tables disappear on disconnect. A failed CHECK aborts the batch client.
    statements = [
        "CREATE TEMPORARY TABLE incoming LIKE repositories",
        "CREATE TEMPORARY TABLE checks_ok (ok INT NOT NULL CHECK (ok=1))",
    ]
    for start in (0, 50):
        batch = rows[start : start + 50]
        values = ",".join(
            f"({ordinal}," + ",".join(literal(row[k]) for k in COLUMNS) + ")"
            for ordinal, row in enumerate(batch, start + 1)
        )
        statements.append(f"INSERT INTO incoming (id,{fields}) VALUES {values}")
    statements += [
        "START TRANSACTION",
        "INSERT INTO checks_ok SELECT COUNT(*)=0 FROM repositories "
        "WHERE in_catalog=1 AND pool_type='frontier'",
        "SELECT COUNT(*) AS reviewed, COUNT(r.id) AS reuse_ids, "
        "SUM(r.id IS NULL) AS new_ids FROM incoming i LEFT JOIN repositories r USING(full_name)",
        "INSERT INTO checks_ok SELECT COUNT(*)=0 FROM repositories r "
        "JOIN incoming i USING(full_name) WHERE r.in_catalog=1",
    ]
    if apply:
        assignments = ",".join(f"r.{key}=i.{key}" for key in COLUMNS)
        for start in (1, 51):
            batch = f"i.id BETWEEN {start} AND {start + 49}"
            statements += [
                "UPDATE repositories r JOIN incoming i USING(full_name) "
                f"SET {assignments} WHERE r.in_catalog=0 AND {batch}",
                f"INSERT INTO repositories ({fields}) SELECT "
                + ",".join(f"i.{key}" for key in COLUMNS)
                + " FROM incoming i LEFT JOIN repositories r USING(full_name) "
                + f"WHERE r.id IS NULL AND {batch}",
            ]
        statements += [
            "INSERT INTO checks_ok SELECT COUNT(*)=100 FROM repositories r "
            "JOIN incoming i USING(full_name) WHERE r.in_catalog=1 "
            "AND r.catalog_version=2 AND r.pool_type='frontier'",
            "COMMIT",
        ]
    else:
        statements.append("ROLLBACK")
    return ";\n".join(statements) + ";"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    with args.input.open(encoding="utf8") as stream:
        print(
            render(
                list(map(json.loads, stream)),
                datetime.now(timezone.utc).date(),
                args.apply,
            )
        )


if __name__ == "__main__":
    main()
