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
    created = date.fromisoformat(repo["created_at"][:10])
    age = (today - created).days
    idle = (today - date.fromisoformat(repo["pushed_at"][:10])).days
    if (
        not re.fullmatch(r"[\w.-]+/[\w.-]+", name, re.ASCII)
        or repo["pool_type"] != "frontier"
        or repo["catalog_version"] != 2
        or any(repo[k] for k in ("archived", "disabled", "is_fork", "is_template"))
        or (repo.get("language") or "").lower() in ("", "markdown", "tex")
        or listing(repo)
        or not 0 <= idle <= 30
        or created < date(2025, 1, 1)
        or age < 0
        or repo["stars"] < 10000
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
    week = math.floor(stars * 7 / max(1, age) + 0.5)
    month = math.floor(stars * 30 / max(1, age) + 0.5)
    row.update(
        in_catalog=1,
        archived=0,
        disabled=0,
        exclude_reason=None,
        track=None,
        tracks="[]",
        skill_kind=None,
        is_hot_featured=1,
        last_snapshot_date=None,
        star_delta_7d=week,
        star_delta_30d=month,
        delta_source="estimated",
        velocity_score=math.floor(
            math.log10(1 + week) * 70 + math.log10(1 + month) * 30 + 0.5
        ),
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


def render(repos, today, apply=False, replace_pool=False):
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
        f"INSERT INTO checks_ok SELECT COUNT(*)={100 if replace_pool else 0} FROM repositories "
        "WHERE in_catalog=1 AND pool_type='frontier'",
        "INSERT INTO checks_ok SELECT COUNT(*)=100 FROM incoming "
        "WHERE pushed_at >= UTC_TIMESTAMP() - INTERVAL 30 DAY",
        "SELECT COUNT(*) AS reviewed, COUNT(r.id) AS reuse_ids, "
        "SUM(r.id IS NULL) AS new_ids FROM incoming i LEFT JOIN repositories r USING(full_name)",
        "INSERT INTO checks_ok SELECT COUNT(*)=0 FROM repositories r "
        "JOIN incoming i USING(full_name) WHERE r.in_catalog=1 AND r.pool_type<>'frontier'",
    ]
    if replace_pool:
        statements += [
            "SELECT SUM(i.id IS NOT NULL) AS retained, SUM(i.id IS NULL) AS retired "
            "FROM repositories r LEFT JOIN incoming i USING(full_name) "
            "WHERE r.in_catalog=1 AND r.pool_type='frontier'",
            # Keep the dossier of retained members. Use actual baseline stars independently
            # for each window, never overwrite measured changes with cold-start estimates.
            "UPDATE incoming i JOIN repositories r USING(full_name) "
            f"LEFT JOIN repo_star_snapshots w ON w.repo_id=r.id AND w.snapshot_date='{today}' - INTERVAL 7 DAY "
            f"LEFT JOIN repo_star_snapshots m ON m.repo_id=r.id AND m.snapshot_date='{today}' - INTERVAL 30 DAY "
            "SET i.repo_summary=IF(r.in_catalog=1,r.repo_summary,NULL), "
            "i.summary_generated_at=IF(r.in_catalog=1,r.summary_generated_at,NULL), "
            "i.last_snapshot_date=r.last_snapshot_date, "
            "i.star_delta_7d=COALESCE(i.stars-w.stars,i.star_delta_7d), "
            "i.star_delta_30d=COALESCE(i.stars-m.stars,i.star_delta_30d), "
            "i.delta_source=IF(w.stars IS NOT NULL AND m.stars IS NOT NULL,'snapshot','estimated')",
            "UPDATE incoming SET velocity_score=ROUND(LOG10(GREATEST(star_delta_7d,0)+1)*70 "
            "+ LOG10(GREATEST(star_delta_30d,0)+1)*30)",
        ]
    if apply:
        if replace_pool:
            statements.append(
                "UPDATE repositories r LEFT JOIN incoming i USING(full_name) "
                "LEFT JOIN repositories_backup_v1 b ON b.id=r.id "
                "SET r.in_catalog=0,r.is_hot_featured=0,r.exclude_reason='frontier_replaced', "
                "r.pool_type=IF(b.id IS NULL,r.pool_type,'learnable'), "
                "r.catalog_version=IF(b.id IS NULL,r.catalog_version,1) "
                "WHERE r.in_catalog=1 AND r.pool_type='frontier' AND i.id IS NULL"
            )
        eligible = (
            "(r.in_catalog=0 OR r.pool_type='frontier')"
            if replace_pool
            else "r.in_catalog=0"
        )
        assignments = ",".join(f"r.{key}=i.{key}" for key in COLUMNS)
        for start in (1, 51):
            batch = f"i.id BETWEEN {start} AND {start + 49}"
            statements += [
                "UPDATE repositories r JOIN incoming i USING(full_name) "
                f"SET {assignments} WHERE {eligible} AND {batch}",
                f"INSERT INTO repositories ({fields}) SELECT "
                + ",".join(f"i.{key}" for key in COLUMNS)
                + " FROM incoming i LEFT JOIN repositories r USING(full_name) "
                + f"WHERE r.id IS NULL AND {batch}",
            ]
        statements += [
            "INSERT INTO checks_ok SELECT COUNT(*)=100 FROM repositories r "
            "JOIN incoming i USING(full_name) WHERE r.in_catalog=1 "
            "AND r.catalog_version=2 AND r.pool_type='frontier' AND r.is_hot_featured=1",
            "INSERT INTO checks_ok SELECT COUNT(*)=100 FROM repositories "
            "WHERE in_catalog=1 AND pool_type='frontier'",
            "COMMIT",
        ]
    else:
        statements.append("ROLLBACK")
    return ";\n".join(statements) + ";"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument(
        "--replace-pool",
        action="store_true",
        help="Replace exactly 100 active frontier members, preserving IDs and retained summaries",
    )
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
                args.replace_pool,
            )
        )


if __name__ == "__main__":
    main()
