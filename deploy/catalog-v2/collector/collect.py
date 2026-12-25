"""Collect or replay GitHub evidence and build the review bundle."""

import argparse
from collections import Counter
from datetime import date, datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import random
import re

from .rules import (
    ALIASES,
    COMPOSE,
    CURATED,
    KINDS,
    NOISE,
    WEIGHTS,
    blocked,
    classify,
    learn_reject,
    listing,
    slugify,
    service_evidence,
)

QUOTAS = {"agent": 850, "backend": 750, "fullstack": 800, "skill": 400, "trending": 200}


def group(r):
    return r["track"] if r["pool_type"] == "learnable" else r["pool_type"]


def select(candidates, day, quotas=QUOTAS):
    unique = {}
    rejected = Counter()
    for item in candidates:
        key = item["full_name"].lower()
        if key in unique:
            old = unique[key]
            old["sources"] = sorted(set(old["sources"] + item["sources"]))
            rejected["duplicate"] += 1
        else:
            unique[key] = item.copy()
    buckets = {k: [] for k in quotas}
    for raw in unique.values():
        r, reason = classify(raw, day)
        if reason:
            rejected[reason] += 1
            continue
        buckets[group(r)].append(r)
    result = []

    def rank(r):
        key = group(r)
        if key == "trending":
            return r["star_delta_7d"] or 0, r["stars"]
        if key == "skill":
            # A repository explicitly offering a skill/server beats one bundling it incidentally.
            title = r["full_name"] + " " + r["description"]
            direct = bool(
                re.search("skills?|mcp|harness|subagents?|插件|技能", title, re.I)
            )
            return direct, r["stars"], r["learn_score"]
        if key == "agent":
            direct = bool(
                re.search(
                    r"\b(agents?|agentic|rag|langchain|langgraph|ollama|graphrag|chatbot)\b|智能体|知识库|工具调用",
                    r["description"] + " " + r["full_name"],
                    re.I,
                )
            )
            return r["full_name"] in CURATED, direct, r["learn_score"], r["stars"]
        if key == "fullstack":
            files = {f.lower() for f in r["files"]}
            paired = bool(
                files
                & {
                    "client",
                    "frontend",
                    "web",
                    "ui",
                    "app",
                    "pages",
                    "apps",
                    "components",
                    "views",
                    "templates",
                    "public",
                    "webapp",
                }
            )
            paired = paired and bool(
                files
                & {
                    "backend",
                    "server",
                    "api",
                    "db",
                    "prisma",
                    "supabase",
                    "database",
                    "drizzle",
                    "migrations",
                    "go.mod",
                    "pom.xml",
                    "manage.py",
                    "composer.json",
                }
            )
            return r["full_name"] in CURATED, paired, r["learn_score"], r["stars"]
        if key == "backend":
            # Prefer corroborated deployment or server evidence over a single
            # broad search term, even when the library has more stars.
            return (
                r["full_name"] in CURATED,
                service_evidence(r),
                r["learn_score"],
                r["stars"],
            )
        return r["full_name"] in CURATED, r["learn_score"], r["stars"]

    for key, bucket in buckets.items():
        ordered = sorted(bucket, key=rank, reverse=True)
        result.extend(ordered[: quotas[key]])
        rejected["over_quota_" + key] += max(0, len(bucket) - quotas[key])
    return result, rejected


def percentiles(rows):
    stars = sorted(r["stars"] for r in rows)
    return (
        {f"P{p}": stars[round((len(stars) - 1) * p / 100)] for p in (10, 50, 90)}
        if stars
        else {}
    )


def counts(rows, field):
    return Counter(r.get(field) or "(unknown)" for r in rows)


def audit(rows, rejected, day, baseline=None):
    learn = [r for r in rows if r["pool_type"] == "learnable"]
    skills = [r for r in rows if r["pool_type"] == "skill"]
    hot = [r for r in rows if r["pool_type"] == "trending" or r["is_hot_featured"]]
    names = {r["full_name"].lower() for r in rows}
    rng = random.Random(42)
    samples = []
    strata = {}
    for key in QUOTAS:
        subset = [r for r in rows if group(r) == key]
        strata[key] = dict(
            count=len(subset),
            stars=percentiles(subset),
            languages=counts(subset, "language"),
        )
        samples.extend(rng.sample(subset, min(20, len(subset))))
    top = Counter(t for r in rows for t in r["topics"]).most_common(50)
    compose = [r for r in rows if r["has_docker_compose"]]
    violations = Counter(blocked(r) for r in skills if blocked(r))
    checks = {
        "D01": dict(
            quotas=Counter(map(group, rows)) == QUOTAS,
            duplicates=len(rows) - len(names),
        ),
        "D02": dict(
            lists=sum(listing(r) for r in learn),
            invalid=sum(bool(learn_reject(r, r["track"])) for r in learn),
            over_50000=sum(r["stars"] > 50000 for r in learn),
            run_evidence=sum(
                bool(
                    r["has_manifest"] or r["has_dockerfile"] or r["has_docker_compose"]
                )
                for r in learn
            ),
        ),
        "D03": dict(
            sample_count=len(samples), manual_review="required (<5% mislabels)"
        ),
        "D04": dict(
            language_slugs={s: slugify(s) for s in ("C", "C++", "C#")},
            api="pending cutover",
        ),
        "D05": dict(top_50_leaks=[t for t, n in top if t in NOISE or t in ALIASES]),
        "D06": dict(
            kinds=counts(skills, "skill_kind"),
            invalid=sum(r["skill_kind"] not in KINDS for r in skills),
            cursor=violations["cursor"],
            dify=violations["dify"],
            spam=violations["spam"],
        ),
        "D07": dict(
            hot_candidates=len(hot),
            delta_sources=counts(hot, "delta_source"),
            api="pending weekly <=20 / monthly <=30 and day 7 snapshot coverage >=95%",
        ),
        "D08": dict(
            compose_roots=len(compose),
            missing=sum(
                not bool(COMPOSE & {f.lower() for f in r["files"]}) for r in compose
            ),
        ),
    }
    return dict(
        as_of=str(day),
        total=len(rows),
        pools=counts(rows, "pool_type"),
        tracks=counts(learn, "track"),
        languages=counts(rows, "language"),
        stars=percentiles(rows),
        strata=strata,
        signal_coverage={key: sum(r[key] for r in learn) for key in WEIGHTS},
        hot_overlap=sum(r["is_hot_featured"] for r in rows),
        baseline_overlap=None if baseline is None else len(names & baseline),
        checks=checks,
        rejected=rejected,
        top_topics=top,
        samples=[r["full_name"] for r in samples],
    )


def write_bundle(out, rows, report):
    out.mkdir(exist_ok=True, parents=True)
    with (out / "catalog_v2.jsonl").open("w", encoding="utf8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    report["catalog_sha256"] = hashlib.sha256(
        (out / "catalog_v2.jsonl").read_bytes()
    ).hexdigest()
    (out / "audit_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
    )
    md = [
        "# Catalog V2 audit · " + report["as_of"],
        "",
        "Review required before staging.",
        "",
    ]
    for key in (
        "total",
        "pools",
        "tracks",
        "stars",
        "languages",
        "signal_coverage",
        "hot_overlap",
        "baseline_overlap",
        "rejected",
    ):
        md.append(f"- **{key}** {json.dumps(report[key], ensure_ascii=False)}")
    md.extend(
        [
            "",
            "Signal counts use the learnable pool. A null overlap means no baseline was provided.",
            "",
            "|Stratum|Count|P10|P50|P90|",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for key, d in report["strata"].items():
        md.append(
            f"|{key}|{d['count']}|"
            + "|".join(str(d["stars"].get("P" + p, "–")) for p in ("10", "50", "90"))
            + "|"
        )
    md.extend(["", "## Offline checks", ""])
    for key, value in report["checks"].items():
        md.append(f"- **{key}** {json.dumps(value, ensure_ascii=False)}")
    md.extend(
        [
            "",
            "## Stratified sample (seed 42)",
            "",
            "|Stratum|Repository|Category / kind|Stars|Score|Mode|Description|",
            "|---|---|---|---:|---:|---|---|",
        ]
    )
    lookup = {r["full_name"]: r for r in rows}
    for n in report["samples"]:
        r = lookup[n]
        desc = (
            " ".join(r["description"].split())[:115]
            .replace("|", "/")
            .replace("<", "&lt;")
            .replace("[", "(")
        )
        md.append(
            f"|{group(r)}|[{n}](https://github.com/{n})|{r['skill_kind'] or r['category']}|{r['stars']}|{r['learn_score']}|{r['deploy_mode'] or '–'}|{desc}|"
        )
    (out / "audit_report.md").write_text("\n".join(md) + "\n", encoding="utf8")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--github", action="store_true")
    source.add_argument("--input", type=Path, help="Replay JSONL or gzipped JSONL")
    p.add_argument("--out", type=Path, default=Path("out"))
    p.add_argument(
        "--as-of", type=date.fromisoformat, default=datetime.now(timezone.utc).date()
    )
    p.add_argument("--baseline", type=Path, help="One owner/name per line")
    args = p.parse_args()
    day = args.as_of
    if args.github:
        from .github_client import GitHub

        api = GitHub(args.out / "cache" / str(day))
        args.input = args.out / "candidates.gz"
        with gzip.open(args.input, "wt", encoding="utf8") as f:
            for item in api.fetch(day):
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
    with (gzip.open if args.input.suffix == ".gz" else open)(
        args.input, "rt", encoding="utf8"
    ) as f:
        rows, rejected = select(map(json.loads, f), day)
    baseline = None
    if args.baseline:
        baseline = set(args.baseline.read_text(encoding="utf8").lower().splitlines())
    report = audit(rows, rejected, day, baseline)
    write_bundle(args.out, rows, report)
    print(len(rows), Counter(map(group, rows)), rejected)
    if not report["checks"]["D01"]["quotas"]:
        raise SystemExit(
            "Shortfall. Review audit_report.json before expanding discovery."
        )


if __name__ == "__main__":
    main()
