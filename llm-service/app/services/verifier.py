"""确定性输出核验器（Runtime Harness ⑤ 双层验证与自愈层，0 LLM）。

核验四项硬约束（方案 2 / 3 / 4.1 / 5 W2-4）：
1. `owner/repo` 白名单核验：拦截正文中引用但不在 `allowed_repos` 中的幻觉仓库，
   自动过滤 MIME 类型（`application/json`、`text/plain`）、协议（`http/https`）、
   部署与技术栈斜杠词组（`self-hosted/docker`、`Python/Go`）、文件路径等非仓库模式；
2. 许可证一致性核验：正文中针对白名单仓库断言的 SPDX 许可证若与 `repo_licenses` 中已知值矛盾，
   产出 `license_mismatch` 违规（支持否定句过滤与多仓分句归属）；
3. 禁推项拦截：与 `app.services.intent_routing` 规则保持一致，拦截 `Cursor Rules`、
   `Dify Workflow`（大小写不敏感）及自定义 `banned_terms`；
4. raw HTML 与非法链接协议拦截：拦截 `<script`、`<iframe`、`<img onerror`、`<div>` 等
   raw HTML 标签以及 `javascript:`、`data:`、`vbscript:` 等非 `http(s)` 链接，
   在 `sanitized_text` 中执行剥离净化，并在 `mode="append"` 且存在违规时生成短小客观的流尾注记。
"""

from __future__ import annotations

import html
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

import structlog

logger = structlog.get_logger("verifier")

VerifyMode = Literal["append", "retry"]
ViolationCode = Literal[
    "unverified_repo",
    "license_mismatch",
    "banned_term",
    "raw_html",
    "unsafe_link",
]

DEFAULT_BANNED_TERMS: tuple[str, ...] = ("Cursor Rules", "Dify Workflow")
_VALID_MODES: frozenset[str] = frozenset({"append", "retry"})

# 与 app/services/intent_routing.py:_EXCLUDED_SKILL 严格对齐
_BUILTIN_BANNED_PATTERNS: dict[str, re.Pattern[str]] = {
    "cursor rules": re.compile(r"cursor[\s._/-]*rules?", re.I),
    "dify workflow": re.compile(r"dify[\s._/-]*(?:workflows?|工作流)", re.I),
}

_GITHUB_URL_REPO_RE = re.compile(
    r"https?://(?:www\.)?github\.com/"
    r"([A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?)"
    r"/([A-Za-z0-9._-]{1,100})",
    re.I,
)
_NON_GITHUB_URL_RE = re.compile(
    r"https?://(?!(?:www\.)?github\.com/)[^\s)>\]\"'`]+",
    re.I,
)
# 独立两段式 owner/repo：前后不得紧邻路径斜杠、点号、协议冒号、@ 或标识符字符
_BARE_OWNER_REPO_RE = re.compile(
    r"(?<![A-Za-z0-9_./:@\\-])"
    r"([A-Za-z0-9][A-Za-z0-9_-]{0,38})"
    r"/([A-Za-z0-9][A-Za-z0-9._-]{0,99})"
    r"(?![A-Za-z0-9_./-])"
)

_GITHUB_RESERVED_OWNERS: frozenset[str] = frozenset(
    {
        "about",
        "account",
        "apps",
        "blog",
        "collections",
        "contact",
        "customer-stories",
        "enterprise",
        "events",
        "explore",
        "features",
        "gist",
        "issues",
        "join",
        "login",
        "marketplace",
        "new",
        "notifications",
        "orgs",
        "pricing",
        "pulls",
        "readme",
        "search",
        "security",
        "sessions",
        "settings",
        "signup",
        "site",
        "sponsors",
        "team",
        "topics",
        "trending",
        "users",
    }
)

_MIME_PREFIXES: frozenset[str] = frozenset(
    {
        "application",
        "audio",
        "example",
        "font",
        "image",
        "message",
        "model",
        "multipart",
        "text",
        "video",
    }
)

_PATH_PREFIXES: frozenset[str] = frozenset(
    {
        "api",
        "app",
        "assets",
        "backend",
        "bin",
        "build",
        "client",
        "clients",
        "cmd",
        "common",
        "components",
        "conf",
        "config",
        "configs",
        "controllers",
        "core",
        "data",
        "db",
        "deploy",
        "dist",
        "doc",
        "docs",
        "etc",
        "eval",
        "examples",
        "fixtures",
        "frontend",
        "graphs",
        "home",
        "include",
        "internal",
        "lib",
        "libs",
        "logs",
        "mapper",
        "migrations",
        "models",
        "nginx",
        "node_modules",
        "opt",
        "origin",
        "out",
        "packages",
        "pages",
        "pkg",
        "public",
        "refs",
        "release",
        "releases",
        "resources",
        "root",
        "routes",
        "sbin",
        "schemas",
        "scripts",
        "security",
        "server",
        "service",
        "services",
        "src",
        "static",
        "styles",
        "target",
        "temp",
        "templates",
        "test",
        "tests",
        "tmp",
        "tools",
        "types",
        "usr",
        "utils",
        "var",
        "vendor",
        "views",
        "web",
        "worker",
        "workers",
    }
)

_NON_REPO_FILE_EXTENSIONS: tuple[str, ...] = (
    ".cfg",
    ".conf",
    ".csv",
    ".dockerfile",
    ".env",
    ".gif",
    ".gz",
    ".htm",
    ".html",
    ".ico",
    ".ini",
    ".jar",
    ".java",
    ".jpeg",
    ".jpg",
    ".json",
    ".jsonl",
    ".kt",
    ".lock",
    ".log",
    ".md",
    ".pdf",
    ".pem",
    ".png",
    ".properties",
    ".proto",
    ".sql",
    ".svg",
    ".tar",
    ".toml",
    ".tsx",
    ".tsv",
    ".txt",
    ".vue",
    ".webp",
    ".whl",
    ".xml",
    ".yaml",
    ".yml",
    ".zip",
)

_UNIT_OR_VERSION_RE = re.compile(
    r"^(?:v?\d+(?:\.\d+)*|s|sec|secs|second|seconds|ms|min|mins|minute|minutes|"
    r"h|hr|hrs|hour|hours|d|day|days|mo|month|yr|year|b|kb|mb|gb|tb|qps|rps|tps)$",
    re.I,
)

# 常见技术概念词表：当斜杠左右两侧均属于通用技术词时过滤误报。
_GENERIC_TECH_TERMS: frozenset[str] = frozenset(
    {
        "a",
        "ab",
        "acl",
        "active",
        "agent",
        "agents",
        "agpl",
        "agpl-3.0",
        "ai",
        "amd64",
        "and",
        "android",
        "angular",
        "apache",
        "apache-2.0",
        "api",
        "app",
        "arm",
        "arm64",
        "asr",
        "async",
        "auth",
        "await",
        "aws",
        "azure",
        "b",
        "backend",
        "bash",
        "bm25",
        "bsd",
        "bsd-2-clause",
        "bsd-3-clause",
        "c",
        "caddy",
        "cc0",
        "cd",
        "chat",
        "chunk",
        "chunks",
        "ci",
        "cli",
        "client",
        "cloud",
        "commercial",
        "compare",
        "compose",
        "cons",
        "container",
        "cpu",
        "cpp",
        "csharp",
        "css",
        "cv",
        "darwin",
        "dart",
        "data",
        "db",
        "desktop",
        "dev",
        "devops",
        "disk",
        "django",
        "doc",
        "docker",
        "docker-compose",
        "docs",
        "elasticsearch",
        "elixir",
        "false",
        "fastapi",
        "file",
        "flask",
        "follower",
        "fork",
        "forks",
        "free",
        "frontend",
        "full-stack",
        "fullstack",
        "gcp",
        "git",
        "github",
        "gitlab",
        "go",
        "golang",
        "gpl",
        "gpl-2.0",
        "gpl-3.0",
        "gpu",
        "graphql",
        "grpc",
        "gui",
        "helm",
        "hit",
        "html",
        "http",
        "http2",
        "http3",
        "https",
        "i",
        "i18n",
        "ide",
        "in",
        "index",
        "input",
        "io",
        "ios",
        "ip",
        "isc",
        "issue",
        "issues",
        "java",
        "javascript",
        "json",
        "jwt",
        "k8s",
        "kafka",
        "key",
        "kotlin",
        "kubernetes",
        "l10n",
        "ldap",
        "leader",
        "lgpl",
        "lgpl-2.1",
        "lgpl-3.0",
        "license",
        "linux",
        "llm",
        "local",
        "lua",
        "mac",
        "macos",
        "main",
        "manifest",
        "markdown",
        "master",
        "match",
        "memory",
        "milvus",
        "miss",
        "mit",
        "ml",
        "mlops",
        "mobile",
        "model",
        "mongodb",
        "mpl",
        "mpl-2.0",
        "mysql",
        "n",
        "name",
        "nextjs",
        "nginx",
        "nlp",
        "no",
        "no-code",
        "node",
        "nodejs",
        "none",
        "o",
        "oauth",
        "oauth2",
        "ocr",
        "off",
        "oidc",
        "on",
        "on-prem",
        "on-premise",
        "open-source",
        "opensource",
        "opensearch",
        "or",
        "org",
        "os",
        "osx",
        "out",
        "output",
        "owner",
        "paid",
        "passive",
        "pgvector",
        "php",
        "podman",
        "postgres",
        "postgresql",
        "pr",
        "primary",
        "private",
        "prod",
        "production",
        "project",
        "prompt",
        "proprietary",
        "pros",
        "prs",
        "pub",
        "public",
        "py",
        "python",
        "qa",
        "qdrant",
        "r",
        "rabbitmq",
        "rag",
        "ram",
        "rbac",
        "react",
        "read",
        "readme",
        "redis",
        " release",
        "replica",
        "repo",
        "repository",
        "req",
        "request",
        "res",
        "response",
        "rest",
        "ruby",
        "rust",
        "saas",
        "saml",
        "scala",
        "sdk",
        "search",
        "self-host",
        "self-hosted",
        "server",
        "shell",
        "skill",
        "skills",
        "slave",
        "spring",
        "sql",
        "sqlite",
        "ssd",
        "ssh",
        "ssl",
        "sso",
        "sspl",
        "staging",
        "star",
        "stars",
        "sub",
        "summary",
        "svelte",
        "swift",
        "sync",
        "tcp",
        "test",
        "tls",
        "token",
        "tokens",
        "tool",
        "tools",
        "traefik",
        "true",
        "ts",
        "tts",
        "tui",
        "typescript",
        "udp",
        "ui",
        "unknown",
        "unlicense",
        "unix",
        "user",
        "ux",
        "value",
        "vector",
        "vue",
        "web",
        "websocket",
        "win",
        "windows",
        "workflow",
        "workflows",
        "write",
        "ws",
        "wss",
        "x64",
        "x86",
        "x86_64",
        "xml",
        "yaml",
        "yes",
        "yml",
        "zig",
    }
)

_UNKNOWN_LICENSES: frozenset[str] = frozenset(
    {"", "none", "unknown", "noassertion", "other", "null", "n/a"}
)

# 顺序敏感：AGPL / LGPL 必须先于 GPL 匹配，BSD 细分先于通用 BSD 匹配
_LICENSE_DETECTORS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("AGPL-3.0", re.compile(r"\bAGPL(?:[-\s]?v?3(?:\.0)?(?:-(?:only|or-later))?)?\b", re.I)),
    ("LGPL-3.0", re.compile(r"\bLGPL[-\s]?v?3(?:\.0)?(?:-(?:only|or-later))?\b", re.I)),
    ("LGPL-2.1", re.compile(r"\bLGPL[-\s]?v?2(?:\.1)?(?:-(?:only|or-later))?\b", re.I)),
    ("LGPL", re.compile(r"\bLGPL\b(?![-\s]?v?[23])", re.I)),
    (
        "GPL-3.0",
        re.compile(r"(?<![A-Za-z])GPL[-\s]?v?3(?:\.0)?(?:-(?:only|or-later))?\b", re.I),
    ),
    (
        "GPL-2.0",
        re.compile(r"(?<![A-Za-z])GPL[-\s]?v?2(?:\.0)?(?:-(?:only|or-later))?\b", re.I),
    ),
    ("GPL", re.compile(r"(?<![A-Za-z])GPL\b(?![-\s]?v?[23])", re.I)),
    (
        "Apache-2.0",
        re.compile(r"\bApache(?:\s+License)?[-\s]+v?2(?:\.0)?\b", re.I),
    ),
    ("BSD-3-Clause", re.compile(r"\b(?:BSD[-\s]?3(?:[-\s]?Clause)?|3-Clause\s+BSD)\b", re.I)),
    ("BSD-2-Clause", re.compile(r"\b(?:BSD[-\s]?2(?:[-\s]?Clause)?|2-Clause\s+BSD)\b", re.I)),
    ("0BSD", re.compile(r"\b0BSD\b", re.I)),
    ("BSD", re.compile(r"\bBSD\b(?![-\s]?[23])", re.I)),
    ("MIT", re.compile(r"\bMIT\b", re.I)),
    ("MPL-2.0", re.compile(r"\bMPL(?:[-\s]?v?2(?:\.0)?)?\b", re.I)),
    ("SSPL-1.0", re.compile(r"\bSSPL(?:[-\s]?v?1(?:\.0)?)?\b", re.I)),
    ("BUSL-1.1", re.compile(r"\b(?:BUSL[-\s]?1\.1|BSL[-\s]?1\.[01])\b", re.I)),
    ("ISC", re.compile(r"\bISC\b")),
    ("Unlicense", re.compile(r"\bUnlicense\b", re.I)),
    ("CC0-1.0", re.compile(r"\bCC0(?:[-\s]?1\.0)?\b", re.I)),
)

_NEGATION_PREFIX_RE = re.compile(
    r"(?:排除(?:了)?|不含|并非|不是|而非|不同于|非|避免|不要|不用|拒绝|不采用|不使用|"
    r"\b(?:not|no|non|without|excluding|exclude[ds]?|avoid(?:ing)?|unlike|instead\s+of))\s*"
    r"[\(（\"'`\[【\s]{0,4}$",
    re.I,
)
_HEADING_LINE_RE = re.compile(r"^\s*(?:#{1,6}\s+|\d+\.\s+\*{1,2})")
_LICENSE_HINT_RE = re.compile(r"许可|协议|开源协议|授权|\blicense\b|\blicensed\b|\bspdx\b", re.I)

# Raw HTML 与危险容器检测（排除数学不等式与泛型如 List<String>）
_HTML_TAG_NAMES = (
    "script|iframe|object|embed|applet|svg|math|style|link|meta|base|form|input|button|"
    "textarea|select|option|video|audio|source|track|canvas|frame|frameset|marquee|blink|"
    "html|head|body|div|span|p|a|img|table|thead|tbody|tfoot|tr|td|th|ul|ol|li|dl|dt|dd|"
    "br|hr|h[1-6]|details|summary|dialog|template|slot|noscript|blockquote|pre|section|"
    "article|nav|aside|header|footer|main|figure|figcaption"
)
_PAIRED_DANGEROUS_HTML_RE = re.compile(
    r"<\s*(script|iframe|object|embed|style|applet|svg)\b[^>]*>.*?</\s*\1\s*>",
    re.I | re.S,
)
_ACTIVE_HTML_ATTR_TAG_RE = re.compile(
    r"<\s*[A-Za-z][A-Za-z0-9:-]*\b[^>]*(?:\bon[a-z]{2,}\s*=|\bsrcdoc\s*=|"
    r"(?:href|src|action|formaction|xlink:href)\s*=\s*['\"]?\s*(?:javascript|vbscript|data)\s*:)[^>]*>",
    re.I | re.S,
)
_RAW_HTML_TAG_RE = re.compile(
    rf"</?\s*(?:{_HTML_TAG_NAMES})(?:\s+[^<>]*|\s*/?)>",
    re.I,
)
_FENCED_CODE_RE = re.compile(r"```.*?```", re.S)
_INLINE_CODE_RE = re.compile(r"`[^`\n]+`")

# Markdown 链接 [label](target) / ![alt](target) 与尖括号自动链接 <scheme:...>
_MD_LINK_RE = re.compile(
    r"(!?)\[([^\]]*)\]\(\s*(?:<([^>\n]+)>|([^\s)\n]+))(?:\s+['\"][^)\n]*['\"])?\s*\)"
)
_AUTOLINK_SCHEME_RE = re.compile(r"<\s*([A-Za-z][A-Za-z0-9+.-]*\s*:[^>\s]+)\s*>")
_BARE_DANGEROUS_URI_RE = re.compile(
    r"(?<![A-Za-z0-9_.-])(?:javascript|vbscript)\s*:[^\s<>)\"']+|"
    r"(?<![A-Za-z0-9_.-])data\s*:\s*(?:text/html|application/javascript|image/svg\+xml)[^\s<>)\"']*",
    re.I,
)
_CTRL_WS_RE = re.compile(r"[\x00-\x20]+")


@dataclass(frozen=True)
class VerificationViolation:
    """单条确定性输出核验违规记录。"""

    code: ViolationCode
    detail: str
    subject: str = ""
    expected: str | None = None
    actual: str | None = None

    @property
    def kind(self) -> ViolationCode:
        return self.code

    def __str__(self) -> str:
        return f"{self.code}:{self.subject}" if self.subject else self.code

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "code": self.code,
            "subject": self.subject,
            "detail": self.detail,
        }
        if self.expected is not None:
            payload["expected"] = self.expected
        if self.actual is not None:
            payload["actual"] = self.actual
        return payload


@dataclass
class VerificationResult:
    """输出核验结果：`ok` 为真时 `append_note` 恒为空串。"""

    ok: bool
    violations: list[VerificationViolation] = field(default_factory=list)
    sanitized_text: str = ""
    append_note: str = ""

    @property
    def violation_codes(self) -> list[str]:
        return [item.code for item in self.violations]

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "violations": [item.to_dict() for item in self.violations],
            "violation_codes": self.violation_codes,
            "sanitized_text": self.sanitized_text,
            "append_note": self.append_note,
        }


def _canonical_spdx(raw_license: str | None) -> str | None:
    if raw_license is None:
        return None
    cleaned = raw_license.strip()
    if cleaned.lower() in _UNKNOWN_LICENSES:
        return None
    for canonical, pattern in _LICENSE_DETECTORS:
        if pattern.search(cleaned):
            return canonical
    return cleaned.upper()


def _licenses_compatible(claimed: str, known: str) -> bool:
    if claimed.lower() == known.lower():
        return True
    # 允许正文中用大类简称（如 "BSD" 或 "GPL"）概括具体的细分版本（BSD-3-Clause / GPL-3.0）
    if claimed == "BSD" and known in {"BSD-2-Clause", "BSD-3-Clause", "0BSD"}:
        return True
    if claimed == "GPL" and known in {"GPL-2.0", "GPL-3.0"}:
        return True
    return claimed == "LGPL" and known in {"LGPL-2.1", "LGPL-3.0"}


def _clean_repo_suffix(repo: str) -> str:
    cleaned = repo.strip().rstrip(".,;:!?)]}'\"")
    if cleaned.lower().endswith(".git") and len(cleaned) > 4:
        cleaned = cleaned[:-4]
    return cleaned


def _looks_like_non_repo_pair(owner: str, repo: str) -> bool:
    owner_l = owner.lower()
    repo_l = repo.lower()

    if owner.isdigit() or repo.isdigit():
        return True
    if owner.startswith(("-", "_")) or owner.endswith("-"):
        return True
    if repo in {".", ".."} or repo.startswith("-"):
        return True
    if owner_l in _MIME_PREFIXES or owner_l in _PATH_PREFIXES:
        return True
    if _UNIT_OR_VERSION_RE.match(owner_l) or _UNIT_OR_VERSION_RE.match(repo_l):
        return True
    if any(repo_l.endswith(ext) for ext in _NON_REPO_FILE_EXTENSIONS):
        return True
    return owner_l in _GENERIC_TECH_TERMS and repo_l in _GENERIC_TECH_TERMS


def extract_mentioned_repos(
    text: str,
    *,
    known_repos: Collection[str] | None = None,
) -> list[str]:
    """提取正文中引用的 `owner/repo`（去重保序），过滤 MIME、协议、路径与技术斜杠词组误报。"""
    if not text:
        return []

    known_lower = {item.strip().lower() for item in (known_repos or ()) if item and item.strip()}
    found: list[str] = []
    seen: set[str] = set()

    def _record(candidate: str) -> None:
        key = candidate.lower()
        if key not in seen:
            seen.add(key)
            found.append(candidate)

    # 1. 显式 GitHub URL 中的 owner/repo
    for match in _GITHUB_URL_REPO_RE.finditer(text):
        owner = match.group(1)
        repo = _clean_repo_suffix(match.group(2))
        if not repo or owner.lower() in _GITHUB_RESERVED_OWNERS:
            continue
        if any(repo.lower().endswith(ext) for ext in (".md", ".png", ".jpg", ".svg", ".gif")):
            continue
        _record(f"{owner}/{repo}")

    # 2. 剥离非 GitHub URL 后扫描裸 owner/repo
    scrubbed = _NON_GITHUB_URL_RE.sub(" ", text)
    scrubbed = _GITHUB_URL_REPO_RE.sub(" ", scrubbed)
    for match in _BARE_OWNER_REPO_RE.finditer(scrubbed):
        owner = match.group(1)
        repo = _clean_repo_suffix(match.group(2))
        if not repo:
            continue
        full = f"{owner}/{repo}"
        if full.lower() in known_lower:
            _record(full)
            continue
        if _looks_like_non_repo_pair(owner, repo):
            continue
        _record(full)

    return found


def _mask_code_spans(text: str) -> str:
    masked = _FENCED_CODE_RE.sub(lambda m: " " * len(m.group(0)), text)
    return _INLINE_CODE_RE.sub(lambda m: " " * len(m.group(0)), masked)


def _normalize_url_target(raw_url: str) -> str:
    unescaped = html.unescape(raw_url).strip()
    return _CTRL_WS_RE.sub("", unescaped)


def _is_safe_http_url(raw_url: str) -> bool:
    normalized = _normalize_url_target(raw_url)
    if not normalized:
        return True
    lowered = normalized.lower()
    return lowered.startswith("http://") or lowered.startswith("https://")


def _extract_claimed_licenses(segment: str) -> list[str]:
    """提取子句中未被否定修饰的 SPDX 许可证声明（重叠区间只取最长/最具体匹配）。"""
    spans: list[tuple[int, int, str]] = []
    for canonical, pattern in _LICENSE_DETECTORS:
        for match in pattern.finditer(segment):
            start, end = match.span()
            if any(not (end <= s or start >= e) for s, e, _ in spans):
                continue
            prefix = segment[max(0, start - 24) : start]
            if _NEGATION_PREFIX_RE.search(prefix):
                continue
            spans.append((start, end, canonical))
    spans.sort(key=lambda item: item[0])
    return [canonical for _, _, canonical in spans]


def _check_license_consistency(
    text: str,
    *,
    allowed_set: set[str] | None,
    repo_licenses: Mapping[str, str | None],
) -> list[VerificationViolation]:
    known_licenses: dict[str, tuple[str, str]] = {}
    for repo_name, raw_lic in repo_licenses.items():
        key = repo_name.strip().lower()
        if not key:
            continue
        if allowed_set is not None and key not in allowed_set:
            continue
        canonical = _canonical_spdx(raw_lic)
        if canonical is not None:
            known_licenses[key] = (repo_name.strip(), canonical)

    if not known_licenses:
        return []

    # 为唯一短名建立辅助索引（如 beszel -> henrygd/beszel）
    short_to_key: dict[str, str | None] = {}
    for key in known_licenses:
        parts = key.split("/")
        if len(parts) == 2 and len(parts[1]) >= 3 and parts[1] not in _GENERIC_TECH_TERMS:
            if parts[1] in short_to_key:
                short_to_key[parts[1]] = None
            else:
                short_to_key[parts[1]] = key

    repo_patterns: list[tuple[str, re.Pattern[str]]] = []
    for key, (orig_name, _) in known_licenses.items():
        repo_patterns.append(
            (
                key,
                re.compile(
                    rf"(?<![A-Za-z0-9_/-]){re.escape(orig_name)}(?![A-Za-z0-9_/-])",
                    re.I,
                ),
            )
        )
    for short, mapped_key in short_to_key.items():
        if mapped_key is not None:
            repo_patterns.append(
                (
                    mapped_key,
                    re.compile(
                        rf"(?<![A-Za-z0-9_/-]){re.escape(short)}(?![A-Za-z0-9_/-])",
                        re.I,
                    ),
                )
            )

    def _repos_in_text(chunk: str) -> list[tuple[int, str]]:
        hits: dict[str, int] = {}
        for key, pat in repo_patterns:
            m = pat.search(chunk)
            if m and (key not in hits or m.start() < hits[key]):
                hits[key] = m.start()
        return sorted(((pos, key) for key, pos in hits.items()), key=lambda pair: pair[0])

    violations: list[VerificationViolation] = []
    seen_pairs: set[tuple[str, str]] = set()
    active_section_repo: str | None = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue

        line_repos = _repos_in_text(line)
        if _HEADING_LINE_RE.match(raw_line):
            active_section_repo = line_repos[0][1] if len(line_repos) == 1 else None
        elif len(line_repos) == 1 and raw_line.lstrip().startswith(("1.", "2.", "3.", "4.", "5.")):
            active_section_repo = line_repos[0][1]
        elif len(line_repos) > 1:
            active_section_repo = None

        # Markdown 表格行：同一行内只有单一白名单仓时整行归属该仓
        if line.startswith("|") and line.endswith("|"):
            if len(line_repos) == 1:
                repo_key = line_repos[0][1]
                for claimed in _extract_claimed_licenses(line):
                    _maybe_record_license_violation(
                        repo_key,
                        claimed,
                        known_licenses=known_licenses,
                        seen_pairs=seen_pairs,
                        violations=violations,
                    )
            continue

        clauses = re.split(r"[。；;！!\n]+", line)
        for clause in clauses:
            if not clause.strip():
                continue
            clause_repos = _repos_in_text(clause)
            sub_clauses = re.split(r"[，,]+", clause) if len(clause_repos) > 1 else [clause]

            for sub in sub_clauses:
                if not sub.strip():
                    continue
                sub_repos = _repos_in_text(sub)
                target_key: str | None = None
                if len(sub_repos) == 1:
                    target_key = sub_repos[0][1]
                elif (
                    not sub_repos
                    and active_section_repo is not None
                    and _LICENSE_HINT_RE.search(sub)
                ):
                    target_key = active_section_repo

                if target_key is None:
                    continue

                for claimed in _extract_claimed_licenses(sub):
                    _maybe_record_license_violation(
                        target_key,
                        claimed,
                        known_licenses=known_licenses,
                        seen_pairs=seen_pairs,
                        violations=violations,
                    )

    return violations


def _maybe_record_license_violation(
    repo_key: str,
    claimed: str,
    *,
    known_licenses: Mapping[str, tuple[str, str]],
    seen_pairs: set[tuple[str, str]],
    violations: list[VerificationViolation],
) -> None:
    display_name, known = known_licenses[repo_key]
    if _licenses_compatible(claimed, known):
        return
    dedup_key = (repo_key, claimed)
    if dedup_key in seen_pairs:
        return
    seen_pairs.add(dedup_key)
    violations.append(
        VerificationViolation(
            code="license_mismatch",
            subject=display_name,
            expected=known,
            actual=claimed,
            detail=f"{display_name} 已知许可证为 {known}，正文宣称为 {claimed}",
        )
    )


def _check_banned_terms(text: str, banned_terms: Sequence[str]) -> list[VerificationViolation]:
    if not text or not banned_terms:
        return []
    violations: list[VerificationViolation] = []
    seen: set[str] = set()
    for term in banned_terms:
        cleaned = (term or "").strip()
        if not cleaned:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        pattern = _BUILTIN_BANNED_PATTERNS.get(key)
        if pattern is None:
            tokens = [re.escape(part) for part in cleaned.split() if part]
            if not tokens:
                continue
            pattern = re.compile(r"[\s._/-]*".join(tokens), re.I)
        if pattern.search(text):
            seen.add(key)
            violations.append(
                VerificationViolation(
                    code="banned_term",
                    subject=cleaned,
                    detail=f"命中平台禁推项：{cleaned}",
                )
            )
    return violations


def _check_and_sanitize_html_and_links(
    text: str,
) -> tuple[str, list[VerificationViolation]]:
    if not text:
        return "", []

    violations: list[VerificationViolation] = []
    raw_html_found: list[str] = []
    unsafe_links_found: list[str] = []

    # 1. 检测主动危险 HTML（即使混入行内文本也一律拦截）
    for match in _PAIRED_DANGEROUS_HTML_RE.finditer(text):
        raw_html_found.append(f"<{match.group(1).lower()}>")
    for match in _ACTIVE_HTML_ATTR_TAG_RE.finditer(text):
        tag_m = re.match(r"<\s*([A-Za-z][A-Za-z0-9:-]*)", match.group(0))
        tag_name = tag_m.group(1).lower() if tag_m else "html"
        raw_html_found.append(f"<{tag_name}>")

    # 2. 在非代码片段中检测一般 raw HTML 标签（如 <div>、<iframe ...>、<img ...>）
    unmasked = _mask_code_spans(text)
    for match in _RAW_HTML_TAG_RE.finditer(unmasked):
        tag_m = re.match(r"</?\s*([A-Za-z][A-Za-z0-9:-]*)", match.group(0))
        tag_name = tag_m.group(1).lower() if tag_m else "html"
        raw_html_found.append(f"<{tag_name}>")

    if raw_html_found:
        unique_tags = list(dict.fromkeys(raw_html_found))
        for tag in unique_tags:
            violations.append(
                VerificationViolation(
                    code="raw_html",
                    subject=tag,
                    detail=f"检测到不允许的 raw HTML 标签：{tag}",
                )
            )

    # 3. 检测并净化非 http(s) 链接
    sanitized = text
    sanitized = _PAIRED_DANGEROUS_HTML_RE.sub("", sanitized)
    sanitized = _ACTIVE_HTML_ATTR_TAG_RE.sub("", sanitized)
    if raw_html_found:
        sanitized = _strip_raw_html_outside_code(sanitized)

    def _replace_md_link(match: re.Match[str]) -> str:
        bang, label, angled_url, plain_url = match.groups()
        target = (angled_url if angled_url is not None else plain_url) or ""
        if _is_safe_http_url(target):
            return match.group(0)
        scheme = _extract_scheme_label(target)
        unsafe_links_found.append(scheme)
        return label if not bang else (label or "")

    sanitized = _MD_LINK_RE.sub(_replace_md_link, sanitized)

    def _replace_autolink(match: re.Match[str]) -> str:
        target = match.group(1)
        if _is_safe_http_url(target):
            return match.group(0)
        unsafe_links_found.append(_extract_scheme_label(target))
        return ""

    sanitized = _AUTOLINK_SCHEME_RE.sub(_replace_autolink, sanitized)

    def _replace_bare_uri(match: re.Match[str]) -> str:
        unsafe_links_found.append(_extract_scheme_label(match.group(0)))
        return ""

    sanitized = _BARE_DANGEROUS_URI_RE.sub(_replace_bare_uri, sanitized)

    if unsafe_links_found:
        for scheme in dict.fromkeys(unsafe_links_found):
            violations.append(
                VerificationViolation(
                    code="unsafe_link",
                    subject=scheme,
                    detail=f"检测到非 HTTP(S) 链接协议：{scheme}",
                )
            )

    return sanitized, violations


def _strip_raw_html_outside_code(text: str) -> str:
    """保留 Markdown 代码块与行内代码不变，仅剥离正文中裸露的 HTML 标签。"""
    preserved: list[str] = []

    def _stash(match: re.Match[str]) -> str:
        idx = len(preserved)
        preserved.append(match.group(0))
        return f"\x00CODE{idx}\x00"

    staged = _FENCED_CODE_RE.sub(_stash, text)
    staged = _INLINE_CODE_RE.sub(_stash, staged)
    cleaned = _RAW_HTML_TAG_RE.sub("", staged)

    def _restore(match: re.Match[str]) -> str:
        return preserved[int(match.group(1))]

    return re.sub(r"\x00CODE(\d+)\x00", _restore, cleaned)


def _extract_scheme_label(raw_url: str) -> str:
    normalized = _normalize_url_target(raw_url)
    if normalized.startswith("//"):
        return "protocol-relative"
    colon = normalized.find(":")
    if colon > 0:
        scheme = re.sub(r"[^A-Za-z0-9+.-]", "", normalized[:colon]).lower()
        if scheme:
            return f"{scheme}:"
    return "non-https"


def _build_append_note(violations: Sequence[VerificationViolation]) -> str:
    """构造短小客观的流尾修正注记（绝不回显原始 XSS 载荷）。"""
    if not violations:
        return ""

    notes: list[str] = []
    unverified = [
        v.subject
        for v in violations
        if v.code == "unverified_repo"
        and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", v.subject)
    ]
    if unverified:
        joined = "、".join(f"`{name}`" for name in unverified[:4])
        notes.append(f"正文中提及的 {joined} 未在本次检索证据中确认，请以候选卡片为准")

    license_fixes = [
        f"`{v.subject}` 已知许可证为 {v.expected}（非 {v.actual}）"
        for v in violations
        if v.code == "license_mismatch" and v.subject and v.expected and v.actual
    ]
    if license_fixes:
        notes.append("；".join(license_fixes[:3]))

    banned = [v.subject for v in violations if v.code == "banned_term" and v.subject]
    if banned:
        joined_banned = "、".join(banned[:3])
        notes.append(f"根据平台选型规范，{joined_banned} 不纳入推荐范围")

    if any(v.code in {"raw_html", "unsafe_link"} for v in violations):
        notes.append("已自动过滤不安全的 HTML 标签或非 HTTP(S) 链接")

    if not notes:
        notes.append("部分输出内容未通过事实或安全核验，请以检索卡片与源文档为准")

    return "\n\n> **核验提示**：" + "；".join(notes) + "。"


def verify_output(
    text: str,
    *,
    allowed_repos: Collection[str] | None,
    repo_licenses: Mapping[str, str | None] | None = None,
    banned_terms: Sequence[str] = DEFAULT_BANNED_TERMS,
    mode: VerifyMode = "append",
) -> VerificationResult:
    """确定性输出核验入口（0 LLM）。"""
    if mode not in _VALID_MODES:
        raise ValueError(f"Unsupported verify mode: {mode!r}")

    source_text = text or ""
    violations: list[VerificationViolation] = []

    allowed_set: set[str] | None = (
        {item.strip().lower() for item in allowed_repos if item and item.strip()}
        if allowed_repos is not None
        else None
    )

    # 1. owner/repo 白名单核验
    if allowed_set is not None:
        known_union = set(allowed_set)
        if repo_licenses:
            known_union.update(k.strip().lower() for k in repo_licenses if k and k.strip())
        mentioned = extract_mentioned_repos(source_text, known_repos=known_union)
        for repo_name in mentioned:
            if repo_name.lower() not in allowed_set:
                violations.append(
                    VerificationViolation(
                        code="unverified_repo",
                        subject=repo_name,
                        detail=f"正文引用了不在白名单内的仓库：{repo_name}",
                    )
                )

    # 2. 许可证一致性核验
    if repo_licenses:
        violations.extend(
            _check_license_consistency(
                source_text,
                allowed_set=allowed_set,
                repo_licenses=repo_licenses,
            )
        )

    # 3. 禁推项拦截
    violations.extend(_check_banned_terms(source_text, banned_terms))

    # 4. raw HTML 与非法链接协议检测及净化
    sanitized_text, safety_violations = _check_and_sanitize_html_and_links(source_text)
    violations.extend(safety_violations)

    ok = len(violations) == 0
    append_note = _build_append_note(violations) if (not ok and mode == "append") else ""

    if not ok:
        logger.info(
            "output_verification_failed",
            mode=mode,
            violation_codes=[v.code for v in violations],
            violation_count=len(violations),
        )

    return VerificationResult(
        ok=ok,
        violations=violations,
        sanitized_text=sanitized_text,
        append_note=append_note,
    )


class OutputVerifier:
    """可复用确定性输出核验器封装（供 ChatGraph v2 verify_and_commit 节点注入使用）。"""

    def __init__(
        self,
        *,
        allowed_repos: Collection[str] | None = None,
        repo_licenses: Mapping[str, str | None] | None = None,
        banned_terms: Sequence[str] = DEFAULT_BANNED_TERMS,
        mode: VerifyMode = "append",
    ) -> None:
        if mode not in _VALID_MODES:
            raise ValueError(f"Unsupported verify mode: {mode!r}")
        self._allowed_repos = list(allowed_repos) if allowed_repos is not None else None
        self._repo_licenses = dict(repo_licenses) if repo_licenses is not None else None
        self._banned_terms = tuple(banned_terms)
        self._mode: VerifyMode = mode

    def verify(
        self,
        text: str,
        *,
        allowed_repos: Collection[str] | None = None,
        repo_licenses: Mapping[str, str | None] | None = None,
        mode: VerifyMode | None = None,
    ) -> VerificationResult:
        return verify_output(
            text,
            allowed_repos=(allowed_repos if allowed_repos is not None else self._allowed_repos),
            repo_licenses=(repo_licenses if repo_licenses is not None else self._repo_licenses),
            banned_terms=self._banned_terms,
            mode=mode or self._mode,
        )
