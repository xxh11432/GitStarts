"""Authenticated public GitHub queries, resumable by UTC day."""

import gzip
import hashlib
import json
import os
import subprocess
import time
from threading import Lock
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import httpx


def token():
    value = os.getenv("GITHUB_TOKEN") or os.getenv("GH_TOKEN")
    if not value:
        try:
            value = subprocess.check_output(
                ["gh", "auth", "token", "--hostname", "github.com"],
                stderr=subprocess.DEVNULL,
                text=True,
            ).strip()
        except (OSError, subprocess.CalledProcessError):
            pass
    if not value:
        raise SystemExit("Set GITHUB_TOKEN or use gh auth login")
    return value


TOPICS = {
    "agent": "ai-agents ai-agent rag llm-agent multi-agent langchain langgraph ai-agent-framework agentic-ai ollama retrieval-augmented-generation agents agent llm chatbot tool-calling llm-apps ai-chatbot agent-framework agentic-rag",
    "backend": "spring-boot fastapi backend rest-api microservices api-gateway springboot authentication gin grpc expressjs redis nestjs django-rest-framework oauth2 message-queue web-framework jwt rbac golang-api",
    "fullstack": "fullstack full-stack nextjs supabase saas boilerplate self-hosted mern stack next-js saas-starter-kit admin-dashboard fullstack-development prisma nextjs-template t3-stack full-stack-development ecommerce nuxtjs react-admin",
    "skill": "agent-skills claude-skills codex-skills claude-code-skill claude-code mcp-server mcp-servers model-context-protocol mcp codex claude-code-plugin agent-skill claude-code-skills agent-workflow",
}


def queries(day):
    for days, minimum, pages in [(7, 50, 1), (30, 150, 2), (30, 50, 5)]:
        for page in range(1, pages + 1):
            yield (
                "trending",
                f"created:>={day - timedelta(days=days)} stars:>={minimum}",
                page,
            )
    for group, topics in TOPICS.items():
        since = day - timedelta(days=180 if group in ("skill", "agent") else 365)
        filters = (
            "stars:>=50" if group == "skill" else "stars:80..50000 size:100..153600"
        )
        for topic in topics.split():
            yield group, f"topic:{topic} pushed:>={since} {filters}", 1
    # Additional pages skew toward smaller, runnable projects.
    for group, topics in {
        "fullstack": "fullstack full-stack saas supabase nextjs self-hosted mern prisma",
        "agent": "ai-agents ai-agent rag langgraph langchain",
        "backend": "spring-boot fastapi backend rest-api gin",
        "skill": "mcp-server agent-skills claude-skills codex-skills",
    }.items():
        since = day - timedelta(days=180 if group in ("skill", "agent") else 365)
        filters = (
            "stars:>=50" if group == "skill" else "stars:80..50000 size:100..153600"
        )
        for topic in topics.split():
            yield group, f"topic:{topic} pushed:>={since} {filters}", 2
    for group, topics in {
        "fullstack": "saas supabase nextjs self-hosted admin-dashboard prisma vue-admin nextjs-app-router",
        "agent": "ai-agents ai-agent rag langchain ollama llm",
    }.items():
        since = day - timedelta(days=180 if group == "agent" else 365)
        for topic in topics.split():
            yield (
                group,
                f"topic:{topic} pushed:>={since} stars:80..50000 size:100..153600",
                3,
            )
    # Search descriptions as well as topics. Framework topics alone also return libraries.
    since = day - timedelta(days=365)
    for phrase in (
        '"full-stack"',
        '"fullstack"',
        '"全栈"',
        '"前后端分离"',
        '"self-hosted" language:TypeScript',
        '"self-hosted" language:Vue',
        '"SaaS" language:TypeScript',
        '"dashboard" topic:nextjs',
    ):
        for page in (1, 2):
            yield (
                "fullstack",
                f"{phrase} in:description pushed:>={since} stars:80..30000 size:100..153600",
                page,
            )


FIELDS = """
    nameWithOwner diskUsage isArchived isDisabled isFork isTemplate isPrivate
    defaultBranchRef {name} latestRelease {tagName publishedAt}
    languages(first:2) {totalCount}
    root:object(expression:"HEAD:") {...on Tree {entries {name type}}}
    cursor:object(expression:"HEAD:.cursor/rules") {oid}
    test:object(expression:"HEAD:src/test") {oid}
    readme:object(expression:"HEAD:README.md") {...on Blob {byteSize text oid}}
"""


def probe_query(names):
    if not 1 <= len(names) <= 50:
        raise ValueError("Expected 1 to 50 repositories")
    aliases = []
    for i, name in enumerate(names):
        owner, repo = map(json.dumps, name.split("/"))
        aliases.append(f"r{i}:repository(owner:{owner}, name:{repo}) {{ {FIELDS} }}")
    return "query {rateLimit {cost remaining} " + " ".join(aliases) + "}"


class GitHub:
    def __init__(self, cache):
        self.cache = cache
        cache.mkdir(parents=True, exist_ok=True)
        self.client = httpx.Client(
            base_url="https://api.github.com",
            timeout=45,
            headers={"Authorization": "Bearer " + token()},
        )
        self.next_search = self.next_probe = 0
        self.rate_lock = Lock()
        self.points = 0

    def request(self, path, **kwargs):
        key = hashlib.sha256(json.dumps([path, kwargs]).encode()).hexdigest()
        file = self.cache / (key + ".gz")
        if file.exists():
            return json.loads(gzip.decompress(file.read_bytes()))
        for attempt in range(5):
            with self.rate_lock:
                if path.startswith("/search"):
                    time.sleep(max(0, self.next_search - time.monotonic()))
                    self.next_search = time.monotonic() + 2.45
                elif path == "/graphql":
                    time.sleep(max(0, self.next_probe - time.monotonic()))
                    self.next_probe = time.monotonic() + 1.85
            try:
                response = self.client.request(
                    "POST" if "json" in kwargs else "GET", path, **kwargs
                )
            except httpx.TransportError:
                if attempt == 4:
                    raise
                time.sleep(2**attempt)
                continue
            if response.status_code in (403, 429) or response.status_code >= 500:
                delay = int(
                    response.headers.get(
                        "retry-after", 65 if response.status_code < 500 else 2**attempt
                    )
                )
                if (
                    attempt < 4
                    and delay <= 120
                    and response.headers.get("x-ratelimit-remaining") != "0"
                ):
                    time.sleep(delay)
                    continue
            if response.status_code == 404 and path.endswith("/readme"):
                return {}
            response.raise_for_status()
            try:
                result = response.json()
            except json.JSONDecodeError:
                if attempt == 4:
                    raise
                time.sleep(2**attempt)
                continue
            if path == "/graphql":
                data = result.get("data") or {}
                if not data or any(
                    e.get("type") != "NOT_FOUND" for e in result.get("errors", [])
                ):
                    raise RuntimeError(str(result.get("errors"))[:500])
                cost = data["rateLimit"]["cost"]
                self.points += cost
                if self.points >= 2000:
                    raise SystemExit(
                        "GraphQL budget reached. Resume from cache next hour."
                    )
                with self.rate_lock:
                    self.next_probe += 1.85 * max(0, cost - 1)
            temp = file.with_suffix(".part")
            temp.write_bytes(gzip.compress(response.content, compresslevel=2))
            temp.replace(file)
            return result

    def search(self, query, page):
        return self.request(
            "/search/repositories",
            params={
                "q": query + " archived:false fork:false is:public",
                "sort": "stars",
                "order": "desc",
                "per_page": 100,
                "page": page,
            },
        )["items"]

    def probe(self, names):
        try:
            result = self.request("/graphql", json={"query": probe_query(names)})[
                "data"
            ]
        except (json.JSONDecodeError, httpx.TransportError, RuntimeError) as exc:
            if len(names) == 1 or "RATE_LIMIT" in str(exc):
                raise
            mid = len(names) // 2
            return self.probe(names[:mid]) + self.probe(names[mid:])
        return [result.get(f"r{i}") for i in range(len(names))]

    def discover(self, day):
        repos = {}
        for group, query, page in queries(day):
            for item in self.search(query, page):
                entry = repos.setdefault(item["full_name"].lower(), item)
                entry.setdefault("sources", [])
                if group not in entry["sources"]:
                    entry["sources"].append(group)
            print(group, query.split()[0], page, len(repos), flush=True)
        return list(repos.values())

    def fetch(self, day):
        repos = self.discover(day)

        def fetch_batch(batch):
            probes = self.probe([r["full_name"] for r in batch])
            return [
                self.combine(item, data)
                for item, data in zip(batch, probes)
                if data and not data["isPrivate"] and data["root"]
            ]

        batches = [repos[i : i + 50] for i in range(0, len(repos), 50)]
        with ThreadPoolExecutor(max_workers=4) as executor:
            for i, batch in enumerate(executor.map(fetch_batch, batches), 1):
                yield from batch
                print(
                    "Probed",
                    min(i * 50, len(repos)),
                    "/",
                    len(repos),
                    self.points,
                    flush=True,
                )

    def combine(self, item, data):
        import base64

        files = [x["name"] for x in data["root"]["entries"]]
        for key, path in [("cursor", ".cursor/rules"), ("test", "src/test")]:
            if data[key]:
                files.append(path)
        blob = data["readme"] or {}
        content = (blob.get("text") or "").encode()
        if not content and any(f.lower().startswith("readme") for f in files):
            blob = self.request("/repos/" + item["full_name"] + "/readme")
            content = base64.b64decode(blob.get("content", ""))
        release = data["latestRelease"] or {}
        return dict(
            full_name=data["nameWithOwner"],
            sources=item["sources"],
            stars=item["stargazers_count"],
            forks=item["forks_count"],
            watchers=item["watchers_count"],
            open_issues=item["open_issues_count"],
            default_branch=(data["defaultBranchRef"] or {}).get("name"),
            description=item["description"] or "",
            homepage=item["homepage"],
            language=item["language"],
            language_count=data["languages"]["totalCount"],
            topics=item["topics"],
            license=(item["license"] or {}).get("spdx_id"),
            pushed_at=item["pushed_at"],
            created_at=item["created_at"],
            archived=data["isArchived"],
            disabled=data["isDisabled"],
            is_fork=data["isFork"],
            is_template=data["isTemplate"],
            size_kb=data["diskUsage"] or 0,
            latest_release_tag=release.get("tagName"),
            latest_release_at=release.get("publishedAt"),
            files=files,
            readme=content[:8192].decode(errors="ignore"),
            readme_bytes=blob.get("byteSize", len(content)),
            source_sha=blob.get("oid", blob.get("sha")),
        )
