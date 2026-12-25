"""Create a resumable Chinese description overlay without changing the audited source."""

import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import time

import httpx

# Reuse the exact worker contract from this checkout without loading its runtime settings.
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "llm-service"))
from worker.description_format import parse_response, plan, request_body, source_hash  # noqa: E402


def save(output, rows):
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=output.parent, delete=False
    ) as stream:
        temp = Path(stream.name)
        for row in rows:
            stream.write(
                json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"
            )
    temp.replace(output)


def translate(source, output, *, apply=False, batch_size=20):
    if batch_size < 1:
        raise ValueError("batch size must be positive")
    if (
        output.resolve() == source.resolve()
        or output.resolve().name.casefold() == "catalog_v2.jsonl"
        or output.suffix.lower() != ".jsonl"
        or output.is_symlink()
    ):
        raise ValueError("use a separate enriched JSONL output")
    with source.open(encoding="utf8") as stream:
        rows = list(map(json.loads, stream))
    previous = {}
    if output.exists():
        with output.open(encoding="utf8") as stream:
            for line in stream:
                row = json.loads(line)
                previous[row["full_name"]] = row
    pending = {}
    copied = 0
    for key, row in enumerate(rows, 1):
        text = (row.get("description") or "").strip()
        old = previous.get(row["full_name"], {})
        if (
            text
            and row.get("description_zh_hash") != source_hash(text)
            and old.get("description_zh_hash") == source_hash(text)
            and old.get("description_zh")
        ):
            row.update(
                description_zh=old["description_zh"],
                description_zh_hash=old["description_zh_hash"],
            )
        task = plan(text, row.get("description_zh_hash"))
        if task is None:
            continue
        digest, local = task
        if local:
            row.update(description_zh=local, description_zh_hash=digest)
            copied += 1
        else:
            pending[key] = text
    print(
        "APPLY" if apply else "DRY RUN",
        "rows",
        len(rows),
        "copy",
        copied,
        "translate",
        len(pending),
    )
    if not apply:
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    if not pending:
        save(output, rows)
        return
    base, token, model = (
        os.getenv(name) for name in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_CHAT_MODEL")
    )
    if not all((base, token, model)):
        raise ValueError("set LLM_BASE_URL, LLM_API_KEY and LLM_CHAT_MODEL")
    keys = list(pending)
    next_call = 0.0
    with httpx.Client(timeout=90) as client:
        for start in range(0, len(keys), batch_size):
            batch = {key: pending[key] for key in keys[start : start + batch_size]}
            time.sleep(max(0, next_call - time.monotonic()))
            next_call = time.monotonic() + 1
            result = client.post(
                base.rstrip("/") + "/chat/completions",
                headers={"Authorization": f"Bearer {token}"},
                json=request_body(model, batch),
            )
            result.raise_for_status()
            for key, text in parse_response(result.json(), batch).items():
                rows[key - 1].update(
                    description_zh=text, description_zh_hash=source_hash(batch[key])
                )
            save(output, rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--batch-size", type=int, default=20)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    output = args.output or args.input.with_suffix(".zh.jsonl")
    try:
        translate(args.input, output, apply=args.apply, batch_size=args.batch_size)
    except (ValueError, KeyError, OSError, httpx.HTTPError) as exc:
        # Provider diagnostics and request headers must never reach the console.
        parser.error(
            f"{type(exc).__name__}: check input, environment and endpoint, then resume"
        )


if __name__ == "__main__":
    main()
