"""Validate offline rows and optionally load an approved batch using PyMySQL."""

import argparse
import hashlib
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time

from .collect import group, QUOTAS
from .rules import blocked, KINDS, learn_reject, TRACKS, WEIGHTS

CATALOG_FIELDS = "full_name catalog_version pool_type track tracks skill_kind difficulty deploy_mode learn_score is_hot_featured".split()
TRANSLATION = ["description_zh", "description_zh_hash"]
STAGE = CATALOG_FIELDS + TRANSLATION + ["raw_json", "audit_status"]
SHADOW = (
    CATALOG_FIELDS
    + TRANSLATION
    + ["description_zh_at"]
    + (
        " owner name description homepage language license stars forks watchers open_issues topics category"
        " default_branch latest_release_tag latest_release_at pushed_at created_at size_kb is_template is_fork"
        " local_signals star_delta_7d star_delta_30d delta_source velocity_score in_catalog"
    ).split()
    + list(WEIGHTS)
)


def insert(table, columns):
    return f"INSERT INTO {table} ({','.join(columns)}) VALUES ({','.join(['%s'] * len(columns))})"


STAGE_SQL = (
    insert("repo_catalog_stage", STAGE + ["collected_at"]).removesuffix("%s)")
    + "UTC_TIMESTAMP())"
)
STAGE_SQL += (
    " AS new ON DUPLICATE KEY UPDATE "
    + ",".join(f"{c}=new.{c}" for c in STAGE[1:] + ["collected_at"])
    + ",reject_reason=NULL"
)
# Approved overlaps need V2 membership and indexing metadata before cutover.
# Leave their ID, V1 visibility, descriptive fields and document state intact.
SHADOW_METADATA = CATALOG_FIELDS[1:] + ["size_kb", "local_signals", *WEIGHTS]
# An overlap retains its V1 source until cutover. Never attach a translation for
# the staged description if the two sources differ.
MATCHES = "new.description_zh_hash=SHA2(REGEXP_REPLACE(repositories.description,'^[[:space:]]+|[[:space:]]+$',''),256)"
SHADOW_SQL = (
    insert("repositories", SHADOW)
    + " AS new ON DUPLICATE KEY UPDATE "
    + ",".join(f"{c}=new.{c}" for c in SHADOW_METADATA)
    + "".join(
        f",{c}=IF({MATCHES},new.{c},repositories.{c})"
        for c in TRANSLATION + ["description_zh_at"]
    )
)


def overlay(rows, enriched):
    # The canonical input is still checked against audit_report.json on --apply.
    # An enriched file may change only the two optional translation fields.
    for row, extra in zip(rows, enriched, strict=True):
        if {k: v for k, v in extra.items() if k not in TRANSLATION} != {
            k: v for k, v in row.items() if k not in TRANSLATION
        }:
            raise ValueError("Enriched JSONL differs from audited input")
        row.update({key: extra.get(key) for key in TRANSLATION})


def prepare(r, approved):
    row = r.copy()
    source = (row.get("description") or "").strip()
    text = (row.get("description_zh") or "").strip()
    digest = (
        hashlib.sha256(source.encode("utf8")).hexdigest() if source and text else None
    )
    if len(text) > 1000 or (
        text and (not source or row.get("description_zh_hash") not in (None, digest))
    ):
        raise ValueError("Invalid or stale Chinese description")
    row.update(description_zh=text or None, description_zh_hash=digest)
    row["owner"], row["name"] = row["full_name"].split("/")
    for key, limit in [
        ("homepage", 512),
        ("default_branch", 64),
        ("latest_release_tag", 64),
    ]:
        if row.get(key):
            row[key] = row[key][:limit]
    for field in ("latest_release_at", "pushed_at", "created_at"):
        if row.get(field):
            row[field] = row[field][:19].replace("T", " ")
    # JSON_VALUE(... RETURNING SIGNED) must see numbers even for false.
    for key in (
        *WEIGHTS,
        "archived",
        "disabled",
        "is_fork",
        "is_template",
        "is_hot_featured",
    ):
        row[key] = int(row[key])
    row.update(in_catalog=0, audit_status="approved" if approved else "pending")
    row["raw_json"] = json.dumps(row, ensure_ascii=False)
    row["description_zh_at"] = (
        datetime.now(timezone.utc).replace(tzinfo=None) if text else None
    )
    for field in ("local_signals", "topics", "tracks"):
        row[field] = json.dumps(row[field], ensure_ascii=False)
    return tuple(row[k] for k in STAGE), tuple(row[k] for k in SHADOW)


def validate(rows):
    names = set()
    for r in rows:
        name = r["full_name"].lower()
        if (
            name in names
            or r["catalog_version"] != 2
            or r["pool_type"] not in ("learnable", "skill", "trending")
        ):
            raise ValueError("Duplicate name or invalid version/pool: " + name)
        names.add(name)
        if (
            r["archived"]
            or r["disabled"]
            or r["is_fork"]
            or blocked(r)
            or not 0 <= r["learn_score"] <= 100
        ):
            raise ValueError("Invalid row: " + name)
        if r["pool_type"] == "learnable" and (
            r["track"] not in TRACKS or learn_reject(r, r["track"])
        ):
            raise ValueError("Invalid learnable: " + name)
        if r["pool_type"] == "skill" and (
            r["skill_kind"] not in KINDS or r["stars"] < 50 or r["inactive_days"] > 180
        ):
            raise ValueError("Invalid skill: " + name)
    if Counter(map(group, rows)) != QUOTAS:
        raise ValueError("Require exactly 850/750/800/400/200 reviewed rows")


def load(db, rows, report, shadow, approved, batch_size, sleep_ms):
    with db.cursor() as cur:
        for i in range(0, len(rows), batch_size):
            cur.execute(
                "SELECT status FROM catalog_batches WHERE catalog_version=2 FOR UPDATE"
            )
            if cur.fetchone() not in (("staging",), ("auditing",)):
                raise ValueError("Require V1 backup and an open staging batch")
            batch = rows[i : i + batch_size]
            cur.executemany(STAGE_SQL, [pair[0] for pair in batch])
            if shadow:
                cur.executemany(SHADOW_SQL, [pair[1] for pair in batch])
            if i + batch_size >= len(rows):
                cur.execute(
                    "SELECT COUNT(*) FROM repo_catalog_stage WHERE catalog_version=2"
                )
                if cur.fetchone() != (3000,):
                    raise ValueError(
                        "Stale stage rows. Reconcile stage before retrying."
                    )
                if shadow:
                    cur.execute(
                        "SELECT COUNT(*), COUNT(s.full_name) FROM repositories r "
                        "LEFT JOIN repo_catalog_stage s ON s.full_name=r.full_name "
                        "AND s.catalog_version=r.catalog_version AND s.audit_status='approved' "
                        "WHERE r.catalog_version=2"
                    )
                    if cur.fetchone() != (3000, 3000):
                        raise ValueError("Shadow IDs must match the approved V2 stage")
                cur.execute(
                    "UPDATE catalog_batches SET status=%s, report_json=%s WHERE catalog_version=2",
                    ("shadow_loaded" if shadow and approved else "auditing", report),
                )
            db.commit()
            if i + batch_size < len(rows):
                time.sleep(sleep_ms / 1000)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument(
        "--enriched", type=Path, help="Optional translated copy of the audited input"
    )
    parser.add_argument("--batch-size", type=int, default=50)
    parser.add_argument("--sleep-ms", type=int, default=200)
    parser.add_argument("--shadow", action="store_true")
    parser.add_argument(
        "--approved", action="store_true", help="After manual audit sign-off only"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    parser.add_argument("--database")
    parser.add_argument("--port", type=int, default=3306)
    parser.add_argument("--user")
    args = parser.parse_args()
    if not 1 <= args.batch_size <= 50 or args.sleep_ms < 200:
        parser.error("Use 1..50 rows and >=200 ms between batches")
    with args.input.open(encoding="utf8") as f:
        rows = list(map(json.loads, f))
    validate(rows)
    if args.enriched:
        with args.enriched.open(encoding="utf8") as stream:
            overlay(rows, map(json.loads, stream))
    prepared = [prepare(r, args.approved) for r in rows]
    if not args.apply:
        print(
            "DRY RUN",
            len(rows),
            "rows",
            args.batch_size,
            "per batch",
            args.sleep_ms,
            "ms",
        )
        print(STAGE_SQL)
        if args.shadow:
            print(SHADOW_SQL)
        return
    if not args.database or not args.user or (args.shadow and not args.approved):
        parser.error("Specify --database and --user. Shadow load requires --approved.")
    report = args.input.with_name("audit_report.json").read_text(encoding="utf8")
    metadata = json.loads(report)
    if (
        not metadata["checks"]["D01"]["quotas"]
        or metadata.get("catalog_sha256")
        != hashlib.sha256(args.input.read_bytes()).hexdigest()
    ):
        parser.error("Incomplete or mismatched audit report")
    import pymysql

    with pymysql.connect(
        host="127.0.0.1",
        port=args.port,
        user=args.user,
        database=args.database,
        password=os.environ["MYSQL_PWD"],
        charset="utf8mb4",
        autocommit=False,
    ) as db:
        load(
            db,
            prepared,
            report,
            args.shadow,
            args.approved,
            args.batch_size,
            args.sleep_ms,
        )


if __name__ == "__main__":
    main()
