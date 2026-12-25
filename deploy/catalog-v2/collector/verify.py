"""Verify the offline bundle against the cached GitHub evidence, without I/O to services."""

import argparse
from datetime import date
import gzip
import hashlib
import json
from pathlib import Path

from .collect import select, audit
from .import_stage import validate


def verify(out):
    report = json.loads((out / "audit_report.json").read_text(encoding="utf8"))
    data = (out / "catalog_v2.jsonl").read_bytes()
    if hashlib.sha256(data).hexdigest() != report["catalog_sha256"]:
        raise ValueError("Catalog hash mismatch")
    rows = list(map(json.loads, data.splitlines()))
    validate(rows)
    day = date.fromisoformat(report["as_of"])
    with gzip.open(out / "candidates.gz", "rt", encoding="utf8") as f:
        replay, rejected = select(map(json.loads, f), day)
    if replay != rows:
        raise ValueError("Selection differs from GitHub evidence or current rules")
    expected = audit(rows, rejected, day)
    for field, value in expected.items():
        if (
            field != "baseline_overlap"
            and json.loads(json.dumps(value)) != report[field]
        ):
            raise ValueError("Audit mismatch: " + field)
    checks = report["checks"]
    if checks["D08"]["missing"] or checks["D05"]["top_50_leaks"]:
        raise ValueError("Compose or topic check failed")
    print(json.dumps(checks, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("out", type=Path, nargs="?", default=Path("out"))
    verify(p.parse_args().out)
