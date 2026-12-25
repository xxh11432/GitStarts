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
    title = " ".join([r["full_name"], *r["topics"], r["description"]])
    # A repeated banner + tutorial + Python stub appeared on unrelated
    # projects claiming different native runtimes. Quarantine for review.
    intro = r.get("readme", "")[:600]
    if re.search(EXCLUDE["mirror"], title, re.I) or (
        "trending" in r.get("sources", [])
        and "requirements.txt" in r["files"]
        and "docs/assets/banner.svg" in intro
        and re.search(EXCLUDE["mirror_template"], intro, re.I)
    ):
        return "unverified_mirror"
    if re.search(EXCLUDE["esoteric"], title, re.I) or (
        "skill" in r.get("sources", [])
        and re.search(EXCLUDE["esoteric"], r.get("readme", ""), re.I)
    ):
        return "esoteric"
    text = title + "\n" + r.get("readme", "")
    if re.search(EXCLUDE["account"], text, re.I):
        return "account_promotion"
    # A local API gateway or an MCP setup example alone is not an ad.
    if re.search(EXCLUDE["coupon"], text, re.I) and (
        "skill" in r.get("sources", [])
        or re.search(r"赞助|充值|购买|sponsor|\d+% off", text, re.I)
    ):
        return "sponsor_promotion"
    for hit in re.finditer(EXCLUDE["promotion"], text, re.I):
        context = text[max(0, hit.start() - 180) : hit.end() + 180]
        if re.search(EXCLUDE["commercial"], context, re.I):
            return "sponsor_promotion"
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
    return _skill_kind(r)


def _skill_kind(r):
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


def agent_project(r):
    desc = r["description"]
    if re.search(EXCLUDE["retired_readme"], r.get("readme", "")[:2000], re.I):
        return False
    title = r["full_name"].split("/")[-1] + " " + desc
    if re.search(
        r"\b(?:discord bot|vector embeddings?|telegram bot|speech synthesis|"
        r"text[- ]to[- ]speech|voice cloning|routing suite|compression for|"
        r"AI provider|inference solution|authentication gateway|diff viewer|"
        r"visualization for|GPU resource manager|CLI for|UI components?)\b|"
        r"vector database|graph database|inference (?:server|proxy|engine)|"
        r"AI gateway|api gateway|ollama (?:python|javascript) library|"
        r"API traffic|trace viewer|remote access plugin|远程访问插件|"
        r"token usage|component library|rules for an AI|API wrapper|account registration|"
        r"(^| )training your own|telegram bot api|test[- ]only|"
        r"web (?:crawler|scraper)|scraping framework|爬虫框架|guidelines|coding standards|"
        r"\b(?:crawling|crawler|scraper|pretrain|proxy for|training toolkit)\b|"
        r"data[- ](?:access|provider) (?:API|SDK)|(?:data|commercial) API client|"
        r"scripted|rule[- ]based chatbot|chatbot (?:widget|component)|simple[- ]chatbot|"
        r"pre[- ]?training|training (?:engine|framework)|reinforcement learning|"
        r"\bRL (?:training|framework)|data API (?:client|SDK)|API client for|model training|fine[- ]?tun(ing|e)|"
        r"train(ing)? (your |a )?(llm|model)|proxy patch|deep.learning course|design language",
        title,
        re.I,
    ):
        return False
    # Chat transport and model-provider names alone are weak evidence.
    workflow = (
        r"agents?\b|agentic|(?:\b|graph)rag\b|langgraph|tool[- ]?calling|"
        r"function[- ]?calling|harness|AI assistant|AI workflow|MCP server|"
        r"deep research|智能体|知识库|工具调用|助手|检索增强|工作流"
    )
    if re.search(r"chat[- ]?bot (?:framework|platform)|bot framework", title, re.I):
        return bool(re.search(r"\b(?:LLM|RAG|MCP|GPT|LangChain)\b|大模型", desc, re.I))
    # Raw evidence has the README. Validation of emitted rows can only
    # recheck their persisted fields, since the README stays in the cache.
    if (
        not re.search(workflow, title, re.I)
        and "readme" in r
        and not re.search(
            workflow + r"|\b(?:MCP|LLM|GPT|LangChain|RAG|Codex|Ollama|Claude)\b|大模型",
            r["readme"] + " " + desc,
            re.I,
        )
    ):
        return False
    return bool(
        re.search(workflow, title, re.I)
        or words(
            "rag|agentic|ai-agents?|langgraph|agent-framework|agentic-rag|graphrag|"
            "ai-assistant|retrieval-augmented-generation|tool-calling|mcp-server",
            " ".join(topics(r["topics"])),
        )
    )


SERVICE_FILES = {
    "server",
    "cmd",
    "api",
    "main.go",
    "manage.py",
    "backend",
    "server.py",
    "server.js",
    "server.ts",
    "routes",
    "src/main",
}
SERVICE_DESC = (
    r"\b(?:servers?|services?|microservices?|gateway|back[- ]?end|restful|"
    r"rest[- ]api|api server|grpc|cms|admin|platform|web app|dashboard|proxy|"
    r"web framework|api framework|management system)\b|后端|服务|管理系统|平台|网关"
)


def service_evidence(r):
    files = {x.lower() for x in r["files"]}
    return sum(
        (
            bool(files & SERVICE_FILES),
            bool(r["has_docker_compose"] or r["has_dockerfile"]),
            bool(re.search(SERVICE_DESC, r["description"], re.I)),
        )
    )


def backend_project(r):
    desc = r["description"]
    if re.search(
        r"\b(?:portfolio|frontend|front-end|game mod|jdbc driver|client-side)\b|"
        r"keyring|keychain (?:interface|access)|Triton backend|backend for (?:the )?ONNX|"
        r"(?:Django|Rails).{0,60}(?:push notifications|messaging extension)|"
        r"push notifications.{0,50}(?:Django|Rails)|third.party login|登录开源组件|"
        r"WebAssembly framework|WASM frontend|client bindings|adapter module|"
        r"access library|login library|utility library",
        desc,
        re.I,
    ) or set(r["topics"]) & {
        "frontend-framework",
        "client-library",
        "api-client",
        "cryptography-library",
    }:
        return False
    if re.search(
        r"static (?:scanner|analysis|analyzer)|cryptographic framework|"
        r"schema generation|protocol buffers compiler|auto-generate openapi|"
        r"automated generation of .*schemas|generate .*spreadsheet|"
        r"前端模块|前端部分|frontend[- ]only|front[- ]end only|burpsuite|vulnerability scanner|"
        r"rate[- ]limit|authentication for|integration with|pagination|"
        r"for (?:NestJS|FastAPI|Express|Django|Laravel|Flask|Gin|Spring Boot)\b|"
        r"swagger parser|testcontainers|configuration management|cache backend|"
        r"\b(?:library|client|CLI|generator|serializer|wrapper|decorator|extension|parser|"
        r"bindings|toolkit|utilities|instrumentation|documentation|"
        r"logging|linter|validator|interceptor|ORM|adapter|mocks?|testing|assertions|"
        r"package|module|integration for|command[- ]line|connector|cache for|helpers?)\b|"
        r"插件|客户端|命令行|代码生成器|工具类|工具包|前端模板|"
        r"front[- ]?end framework|UI component|(?:kubernetes|k8s) (?:database )?operator|"
        r"operator for kubernetes|ingress controller|serverless plugin|"
        r"\b(?:SDK|plugin|middleware)\b",
        desc,
        re.I,
    ) and not re.search(r"\b(?:API server|standalone server)\b", desc, re.I):
        return False
    return service_evidence(r) > 0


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
    if track == "agent" and not agent_project(r):
        return "no_agent_workflow"
    if track == "backend" and not backend_project(r):
        return "no_backend_service"
    if track == "fullstack":
        desc = r["description"]
        if re.search(
            r"\b(plugin|library|sdk|components|kubernetes|command.line tool|cli tool|full.stack rl|"
            r"testing|mock for|test data|unit testing|generator for testing|"
            r"client for|api client|js client|javascript client|react component|"
            r"admin template|dashboard template|template for|data provider|generator|"
            r"middleware|bundle for|server[- ]only|back[- ]?end only|frontend for|ui for|"
            r"documentation|static blog|boilerplate for node|carousel|test framework|"
            r"site generator|data grid|sdk for|orm|utilities|utility|react hooks?|action wrapper|"
            r"portfolio|landing page|frontend[- ]only|front[- ]end only|static (?:site|website)|"
            r"component[- ]based web UIs?|view[- ]layer|virtual machine in webassembly|"
            r"running natively in your browser|"
            r"static files|frontend module|front[- ]end module|mock library|test library|test utilities|guide for|full[- ]stack guide|"
            r"personal (?:website|blog)|guide to|study guide|design system|ui kit)\b|前端项目|前端模块|前端部分|学习资料|个人主页",
            desc,
            re.I,
        ) or re.search(
            r"[-_](?:testing|bundle|front[-_]?end|back[-_]?end|ui|fe)(?:[-_]public)?$|^(?:jest-|prisma-fabbrica|next-test-)",
            r["full_name"].split("/")[-1],
            re.I,
        ):
            return "off_topic"
        f = {s.lower() for s in r["files"]}
        stack = words(
            "full[- ]?stack|saas|mern|全栈|前后端|后台管理",
            desc + " " + " ".join(r["topics"]),
        )
        if re.search(EXCLUDE["external_backend"], r.get("readme", ""), re.I):
            return "separate_backend"
        if "sdk" in r["topics"] and not (f & {"frontend", "client", "web"}):
            return "no_fullstack_evidence"
        # Require both sides of the app. A Next config or a root Compose
        # file is useful corroboration, but neither implies a product on its own.
        text = " ".join([desc, *topics(r["topics"])])
        ui = f & {
            "frontend",
            "web",
            "ui",
            "client",
            "app",
            "pages",
            "components",
            "apps",
            "static",
            "public",
            "templates",
            "views",
            "www",
            "webapp",
            "nuxt.config.ts",
            "next.config.js",
            "next.config.ts",
            "next.config.mjs",
        } or words("react|vue|angular|svelte|frontend|dashboard|web|ui|前端|网页", text)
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
            "server.py",
            "server.ts",
            "server.js",
            "drizzle",
            "manage.py",
            "go.mod",
            "pom.xml",
            "composer.json",
            "gemfile",
            "requirements.txt",
            "pyproject.toml",
        } or words(
            "api|auth|backend|server|postgresql|mysql|mongodb|firebase|supabase|prisma|数据库|后端|服务端",
            text,
        )
        if (
            re.search(
                r"\b(?:lite|lightweight|minimal|starter|template)\b|轻量版", desc, re.I
            )
            and not server
        ):
            return "no_server_logic"
        app = words(
            "web app|platform|dashboard|cms|management|blog|collaboration|管理|平台|博客|商城|系统",
            desc,
        )
        framework = set(topics(r["topics"])) & {
            "nextjs",
            "next-js",
            "nuxtjs",
            "supabase",
            "prisma",
            "self-hosted",
            "ecommerce",
        }
        if not (
            (ui or stack or app)
            and (server or stack or r["has_docker_compose"] or (framework and app))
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
    kind = _skill_kind(r)
    evidence = set(r["sources"])
    if words(
        "full[- ]?stack|全栈|前后端分离|saas|mern",
        r["description"] + " " + " ".join(r["topics"]),
    ):
        evidence.add("fullstack")
    if {"frontend", "backend"} <= set(r["files"]) or {"client", "server"} <= set(
        r["files"]
    ):
        evidence.add("fullstack")
    # Search queries overlap. Runnable agent apps sometimes ship an incidental
    # skill pack and are discovered only by the skill query.
    if (
        evidence & {"skill", "trending"}
        and re.search(
            r"\b(?:RAG|agentic|AI agents?|coding agent|agent framework)\b|智能体|知识库",
            r["description"],
            re.I,
        )
        and not re.search(r"skills?|mcp server|技能|插件", r["description"], re.I)
    ):
        evidence.add("agent")
    if (
        evidence & {"fullstack", "skill", "trending"}
        and "backend" not in evidence
        and ("fullstack" not in evidence or learn_reject(r, "fullstack"))
        and re.search(
            r"backend|back-end|api server|web framework|microservices?|后端|服务端",
            r["description"],
            re.I,
        )
    ):
        evidence.add("backend")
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
        and not (
            "agent" in tracks
            and "skill" in evidence
            and kind != "single_skill"
            and not re.search(
                r"skills?|mcp[- ]?server|技能|插件",
                r["full_name"] + " " + r["description"],
                re.I,
            )
        )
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
