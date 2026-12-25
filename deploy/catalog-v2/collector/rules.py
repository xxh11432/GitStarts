"""Pure classification and scoring rules. All ages use the same UTC reference day."""

from datetime import date
import json
import math
from pathlib import Path
import re


def config(name):
    return json.loads(
        (Path(__file__).parents[1] / "rules" / (name + ".json")).read_text(
            encoding="utf8"
        )
    )


ALIASES = config("topic_aliases")
SLUGS = {k.lower(): v for k, v in config("language_slugs").items()}
NOISE = set(config("noise_topics"))
CURATED = set(config("curated_whitelist"))
EXCLUDE = config("exclude_rules")
TRACKS = {"agent": "AI Agent", "backend": "后端开发", "fullstack": "全栈开发"}
KINDS = {"single_skill", "skill_pack", "mcp_server", "coding_harness"}
WEIGHTS = dict(
    has_docker_compose=10,
    has_dockerfile=5,
    has_env_example=5,
    has_manifest=6,
    has_tests=4,
    has_readme_setup=5,
)
COMPOSE = {"compose.yaml", "compose.yml", "docker-compose.yaml", "docker-compose.yml"}
MANIFESTS = set(
    "package.json pyproject.toml requirements.txt go.mod pom.xml build.gradle build.gradle.kts cargo.toml gemfile composer.json mix.exs".split()
)
KEYWORDS = {
    "AI Agent": "ai|ml|llms?|agents?|agentic|rag|langchain|langgraph|ollama|chatbot|retrieval-augmented-generation|智能体|大模型",
    "后端开发": "backend|back-end|spring-?boot|fastapi|rest-api|grpc|microservices?|nestjs|gin|django|expressjs|api-gateway|rbac|oauth2|jwt|message-queue|后端",
    "全栈开发": "full-?stack|saas|supabase|mern|next-?js|prisma|nuxtjs|ecommerce|全栈",
    "前端开发": "frontend|ui|react|vue|angular|前端",
    "开发工具": "cli|ide|editor|developer-tools|开发工具",
    "DevOps": "devops|ci|kubernetes|terraform|docker|监控",
    "数据库": "db|database|postgresql|mysql|redis|数据库",
    "安全": "security|encryption|安全",
    "移动开发": "android|ios|flutter|移动端",
}


def words(pattern, value):
    return re.findall(r"(?<![a-z0-9])(?:" + pattern + r")(?![a-z0-9])", value, re.I)


def slugify(name):
    name = name.lower().strip()
    return SLUGS.get(name, re.sub("[^a-z0-9]+", "-", name).strip("-"))


def topics(values):
    return sorted({ALIASES.get(t, t) for t in map(str.lower, values) if t not in NOISE})


def listing(r):
    title = " ".join([r["full_name"].split("/")[-1], *r["topics"]])
    return bool(
        words(EXCLUDE["lists"], title)
        or re.search(EXCLUDE["chinese_lists"], title + " " + r["description"])
        or re.search(
            r"\b(?:curated (?:list|collection)|list of (?:useful|awesome|free)|awesome list)\b",
            r["description"],
            re.I,
        )
    )


def categorize(r):
    if r.get("pool_type") == "skill":
        return "Agent Skill"
    if listing(r):
        return "其他"
    if r.get("track") in TRACKS:
        return TRACKS[r["track"]]
    fields = [
        (" ".join(r["topics"]), 3),
        (r["description"], 2),
        (r.get("language") or "", 1),
    ]
    scores = {
        k: sum(len(words(p, s)) * w for s, w in fields) for k, p in KEYWORDS.items()
    }
    return max(scores, key=scores.get) if any(scores.values()) else "其他"


def local_signals(files, readme):
    f = {x.lower() for x in files}
    return dict(
        has_docker_compose=bool(COMPOSE & f),
        has_dockerfile="dockerfile" in f,
        has_env_example=bool(f & {".env.example", ".env.sample", ".env.template"}),
        has_manifest=bool(MANIFESTS & f),
        has_tests=bool(f & {"tests", "test", "__tests__", "spec", "src/test"}),
        has_readme_setup=bool(
            re.search(
                r"quick[- ]?start|getting[- ]started|local development|installation|docker[- ]compose up|npm run dev|本地运行|快速开始|部署",
                readme.encode()[:8192].decode(errors="ignore"),
                re.I,
            )
        ),
    )


def deploy_mode(r):
    cli = bool(
        set(r["files"]) & {"cli.py", "cli", "bin", "cmd", "__main__.py"}
        or words("cli|command-line", r["description"])
    )
    if cli and (r["has_docker_compose"] or r["has_dockerfile"]):
        return "hybrid"
    if r["has_docker_compose"]:
        return "docker-compose"
    if r["has_dockerfile"]:
        return "docker"
    return "local-cli" if cli else "local-dev" if r["has_manifest"] else None


def difficulty(r):
    text = " ".join([r["description"], *r["topics"]])
    if r["size_kb"] > 40960 or words(
        "distributed|microservices?|kubernetes|compiler|database-engine|multi-agent|kernel|runtime|分布式|微服务",
        text,
    ):
        return "advanced"
    if (
        r["size_kb"] < 10240
        and r.get("language_count") == 1
        and (
            r["stars"] < 3000
            or words("starter|minimal|tutorial|demo|example|simple|toy", text)
        )
    ):
        return "beginner"
    return "intermediate"


def local_score(r):
    return sum(weight for signal, weight in WEIGHTS.items() if r[signal])


def learn_score(r):
    size, age, stars = r["size_kb"], r["inactive_days"], r["stars"]
    scope = (
        20
        if 1024 <= size <= 30720
        else 15
        if 30720 < size <= 81920
        else 14
        if 300 <= size < 1024
        else 8
        if 81920 < size <= 153600
        else 3
    )
    fresh = (
        15
        if age <= 30
        else 12
        if age <= 90
        else 8
        if age <= 180
        else 4
        if age <= 365
        else 0
    )
    sweet = (
        15
        if 500 <= stars <= 5000
        else 12
        if 200 <= stars <= 12000
        else 8
        if 12000 < stars <= 20000
        else 7
        if 80 <= stars < 200
        else 4
        if 20000 < stars <= 30000
        else 1
        if stars > 30000
        else 0
    )
    docs = 4 if r.get("license") not in (None, "", "NOASSERTION") else 0
    docs += 3 * (len(r["description"].strip()) >= 20) + 3 * (
        1024 <= r["readme_bytes"] <= 40960
    )
    tests = 3 * r["has_tests"] + 2 * bool(
        set(r["files"]) & {"Makefile", ".github", ".devcontainer"}
    )
    return local_score(r) + scope + fresh + sweet + docs + tests


def blocked(r):
    if r["full_name"].lower() in EXCLUDE["review_exclusions"]:
        return "manual_review"
    if re.search(
        "post.exploitation|zero.days|offensive security|malware|exploit toolkit|credential theft",
        r["description"],
        re.I,
    ):
        return "off_topic"
    fields = " ".join(
        [
            r["full_name"],
            *r["topics"],
            *r["files"],
            r["description"],
            r.get("readme", ""),
        ]
    )
    for key in ("cursor", "dify", "spam"):
        if re.search(EXCLUDE[key], fields, re.I):
            return key
    if words("dify", " ".join([r["full_name"], *r["topics"]])):
        return "dify"
    return None


def skill_kind(r):
    if blocked(r):
        return None
    f = {s.lower() for s in r["files"]}
    t = set(topics(r["topics"]))
    desc = r["description"]
    if "skill.md" in f or any(p.count("/") == 1 and p.endswith("/skill.md") for p in f):
        return "single_skill"
    if "skills" in f and (
        "skill.md" in r.get("readme", "").lower()
        or t & {"agent-skills", "codex-skills", "claude-code", "codex"}
    ):
        return "skill_pack"
    if re.search(r"(claude code|codex|agent) skill\b", desc, re.I):
        return "single_skill"
    if t & {"agent-skills", "codex-skills", "claude-code-skills"} and (
        "skill.md" in r.get("readme", "").lower() or words("skills", " ".join(f))
    ):
        return "skill_pack"
    server = words("mcp[- ]?servers?|mcp 服务|mcp服务器", r["full_name"] + " " + desc)
    if (
        f & {"mcp.json", "server.json"}
        or t & {"mcp-server", "mcp-servers"}
        or (server and t & {"mcp"})
    ) and r["has_manifest"]:
        return "mcp_server"
    if (
        f & {".claude-plugin", "hooks", "subagents"}
        or (
            f & {".codex", "agents.md"}
            and words("harness|hooks|subagents|workflow", desc)
        )
    ) and t & {"claude-code", "codex", "agent-workflow", "claude-code-plugin"}:
        return "coding_harness"
    return None


def learn_reject(r, track):
    if listing(r):
        return "list"
    if re.search(
        r"\b(?:deprecated|unmaintained|no longer maintained|collection of|archived|books)\b|已弃用|停止维护",
        r["description"],
        re.I,
    ):
        return "deprecated_or_list"
    if re.match(EXCLUDE["giants"], r["full_name"], re.I):
        return "giant"
    if (r.get("language") or "").lower() in EXCLUDE["languages"]:
        return "language"
    if not 100 <= r["size_kb"] <= 153600:
        return "size"
    if not 80 <= r["stars"] <= (50000 if r["has_docker_compose"] else 30000):
        return "stars"
    if r["inactive_days"] > (180 if track == "agent" or r["stars"] < 200 else 365):
        return "stale"
    if not (r["has_manifest"] or r["has_dockerfile"] or r["has_docker_compose"]):
        return "no_manifest"
    if track == "agent" and re.search(
        r"fine[- ]?tun(ing|e)|train(ing)? (your |a )?(llm|model)|proxy patch|deep.learning course|design language",
        r["description"],
        re.I,
    ):
        return "off_topic"
    if track == "backend" and re.search(
        "front[- ]?end framework|UI component", r["description"], re.I
    ):
        return "off_topic"
    if track == "fullstack":
        desc = r["description"]
        if re.search(
            r"\b(plugin|library|sdk|components|kubernetes|command.line tool|cli tool|full.stack rl)\b",
            desc,
            re.I,
        ):
            return "off_topic"
        f = {s.lower() for s in r["files"]}
        stack = words(
            "full[- ]?stack|saas|mern|全栈|前后端|后台管理",
            desc + " " + " ".join(r["topics"]),
        )
        ui = f & {
            "frontend",
            "web",
            "ui",
            "client",
            "app",
            "pages",
            "components",
            "next.config.js",
            "next.config.ts",
            "next.config.mjs",
        }
        server = f & {
            "server",
            "api",
            "prisma",
            "backend",
            "supabase",
            "services",
            "database",
            "migrations",
            "db",
        }
        framework = set(r["topics"]) & {
            "nextjs",
            "next-js",
            "nuxtjs",
            "supabase",
            "prisma",
            "self-hosted",
            "ecommerce",
        }
        app = words(
            "web app|platform|dashboard|cms|management|blog|collaboration|管理|平台|博客|商城|系统",
            desc,
        )
        if not (
            stack
            or (ui and server)
            or (framework and (ui or server or app))
            or (r["has_docker_compose"] and (ui or server or "package.json" in f))
        ):
            return "no_fullstack_evidence"
    if r["stars"] < 200 and local_score(r) < 3:
        return "local_score"
    if (
        r["is_template"] or words("starter|template|boilerplate", " ".join(r["topics"]))
    ) and not r["has_readme_setup"]:
        return "empty_starter"
    return None


def classify(raw, day):
    r = raw.copy()
    if r["archived"] or r["disabled"] or r["is_fork"]:
        return None, "inactive_or_fork"
    reason = blocked(r)
    if reason:
        return None, reason
    age = (day - date.fromisoformat(r["created_at"][:10])).days
    r["inactive_days"] = (day - date.fromisoformat(r["pushed_at"][:10])).days
    signals = local_signals(r["files"], r["readme"])
    r.update(signals)
    r["local_signals"] = {
        k: bool(v)
        for k, v in zip(
            [
                "hasDockerCompose",
                "hasDockerfile",
                "hasEnvExample",
                "hasManifest",
                "hasTests",
                "hasReadmeSetup",
            ],
            signals.values(),
        )
    }
    kind = skill_kind(r)
    evidence = set(r["sources"])
    if words(
        "full[- ]?stack|全栈|前后端分离|saas|mern",
        r["description"] + " " + " ".join(r["topics"]),
    ):
        evidence.add("fullstack")
    tracks = [t for t in TRACKS if t in evidence and not learn_reject(r, t)]
    if "fullstack" in tracks and "fullstack" in r["sources"]:
        tracks.remove("fullstack")
        tracks.insert(0, "fullstack")
    hot = (
        "trending" in r["sources"]
        and r["inactive_days"] <= 30
        and (r["stars"] >= 200 or age <= 30)
    )
    if (
        kind
        and r["stars"] >= 50
        and r["inactive_days"] <= 180
        and len(r["readme"].strip()) >= 300
        and not words(
            "awesome|awesome-list|prompt-list",
            r["full_name"] + " " + " ".join(r["topics"]),
        )
    ):
        pool = "skill"
    elif tracks:
        pool = "learnable"
    elif (
        hot
        and not listing(r)
        and len(r["description"].strip()) >= 12
        and len(r["readme"]) >= 300
        and not re.search(
            "免激活|破甲|不限速|破解|盗版|gate-free|no license key|no activation|cracked|game launcher|mod launcher|cve-20|by[ -]?pass|music producers|captcha solver|nothing to see|compressor plugin|synthesizer plugin|vst[23]? plugin|ps5|xbox|carplay|license activation|free download|wallpaper|audioplugin",
            r["description"] + " " + r["full_name"],
            re.I,
        )
        and (
            r["has_manifest"]
            or r["has_dockerfile"]
            or r["has_docker_compose"]
            or (r["language"] or "").lower()
            in ("rust", "c", "c++", "go", "java", "swift", "kotlin", "zig")
        )
    ):
        pool = "trending"
    else:
        return None, learn_reject(
            r, next(iter(r["sources"]))
        ) or "off_topic_or_skill_evidence"
    estimated = math.floor(r["stars"] * 7 / max(1, age) + 0.5) if age <= 90 else None
    r.update(
        pool_type=pool,
        track=tracks[0] if pool == "learnable" else None,
        tracks=tracks if pool == "learnable" else [],
        skill_kind=kind if pool == "skill" else None,
        deploy_mode=deploy_mode(r),
        difficulty=difficulty(r),
        learn_score=learn_score(r),
        is_hot_featured=int(hot and pool != "trending"),
        catalog_version=2,
        delta_source="estimated" if estimated is not None else "pending",
        star_delta_7d=estimated,
        star_delta_30d=None,
        velocity_score=round(math.log10((estimated or 0) + 1) * 70),
    )
    r.update(category=categorize(r), topics=topics(r["topics"]))
    r.pop("readme")
    return r, None
