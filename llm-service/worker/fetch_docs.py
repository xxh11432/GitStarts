"""GitHub README 抓取：条件请求（ETag）、退避重试、HTML/脚本清洗。"""

from __future__ import annotations

import asyncio
import base64
import fnmatch
import html
import json
import re
import time
from collections.abc import Iterable
from dataclasses import dataclass
from urllib.parse import urlsplit

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
    tomllib = None  # type: ignore[assignment]

import httpx
import structlog

from app.core.config import Settings
from worker.chunk import estimate_tokens

logger = structlog.get_logger("fetch_docs")

MAX_CONTENT_CHARS = 1_800_000
MAX_MANIFEST_CHARS = 60_000
# owner/repo 只接受 GitHub 合法字符，避免把任意路径拼进 API URL
_FULL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*/[A-Za-z0-9_.-]+$")

# 按语言挑 1–2 个关键 manifest，避免对每个仓库盲试所有路径浪费 GitHub 额度。
MANIFEST_CANDIDATES: dict[str, tuple[str, ...]] = {
    "JavaScript": ("package.json",),
    "TypeScript": ("package.json",),
    "Python": ("pyproject.toml", "requirements.txt"),
    "Java": ("pom.xml", "build.gradle"),
    "Kotlin": ("build.gradle.kts", "pom.xml"),
    "Rust": ("Cargo.toml",),
    "Go": ("go.mod",),
    "PHP": ("composer.json",),
    "Ruby": ("Gemfile",),
    "C#": ("*.csproj",),
    "C++": ("CMakeLists.txt",),
    "C": ("Makefile",),
}
DEFAULT_MANIFESTS: tuple[str, ...] = ("Dockerfile", "docker-compose.yml")
_SCRIPT = re.compile(r"<script\b[^>]*>.*?</script>", re.IGNORECASE | re.DOTALL)
_STYLE = re.compile(r"<style\b[^>]*>.*?</style>", re.IGNORECASE | re.DOTALL)
_IFRAME = re.compile(r"<iframe\b[^>]*>.*?</iframe>", re.IGNORECASE | re.DOTALL)
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_BREAK = re.compile(r"<(br|hr)\s*/?>", re.IGNORECASE)
_TAG = re.compile(r"</?[a-zA-Z][^>]*>")
_LINK = re.compile(r"\[([^\]]*)\]\((?:javascript|data):[^)]*\)", re.IGNORECASE)
_BLANK_LINES = re.compile(r"\n{3,}")


class RequestRateLimiter:
    """按分钟匀速放行：worker 与 backend 共享 GitHub Token 配额，避免首轮全量把额度打满。"""

    def __init__(self, per_minute: int) -> None:
        self._interval = 60.0 / per_minute if per_minute and per_minute > 0 else 0.0
        self._lock = asyncio.Lock()
        self._next_at = 0.0

    async def acquire(self) -> None:
        if self._interval <= 0:
            return
        async with self._lock:
            now = time.monotonic()
            wait = self._next_at - now
            if wait > 0:
                await asyncio.sleep(wait)
            self._next_at = max(time.monotonic(), self._next_at) + self._interval


class GithubFetchError(RuntimeError):
    """README 拉取失败（非 404）。"""


class GithubTargetError(GithubFetchError):
    """目标地址不在白名单或仓库名非法（SSRF 防护）。"""


def extract_manifest_summary(filename: str, content: str) -> dict[str, object]:
    """Extract small, deterministic manifest facts without parsing an entire repository.

    Malformed input is intentionally treated as an empty/partial manifest so indexing
    never fails because a dependency file is not valid JSON, TOML, XML, or YAML.
    """
    name = str(filename or "").replace("\\", "/").rsplit("/", 1)[-1].lower()
    text = str(content or "")
    dependencies: list[str] = []
    ports: list[str] = []
    services: list[str] = []

    def add(values: object) -> None:
        if isinstance(values, str):
            values = [values]
        if not isinstance(values, Iterable):
            return
        for value in values:
            dep = str(value or "").strip()
            if dep and dep not in dependencies and len(dependencies) < 40:
                dependencies.append(dep)

    try:
        if name == "package.json":
            data = json.loads(text)
            if isinstance(data, dict):
                for key in (
                    "dependencies",
                    "devDependencies",
                    "peerDependencies",
                    "optionalDependencies",
                ):
                    value = data.get(key)
                    if isinstance(value, dict):
                        add(value.keys())
        elif name in {"pyproject.toml", "cargo.toml"}:
            data = tomllib.loads(text) if tomllib is not None else {}
            if isinstance(data, dict):
                if name == "pyproject.toml":
                    project = data.get("project", {})
                    if isinstance(project, dict):
                        add(project.get("dependencies"))
                        optional = project.get("optional-dependencies", {})
                        if isinstance(optional, dict):
                            for values in optional.values():
                                add(values)
                    tool = data.get("tool")
                    poetry = tool.get("poetry", {}) if isinstance(tool, dict) else {}
                    if isinstance(poetry, dict):
                        deps = poetry.get("dependencies")
                        if isinstance(deps, dict):
                            add(deps.keys())
                else:
                    deps = data.get("dependencies")
                    if isinstance(deps, dict):
                        add(deps.keys())
                    target = data.get("target")
                    if isinstance(target, dict):
                        for values in target.values():
                            if isinstance(values, dict):
                                nested = values.get("dependencies")
                                if isinstance(nested, dict):
                                    add(nested.keys())
        elif name == "go.mod":
            pattern = r"(?m)^\s*([A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+)\s+v[^\s]+"
            for match in re.finditer(pattern, text):
                add([match.group(1)])
        elif name == "pom.xml":
            block = re.search(
                r"<dependencies\b[^>]*>(.*?)</dependencies>",
                text,
                re.IGNORECASE | re.DOTALL,
            )
            dependency_text = block.group(1) if block else text
            for match in re.finditer(
                r"<artifactId>\s*([^<]+?)\s*</artifactId>",
                dependency_text,
                re.IGNORECASE,
            ):
                add([match.group(1)])
        elif name in {"dockerfile", "docker-compose.yml", "docker-compose.yaml"}:
            if name.startswith("docker-compose"):
                in_services = False
                for line in text.splitlines():
                    if re.match(r"^\s*services\s*:", line, re.IGNORECASE):
                        in_services = True
                        continue
                    if in_services:
                        match = re.match(r"^\s{2}([A-Za-z0-9_.-]+)\s*:\s*(?:#.*)?$", line)
                        if match:
                            services.append(match.group(1))
                        elif line and not line[0].isspace() and re.match(r"^[A-Za-z_]", line):
                            in_services = False
                    if re.search(r"(?i)\bports\s*:", line):
                        ports.extend(
                            re.findall(r"(?<![A-Za-z])\d{2,5}(?:-\d{2,5})?(?![A-Za-z])", line)
                        )
            else:
                for line in text.splitlines():
                    match_from = re.search(r"(?i)^\s*FROM\s+([^\s]+)", line)
                    if match_from:
                        add([match_from.group(1)])
                    match = re.search(r"(?i)^\s*EXPOSE\s+(.+)$", line)
                    if match:
                        ports.extend(re.findall(r"\d{2,5}(?:-\d{2,5})?", match.group(1)))
    except (ValueError, TypeError, UnicodeError, json.JSONDecodeError):
        pass

    # Compose files and manifests often mention infrastructure only in free text.
    lowered = text.lower()
    db_terms = (
        "postgres", "postgresql", "mysql", "mariadb", "redis", "mongo",
        "mongodb", "sqlite", "database", " db",
    )
    gpu_terms = ("nvidia", "cuda", "gpu", "torch", "tensorflow", "pytorch")
    def unique(values: list[str]) -> list[str]:
        return list(dict.fromkeys(value for value in values if value))
    return {
        "dependencies": dependencies[:40],
        "ports": unique(ports),
        "services": unique(services),
        "has_db": any(term in lowered for term in db_terms),
        "has_gpu": any(term in lowered for term in gpu_terms),
    }


def format_manifest_summary(summary: dict[str, object]) -> str:
    """Render summary metadata as compact deterministic text."""
    parts = [
        f"dependencies={','.join(str(v) for v in summary.get('dependencies', []) or [])}",
        f"ports={','.join(str(v) for v in summary.get('ports', []) or [])}",
        f"services={','.join(str(v) for v in summary.get('services', []) or [])}",
        f"has_db={'true' if summary.get('has_db') else 'false'}",
        f"has_gpu={'true' if summary.get('has_gpu') else 'false'}",
    ]
    return "; ".join(parts)


def validate_full_name(full_name: str) -> str:
    if not _FULL_NAME.fullmatch(full_name):
        raise GithubTargetError(f"仓库名不合法：{full_name!r}")
    owner, repo = full_name.split("/", 1)
    if owner in (".", "..") or repo in (".", "..") or ".." in (owner, repo):
        raise GithubTargetError(f"仓库名不允许路径穿越：{full_name!r}")
    return full_name


@dataclass(frozen=True)
class FetchedReadme:
    content: str
    sha: str | None
    etag: str | None
    source_url: str | None
    token_count: int
    unchanged: bool = False


@dataclass(frozen=True)
class FetchedManifest:
    path: str
    content: str
    sha: str | None
    source_url: str | None
    token_count: int


def clean_markdown(raw: str) -> str:
    """README 视为不可信文本：去掉脚本/样式/iframe/注释与残留 HTML 标签。"""
    text = raw.replace("\r\n", "\n")
    text = _COMMENT.sub("", text)
    text = _SCRIPT.sub("", text)
    text = _STYLE.sub("", text)
    text = _IFRAME.sub("", text)
    text = _BREAK.sub("\n", text)
    text = _TAG.sub("", text)
    text = _LINK.sub(r"\1", text)
    text = html.unescape(text)
    text = text.replace("\u00a0", " ")
    text = _BLANK_LINES.sub("\n\n", text)
    return text.strip()


class ReadmeFetcher:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client: httpx.AsyncClient | None = None
        self._limiter = RequestRateLimiter(settings.github_requests_per_minute)

    def _connect(self) -> httpx.AsyncClient:
        if self._client is None:
            headers = {
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
                "User-Agent": "gitstars-ingest-worker",
            }
            if self._settings.github_token:
                headers["Authorization"] = f"Bearer {self._settings.github_token}"
            self._client = httpx.AsyncClient(
                base_url=self._api_base(),
                headers=headers,
                timeout=self._settings.github_timeout_seconds,
                follow_redirects=False,
            )
        return self._client

    def _api_base(self) -> str:
        """SSRF 防护：只允许 HTTPS + 显式白名单主机，且 URL 不得携带凭据。"""
        base = self._settings.github_api_base.rstrip("/")
        parsed = urlsplit(base)
        allowed = {
            host.strip().lower()
            for host in self._settings.github_allowed_hosts.split(",")
            if host.strip()
        }
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.hostname.lower() not in allowed
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
        ):
            raise GithubTargetError(
                f"GITHUB_API_BASE 不在白名单内：{base!r}；"
                "仅允许 https 且主机命中 GITHUB_ALLOWED_HOSTS"
            )
        return base

    async def fetch_readme(
        self, full_name: str, *, etag: str | None = None
    ) -> FetchedReadme | None:
        """返回 None 表示仓库没有 README（404）；unchanged=True 表示 304。"""
        validate_full_name(full_name)
        client = self._connect()
        headers = {"If-None-Match": etag} if etag else {}
        url = f"/repos/{full_name}/readme"

        last_error: Exception | None = None
        for attempt in range(max(1, self._settings.github_max_retries)):
            try:
                await self._limiter.acquire()
                response = await client.get(url, headers=headers)
            except httpx.HTTPError as exc:
                last_error = exc
                await self._sleep(attempt, None)
                continue

            if response.status_code == 304:
                return FetchedReadme("", None, etag, None, 0, unchanged=True)
            if response.status_code in (404, 451):
                return None
            if response.status_code == 401:
                raise GithubFetchError("GitHub Token 无效或权限不足")
            if response.status_code in (403, 429) or response.status_code >= 500:
                last_error = GithubFetchError(f"GitHub 返回 {response.status_code}")
                await self._sleep(attempt, response)
                continue
            if response.status_code >= 400:
                last_error = GithubFetchError(f"GitHub 返回 {response.status_code}")
                await self._sleep(attempt, None)
                continue

            return self._parse(response)

        raise GithubFetchError(f"README 拉取失败：{full_name}（{last_error}）")

    async def _resolve_manifest_path(
        self, client: httpx.AsyncClient, full_name: str, candidate: str
    ) -> str | None:
        """contents API 不支持通配符：含 * 的候选先列仓库根目录再按文件名匹配。"""
        if "*" not in candidate:
            return candidate
        try:
            await self._limiter.acquire()
            response = await client.get(f"/repos/{full_name}/contents/")
        except httpx.HTTPError as exc:
            logger.warning("manifest_list_failed", repo=full_name, error=type(exc).__name__)
            return None
        if response.status_code in (403, 429):
            logger.warning("manifest_rate_limited", repo=full_name, status=response.status_code)
            return None
        if response.status_code >= 400:
            return None
        body = response.json()
        if not isinstance(body, list):
            return None
        for entry in body:
            name = str(entry.get("name") or "") if isinstance(entry, dict) else ""
            if name and fnmatch.fnmatchcase(name, candidate):
                return name
        return None

    async def fetch_manifest(
        self, full_name: str, *, language: str | None
    ) -> FetchedManifest | None:
        """抓取一个关键 manifest（依赖/部署信息）；没有则返回 None。"""
        validate_full_name(full_name)
        client = self._connect()
        for candidate in manifest_paths(language):
            path = await self._resolve_manifest_path(client, full_name, candidate)
            if not path:
                continue
            try:
                await self._limiter.acquire()
                response = await client.get(f"/repos/{full_name}/contents/{path}")
            except httpx.HTTPError as exc:
                logger.warning(
                    "manifest_fetch_failed", repo=full_name, path=path, error=type(exc).__name__
                )
                continue
            if response.status_code in (404, 451):
                continue
            if response.status_code == 403 or response.status_code == 429:
                logger.warning("manifest_rate_limited", repo=full_name, status=response.status_code)
                return None
            if response.status_code >= 400:
                logger.warning(
                    "manifest_fetch_failed", repo=full_name, path=path, status=response.status_code
                )
                continue
            body = response.json()
            if isinstance(body, list):  # 目录：跳过
                continue
            raw = body.get("content") if isinstance(body, dict) else None
            if not isinstance(raw, str) or not raw:
                continue
            try:
                text = base64.b64decode(raw).decode("utf-8", errors="ignore")
            except (ValueError, UnicodeDecodeError):
                continue
            # Manifests are source files rather than Markdown. Preserve XML/YAML
            # structure for deterministic summaries and evidence excerpts.
            text = text.replace("\r\n", "\n").strip()[:MAX_MANIFEST_CHARS]
            if not text:
                continue
            content = f"# {path}\n{text}"
            return FetchedManifest(
                path=path,
                content=content,
                sha=str(body.get("sha") or "") or None,
                source_url=str(body.get("html_url") or "") or None,
                token_count=estimate_tokens(content),
            )
        return None

    def _parse(self, response: httpx.Response) -> FetchedReadme:
        body = response.json()
        content = ""
        if isinstance(body, dict):
            raw = body.get("content")
            encoding = body.get("encoding")
            if isinstance(raw, str) and raw:
                try:
                    text = base64.b64decode(raw) if encoding == "base64" else raw
                    content = text.decode("utf-8", errors="ignore")
                except (ValueError, UnicodeDecodeError):
                    content = ""
        content = clean_markdown(content)[:MAX_CONTENT_CHARS]
        return FetchedReadme(
            content=content,
            sha=str(body.get("sha") or "") or None if isinstance(body, dict) else None,
            etag=response.headers.get("etag"),
            source_url=str(body.get("html_url") or "") or None if isinstance(body, dict) else None,
            token_count=estimate_tokens(content),
        )

    async def _sleep(self, attempt: int, response: httpx.Response | None) -> None:
        delay = self._settings.github_backoff_seconds * (2**attempt)
        if response is not None:
            retry_after = response.headers.get("retry-after")
            if retry_after and retry_after.isdigit():
                delay = max(delay, float(retry_after))
        logger.warning("github_backoff", attempt=attempt, delay=round(delay, 2))
        await asyncio.sleep(min(delay, 30.0))

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None


def manifest_paths(language: str | None) -> tuple[str, ...]:
    if not language:
        return DEFAULT_MANIFESTS
    return MANIFEST_CANDIDATES.get(language, DEFAULT_MANIFESTS)
