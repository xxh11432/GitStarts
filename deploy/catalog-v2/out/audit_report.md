# Catalog V2 audit · 2026-12-25

Review required before staging.

- **total** 3000
- **pools** {"learnable": 2400, "skill": 400, "trending": 200}
- **tracks** {"agent": 850, "backend": 750, "fullstack": 800}
- **stars** {"P10": 214, "P50": 1341, "P90": 8497}
- **languages** {"Python": 918, "TypeScript": 901, "Rust": 182, "PHP": 102, "Go": 257, "Java": 144, "Jupyter Notebook": 19, "Ruby": 30, "C#": 11, "Kotlin": 25, "JavaScript": 216, "Elixir": 11, "Swift": 28, "Vue": 26, "Bicep": 1, "Shell": 12, "C++": 25, "Crystal": 2, "Lua": 1, "Zig": 2, "Svelte": 7, "COBOL": 1, "PowerShell": 2, "Blade": 2, "Erlang": 1, "ABAP": 1, "MDX": 4, "C": 12, "Objective-C": 2, "Groovy": 1, "Astro": 3, "EJS": 1, "XSLT": 1, "Scala": 1, "Perl": 1, "Dart": 3, "Nim": 1, "F#": 1, "Elm": 1, "PLpgSQL": 1, "Clojure": 1, "OpenQASM": 1, "Markdown": 4, "HTML": 16, "(unknown)": 14, "TeX": 3, "HLSL": 1}
- **signal_coverage** {"has_docker_compose": 854, "has_dockerfile": 799, "has_env_example": 742, "has_manifest": 2249, "has_tests": 1282, "has_readme_setup": 1931}
- **hot_overlap** 32
- **baseline_overlap** null
- **rejected** {"language": 250, "list": 333, "no_manifest": 708, "size": 91, "spam": 54, "off_topic_or_skill_evidence": 48, "stars": 64, "cursor": 201, "off_topic": 135, "manual_review": 15, "dify": 22, "deprecated_or_list": 29, "empty_starter": 58, "giant": 28, "stale": 112, "no_fullstack_evidence": 296, "over_quota_agent": 103, "over_quota_backend": 456, "over_quota_fullstack": 170, "over_quota_skill": 867, "over_quota_trending": 54}

Signal counts use the learnable pool. A null overlap means no baseline was provided.

|Stratum|Count|P10|P50|P90|
|---|---:|---:|---:|---:|
|agent|850|166|1232|9328|
|backend|750|324|1101|5529|
|fullstack|800|132|798|5869|
|skill|400|1729|4227|31625|
|trending|200|416|824|2873|

## Offline checks

- **D01** {"quotas": true, "duplicates": 0}
- **D02** {"lists": 0, "invalid": 0, "over_50000": 0, "run_evidence": 2400}
- **D03** {"sample_count": 100, "manual_review": "required (<5% mislabels)"}
- **D04** {"language_slugs": {"C": "c", "C++": "cpp", "C#": "csharp"}, "api": "pending cutover"}
- **D05** {"top_50_leaks": []}
- **D06** {"kinds": {"skill_pack": 196, "coding_harness": 23, "single_skill": 74, "mcp_server": 107}, "invalid": 0, "cursor": 0, "dify": 0, "spam": 0}
- **D07** {"hot_candidates": 232, "delta_sources": {"estimated": 232}, "api": "pending weekly <=20 / monthly <=30 and day 7 snapshot coverage >=95%"}
- **D08** {"compose_roots": 896, "missing": 0}

## Stratified sample (seed 42)

|Stratum|Repository|Category / kind|Stars|Score|Mode|Description|
|---|---|---|---:|---:|---|---|
|agent|[Bruce848647703/Atlas-MultiAsset-Advisor](https://github.com/Bruce848647703/Atlas-MultiAsset-Advisor)|AI Agent|210|84|docker-compose|Atlas — multi-asset research and allocation advisor: C1–C5 suitability, ETF core plus A-share stock satellite, back|
|agent|[gomate-community/TrustRAG](https://github.com/gomate-community/TrustRAG)|AI Agent|1287|81|docker|TrustRAG：The RAG Framework within Reliable input,Trusted output|
|agent|[mfmezger/conversational-agent-langchain](https://github.com/mfmezger/conversational-agent-langchain)|AI Agent|255|92|docker-compose|FastAPI Backend for a Conversational Agent using Cohere, (Azure) OpenAI, Langchain & Langgraph and Qdrant as Vector|
|agent|[spider-rs/spider](https://github.com/spider-rs/spider)|AI Agent|2905|73|local-dev|Web crawler and scraper in Rust.|
|agent|[ConardLi/easy-agent](https://github.com/ConardLi/easy-agent)|AI Agent|1031|73|local-dev|Production-ready open source terminal coding agent with readable, layered code: permission rules, OS sandboxing, MC|
|agent|[DevnorsAI/devnors-data-python](https://github.com/DevnorsAI/devnors-data-python)|AI Agent|1070|74|local-dev|Python SDK：一个 API Key 调用裁判文书检索、法律法规、企业工商信息查询与企业风险、海关编码（HS编码）、论文与专利检索、招投标数据、高考志愿填报等中国数据 API，为 AI Agent、RAG 与工具调用而建。P|
|agent|[Abraxas-365/langchain-rust](https://github.com/Abraxas-365/langchain-rust)|AI Agent|1390|75|local-dev|🦜️🔗LangChain for Rust, the easiest way to write LLM-based programs in Rust|
|agent|[adongwanai/learn-workbuddy](https://github.com/adongwanai/learn-workbuddy)|AI Agent|603|80|local-dev|从 0 复刻 WorkBuddy-style 桌面 AI 助手 Harness：24 章 Python 教程，覆盖 Agent Loop、工具调用、记忆系统、Sidecar、沙盒审计、DeepSeek/OpenAI 评测轨迹|
|agent|[Anionex/banana-slides](https://github.com/Anionex/banana-slides)|AI Agent|16270|73|hybrid|一站式原生AI PPT生成应用，几分钟内生成一套幻灯片; 支持上传任意模板图片，上传任意素材&智能解析，一句话/大纲/页面描述自动生成PPT，口头修改指定区域、一键导出可编辑ppt、视频等 - An AI-native slide|
|agent|[ddxfish/sapphire](https://github.com/ddxfish/sapphire)|AI Agent|341|82|docker-compose|She's the AI agent you come home to.|
|agent|[hiyouga/EasyR1](https://github.com/hiyouga/EasyR1)|AI Agent|5234|79|docker|EasyR1: An Efficient, Scalable, Multi-Modality RL Training Framework based on veRL|
|agent|[aandrew-me/tgpt](https://github.com/aandrew-me/tgpt)|AI Agent|3319|73|local-dev|AI in your terminal for free|
|agent|[embabel/embabel-agent](https://github.com/embabel/embabel-agent)|AI Agent|4594|60|local-dev|Agent framework for the JVM. Pronounced Em-BAY-bel /ɛmˈbeɪbəl/|
|agent|[waooAI/waoowaoo](https://github.com/waooAI/waoowaoo)|AI Agent|15136|82|docker-compose|首家工业级全流程 AI 影视生产平台。Industry-first professional AI Agent platform for controllable film & video production. From sho|
|agent|[JetBrains/go-modern-guidelines](https://github.com/JetBrains/go-modern-guidelines)|AI Agent|4056|53|local-dev|Help AI coding agents write modern Go|
|agent|[Rath-Team/OpenRath](https://github.com/Rath-Team/OpenRath)|AI Agent|922|67|local-dev|An open-source, PyTorch-like runtime for dynamic multi-agent and multi-session workflows.|
|agent|[PatterAI/Patter](https://github.com/PatterAI/Patter)|AI Agent|1104|91|docker-compose|Open-source voice-AI SDK. The Vapi/Retell alternative for builders who want to own the stack. Give your AI agent a |
|agent|[nextlevelbuilder/goclaw](https://github.com/nextlevelbuilder/goclaw)|AI Agent|3748|91|hybrid|GoClaw - GoClaw is OpenClaw rebuilt in Go — with multi-tenant isolation, 5-layer security, and native concurrency. |
|agent|[FareedKhan-dev/all-agentic-architectures](https://github.com/FareedKhan-dev/all-agentic-architectures)|AI Agent|4810|82|local-dev|35 production-grade agentic AI architectures (Reflexion, LATS, GraphRAG, MemGPT, Voyager, BrowserAgent, ...) — a Py|
|agent|[LucasBassetti/react-simple-chatbot](https://github.com/LucasBassetti/react-simple-chatbot)|AI Agent|1754|75|local-dev|:speech_balloon: Easy way to create conversation chats|
|backend|[hantsy/nestjs-rest-sample](https://github.com/hantsy/nestjs-rest-sample)|后端开发|478|80|docker-compose|NestJS RESTful APIs Sample|
|backend|[mojolicious/mojo.js](https://github.com/mojolicious/mojo.js)|后端开发|509|73|local-dev|:unicorn: The Mojolicious real-time web framework for Node.js|
|backend|[permitio/opal](https://github.com/permitio/opal)|后端开发|5532|70|local-dev|Open Policy Administration Layer (OPAL) keeps Open Policy Agent and Cedar Agent in sync with policy and data change|
|backend|[drmingler/docling-api](https://github.com/drmingler/docling-api)|后端开发|1501|91|docker-compose|Easily deployable and scalable backend server that efficiently converts various document formats (pdf, docx, pptx, |
|backend|[Ovi/DummyJSON](https://github.com/Ovi/DummyJSON)|后端开发|3010|71|docker|DummyJSON.com provides different types of REST Endpoints filled with JSON data which you can use in developing the |
|backend|[amplify-education/serverless-domain-manager](https://github.com/amplify-education/serverless-domain-manager)|后端开发|954|80|local-dev|Serverless plugin for managing custom domains with API Gateways.|
|backend|[nats-io/nats.rs](https://github.com/nats-io/nats.rs)|后端开发|1579|68|local-dev|Rust client for NATS, the cloud native messaging system.|
|backend|[greenroach/express-ts-template](https://github.com/greenroach/express-ts-template)|后端开发|148|70|local-dev|Simple starter template for ExpressJs and TypeScript based on expressjs/generator and TypeScript-Node-Starter|
|backend|[zhangyuang/ssr](https://github.com/zhangyuang/ssr)|后端开发|2682|68|local-dev|A most advanced ssr framework support React17/React18/Vue2/Vue3 on Earth that implemented serverless-side render sp|
|backend|[opendevops-cn/codo-admin](https://github.com/opendevops-cn/codo-admin)|后端开发|235|72|docker-compose|基于RBAC0和RBAC1模型开发的权限管理系统。该系统能够统一纳管所有应用、项目、前端菜单、前端组件、后端接口等权限，实现了细粒度的权限控制。用户可以根据自己的角色或者权限组，灵活地管理对各种资源的访问权限。此外，该系统还支持二|
|backend|[suitenumerique/people](https://github.com/suitenumerique/people)|后端开发|146|74|hybrid|Self-care mailbox management application built with Django and React.|
|backend|[cdimascio/generator-express-no-stress](https://github.com/cdimascio/generator-express-no-stress)|后端开发|597|80|local-dev|🚂 A Yeoman generator for Express.js based 12-factor apps and apis|
|backend|[lovoo/goka](https://github.com/lovoo/goka)|后端开发|2552|73|local-dev|Goka is a compact yet powerful distributed stream processing library for Apache Kafka written in Go.|
|backend|[NodeBB/NodeBB](https://github.com/NodeBB/NodeBB)|后端开发|15268|70|docker-compose|Node.js based forum software built for the modern web|
|backend|[Erudika/para](https://github.com/Erudika/para)|后端开发|576|78|docker|Multitenant backend server for building web and mobile apps rapidly. The backend for busy developers. (self-hosted |
|backend|[flippercloud/flipper](https://github.com/flippercloud/flipper)|后端开发|3975|95|docker-compose|🐬 Beautiful, performant feature flags for Ruby.|
|backend|[spec-first/connexion](https://github.com/spec-first/connexion)|后端开发|4613|80|local-dev|Connexion is a modern Python web framework that makes spec-first and api-first development easy.|
|backend|[apecloud/kubeblocks](https://github.com/apecloud/kubeblocks)|后端开发|3180|68|local-cli|KubeBlocks is a Kubernetes Operator designed to manage a variety of databases and streaming systems, including MySQ|
|backend|[octobercms/october](https://github.com/octobercms/october)|后端开发|11147|73|local-dev|Self-hosted CMS platform based on the Laravel PHP Framework.|
|backend|[lldap/lldap](https://github.com/lldap/lldap)|后端开发|6744|75|docker|Light LDAP implementation|
|fullstack|[Jazee6/cloudflare-ai-web](https://github.com/Jazee6/cloudflare-ai-web)|全栈开发|2192|78|docker|Cloudflare AI Platform with one-click deployment|
|fullstack|[OtterMind/Nubase](https://github.com/OtterMind/Nubase)|全栈开发|581|85|docker|🔥🔥🔥 Turn AI-written code into real apps. Nubase is an open-source, AI-native backend platform for AI Coding, agenti|
|fullstack|[Viren070/AIOStreams](https://github.com/Viren070/AIOStreams)|全栈开发|3550|81|docker-compose|AIOStreams brings your Stremio addons, debrid services and Usenet together into one list, filtered, sorted and form|
|fullstack|[denghongcai/forsaken-mail](https://github.com/denghongcai/forsaken-mail)|全栈开发|1550|61|docker|a self-hosted disposable mail service|
|fullstack|[otatechie/guacpanel-tailwind](https://github.com/otatechie/guacpanel-tailwind)|全栈开发|186|77|local-dev|An opinionated Laravel starter kit built with Vue.js, Inertia.js, and Tailwind CSS including authentication, admin |
|fullstack|[docusealco/docuseal](https://github.com/docusealco/docuseal)|全栈开发|19408|88|hybrid|Open source DocuSign alternative. Create, fill, and sign digital documents ✍️|
|fullstack|[biolend83/tubehaus](https://github.com/biolend83/tubehaus)|全栈开发|3659|89|docker-compose|A private YouTube client. Try it now at tube.haus, or self-host it (one docker compose); native apps for Android, W|
|fullstack|[majodev/google-webfonts-helper](https://github.com/majodev/google-webfonts-helper)|全栈开发|13097|74|docker-compose|A Hassle-Free Way to Self-Host Google Fonts. Get eot, ttf, svg, woff and woff2 files + CSS snippets|
|fullstack|[louislam/its-mytabs](https://github.com/louislam/its-mytabs)|全栈开发|623|89|docker-compose|Open source, web based, self hostable guitar/bass tab (tablature) viewer and player, similar to Songsterr.|
|fullstack|[AgenticResourceRegistry/AgenticResourceRegistry](https://github.com/AgenticResourceRegistry/AgenticResourceRegistry)|全栈开发|4160|75|local-dev|Share and discover coding agent resources across your team. Self-hosted, Apache 2.0, works with Claude Code, Kiro, |
|fullstack|[sambecker/exif-photo-blog](https://github.com/sambecker/exif-photo-blog)|全栈开发|1733|76|local-dev|Photo blog, reporting 🤓 EXIF camera details (aperture, shutter speed, ISO) for each image.|
|fullstack|[itsnitinr/vscode-portfolio](https://github.com/itsnitinr/vscode-portfolio)|全栈开发|1270|67|local-dev|A VSCode themed developer portfolio built using Next.js|
|fullstack|[Anil-matcha/suparagent](https://github.com/Anil-matcha/suparagent)|全栈开发|7417|79|docker-compose|Open-source, self-hosted alternative to Grok Bot, Claude Duet, OpenAI Dots, Meta Muse, Instinct, Manus Cue: AI cowo|
|fullstack|[LuxAlgo/trade-journal](https://github.com/LuxAlgo/trade-journal)|全栈开发|713|93|docker-compose|The open-source trade journal. Broker sync, P&L calendar, deep analytics, and AI reflection. Self-hosted, MIT, free|
|fullstack|[pheralb/slug](https://github.com/pheralb/slug)|全栈开发|740|62|local-dev|🌱 An open-source URL shortener built with T3 Stack.|
|fullstack|[Micrurus-Ai/Corvid-lang](https://github.com/Micrurus-Ai/Corvid-lang)|全栈开发|258|72|local-dev|Build the whole app in one language. Interface, backend, database and AI.|
|fullstack|[cachethq/cachet](https://github.com/cachethq/cachet)|全栈开发|15276|69|local-dev|🚦 Cachet, the open source, self-hosted status page system.|
|fullstack|[intelligo-dev/intelligo](https://github.com/intelligo-dev/intelligo)|全栈开发|437|87|docker-compose|The application framework for vertical AI SaaS / auth, workspaces, billing, credits, execution boundary, page regis|
|fullstack|[factory-js/factory-js](https://github.com/factory-js/factory-js)|全栈开发|86|75|docker-compose|🏭 The object generator for testing.|
|fullstack|[nasirkhan/laravel-starter](https://github.com/nasirkhan/laravel-starter)|全栈开发|1402|90|docker-compose|A CMS like modular starter application project built with Laravel 13.x. and Livewire|
|skill|[Kiterlin/anti-defensive-writing](https://github.com/Kiterlin/anti-defensive-writing)|single_skill|2813|71|–|Codex skill for removing defensive writing and strengthening prose.|
|skill|[doorlessai/explainer-video](https://github.com/doorlessai/explainer-video)|skill_pack|6346|48|local-dev|Recreate the visual styles of 100+ viral YouTube 3D & animation channels (Vox, Kurzgesagt, Fern, 3Blue1Brown & more|
|skill|[komako-workshop/stringers](https://github.com/komako-workshop/stringers)|skill_pack|2229|74|local-cli|The open-source indie mobile app stack for AI agents: 300+ iOS UI styles, 100 60fps SwiftUI/Expo motions, 160 paywa|
|skill|[everyinfra/everyinfra-agent-plugins](https://github.com/everyinfra/everyinfra-agent-plugins)|coding_harness|2290|64|–|Official EveryInfra Remote MCP Server & Agent Plugin: social media scraping, e-commerce, maps & web search across 1|
|skill|[jangviktor-web/nihaixia](https://github.com/jangviktor-web/nihaixia)|single_skill|4624|44|–|倪海厦视角的中医Agent Skill，基于倪海厦教学资料开发，蒸馏倪师伤寒论、金匮要略、黄帝内经、神农本草经、针灸篇等，人纪/医案/经方思维，六经辨证，八纲辨证，天机道，天纪，紫微斗数，易经，阴阳，八卦，五行，风水，地纪等，总结|
|skill|[Claude-Guardian/Claude-Guardian](https://github.com/Claude-Guardian/Claude-Guardian)|skill_pack|2567|69|–|Claude Guardian is an all-in-one Claude account safety and risk prevention skill.Claude防封实战 It intelligently assess|
|skill|[Gentleman-Programming/gentle-ai](https://github.com/Gentleman-Programming/gentle-ai)|skill_pack|10110|58|local-cli|Gentle-AI configures the AI coding agents you already use: Claude Code, Cursor, OpenCode, Codex, Pi, and more. Choo|
|skill|[mikehasa/golive-skill](https://github.com/mikehasa/golive-skill)|skill_pack|1727|74|local-cli|Take your agent-built product live: hosting, database, domain, email, payments — on your own accounts. Open-source |
|skill|[tirth8205/code-review-graph](https://github.com/tirth8205/code-review-graph)|skill_pack|33296|71|hybrid|Local-first code intelligence graph for MCP and CLI. Builds a persistent map of your codebase so AI coding tools re|
|skill|[microsoft/playwright-mcp](https://github.com/microsoft/playwright-mcp)|mcp_server|41454|68|docker|Playwright MCP server|
|skill|[arabold/docs-mcp-server](https://github.com/arabold/docs-mcp-server)|mcp_server|2001|100|docker-compose|Grounded Docs MCP Server: Open-Source Alternative to Context7, Nia, and Ref.Tools|
|skill|[EL4CTEO/fast-anything](https://github.com/EL4CTEO/fast-anything)|skill_pack|8273|72|local-cli|Find what's slow, test a fix in a private copy and prove the time saved, with the diff and the memory cost. CLI, MC|
|skill|[study8677/repobrain](https://github.com/study8677/repobrain)|skill_pack|1387|82|hybrid|Local code context for AI coding agents. Trace HTTP, gRPC and event dependencies across Git repos in one query. Wor|
|skill|[Q00/ouroboros](https://github.com/Q00/ouroboros)|skill_pack|6457|70|local-cli|Agent OS: the agent gets smarter on its own. We just hold the line: Interview-gated, staged evaluation, budgeted ev|
|skill|[alirezarezvani/claude-skills](https://github.com/alirezarezvani/claude-skills)|skill_pack|31625|59|local-cli|410 Claude Code skills & agent skills & plugins (120+ Agents, custom commands, 410+ skills, customizable references|
|skill|[Hithink-Tech-Org/Financial-API](https://github.com/Hithink-Tech-Org/Financial-API)|skill_pack|7907|69|local-cli|同花顺官方 A股金融数据服务，提供股票实时行情、历史行情、财务报表、指数、板块、涨停等数据，适用于 AI Agent、量化研究和应用开发，支持 API、MCP、CLI 和 Python。Official Tonghuashun (|
|skill|[zhouxiaoka/autoclip](https://github.com/zhouxiaoka/autoclip)|skill_pack|25039|60|docker-compose|AutoClip｜The open-source OpusClip alternative — local-first AI clipping & MCP server, zero subscriptions. 一个链接，一键出片|
|skill|[haris-musa/excel-mcp-server](https://github.com/haris-musa/excel-mcp-server)|mcp_server|4441|85|docker|Excel MCP server: let AI (Claude, Cursor, Codex) create and edit Excel files with charts, PivotTables, slicers and |
|skill|[nateherkai/scroll-craft](https://github.com/nateherkai/scroll-craft)|single_skill|6722|64|–|An agent skill for building premium, immersive, scroll-driven websites. Works with Codex, Claude Code, and other co|
|skill|[xikhar/pixelcore](https://github.com/xikhar/pixelcore)|skill_pack|3605|60|–|An Agent Skill for making pixel art games and animations|
|trending|[finiteloop/truss](https://github.com/finiteloop/truss)|AI Agent|954|65|–|Truss is a programming language designed for agent-written software|
|trending|[githubnext/pdd-kit](https://github.com/githubnext/pdd-kit)|AI Agent|1050|70|local-cli|PDD Kit makes formal verification practical for software engineers by giving coding agents the skills and tools to |
|trending|[thom-heinrich/piratecontextprotocol](https://github.com/thom-heinrich/piratecontextprotocol)|AI Agent|841|95|docker-compose|A link is all you need to connect your LLM to anything you control. That's the premise behind PCP (Pirate Context P|
|trending|[vunokfertoas/rattle](https://github.com/vunokfertoas/rattle)|其他|515|50|local-dev|rattle is a Rust-like dependently-typed language that proves programs end-to-end, down to the executable bytes. Mem|
|trending|[3merillon/mote](https://github.com/3merillon/mote)|其他|396|68|local-dev|Whole worlds drawn as Gaussian splats made straight from a density field, in WebGPU.|
|trending|[shellus/phonelink](https://github.com/shellus/phonelink)|移动开发|804|85|docker|把备用安卓机变成主力机里的第二部手机：客户端锁屏来电与网页双向通话、收发短信、远程切换 eSIM。Self-hosted Android calls, SMS & eSIM switching over WebRTC.|
|trending|[yyexee/nautilus-trader](https://github.com/yyexee/nautilus-trader)|AI Agent|462|64|local-dev|nautilus-trader — adapted from a trending project|
|trending|[anomalyco/baku](https://github.com/anomalyco/baku)|AI Agent|1552|52|local-cli|Agent-first headless Blender: warm daemon, CLI + MCP, the bpy API in JavaScript (Psychoscript, no Python)|
|trending|[l0K1ngg/how-to-train-your-gpt-zh](https://github.com/l0K1ngg/how-to-train-your-gpt-zh)|AI Agent|818|65|local-dev|How to Train Your GPT 中文版：从零手写一个 GPT（分词、注意力、训练、推理、LoRA/QLoRA/DPO 微调），每行代码都有中文注释|
|trending|[GustavoDing/kaleidoscope](https://github.com/GustavoDing/kaleidoscope)|其他|416|47|local-cli|Kaleidoscope is a color palette and theme manager app for Windows. Includes palette extraction, live theme preview,|
|trending|[matheusmongarde/zapflow](https://github.com/matheusmongarde/zapflow)|AI Agent|864|73|docker|🤖 Seu WhatsApp virou CRM. Grátis e open source: atendimento, funil Kanban, Pix, agenda e agentes de IA (Claude, GPT|
|trending|[sai2fast/zword](https://github.com/sai2fast/zword)|AI Agent|6516|72|local-dev|The reverse engineering engine built for AI agents. Decompile whole binaries in seconds; every answer is backed by |
|trending|[locraftapp/locavatar](https://github.com/locraftapp/locavatar)|AI Agent|685|41|–|Real-time local AI avatars, powered by Vidu S3/ SenseNova-Realita (H3)/Pi H3. Runs on your device. Supports Linux, |
|trending|[QwinkleTee/fastsh](https://github.com/QwinkleTee/fastsh)|其他|2873|68|local-dev|Fast native Windows 10/11 command runner, smart web distiller, and MCP server in a standalone Rust .exe|
|trending|[made-in-common/img-auto-parallax](https://github.com/made-in-common/img-auto-parallax)|其他|1207|56|local-dev|An &lt;img> drop-in WebComponent that brings any photo to life with depth and parallax effects, right on the device.|
|trending|[panxxpan/Tela-H3-Studio](https://github.com/panxxpan/Tela-H3-Studio)|AI Agent|750|69|local-dev|A webUI terminal for sfumato-ai/tela with automatic downloading of necessary parts.|
|trending|[ehmo/imsg](https://github.com/ehmo/imsg)|开发工具|477|73|local-cli|Pure-Rust iMessage protocol client, CLI, and step-by-step protocol cookbook (ADI, NAC, GSA, MME, IDS, BAA, APNs, PQ|
|trending|[ubaada/kimodo-qwen-adapter](https://github.com/ubaada/kimodo-qwen-adapter)|其他|391|53|local-dev|An adapter for Qwen 0.6b to use it with Nvidia's kimodo model to generate animations for 3d humanoid figures. Repla|
|trending|[kukuvm/kuku-remote](https://github.com/kukuvm/kuku-remote)|其他|1827|63|local-cli|KuKu Remote — Open code. Your nodes. Smooth control.|
|trending|[ShintoKosei/Opusetta](https://github.com/ShintoKosei/Opusetta)|移动开发|1257|64|local-dev|LSPosed (API 102) Device Region & Environment Guard Module for Android|
