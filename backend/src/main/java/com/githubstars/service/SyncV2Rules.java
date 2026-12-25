package com.githubstars.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.node.JsonNodeFactory;
import com.githubstars.entity.Repository;

import java.time.LocalDateTime;
import java.time.temporal.ChronoUnit;
import java.util.Collections;
import java.util.HashSet;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Pattern;

final class SyncV2Rules {
    private static final Pattern SKILL_EXCLUSION = Pattern.compile(
            "cursor[\\W_]*rules?|\\.cursorrules|dify[\\W_]*(?:workflows?|工作流)|cursor规则",
            Pattern.CASE_INSENSITIVE);
    private static final Pattern LIST = Pattern.compile(
            "(?i)\\b(awesome|roadmap|interview|e?books?|tutorial-list|public-apis|cheat-?sheet|study-notes|"
                    + "dotfiles|collection|curated|papers?)\\b");
    private static final Pattern SPAM = Pattern.compile("面经|电子书|学习路线|合集|资源导航|公益中转|中转站|公益站|免费额度|注册福利|签到|影视导航|盗版");
    private static final Pattern GIANT = Pattern.compile(
            "(?i)((apache|facebook|kubernetes|chromium|tensorflow|pytorch)/.*|torvalds/linux|golang/go|rust-lang/rust|nodejs/node)");
    private static final Pattern SETUP = Pattern.compile(
            "(?i)quick start|getting started|local development|installation|docker[ -]compose up|npm run dev|本地运行|快速开始|部署");
    private static final Set<String> MANIFESTS = Set.of("package.json", "pyproject.toml", "requirements.txt",
            "go.mod", "pom.xml", "build.gradle", "build.gradle.kts", "cargo.toml", "gemfile");

    static boolean withinBounds(int stars, boolean compose) {
        return stars >= 80 && stars <= (compose ? 50_000 : 30_000);
    }

    static boolean excludedSkill(Repository repo) {
        String text = repo.getFullName() + " " + repo.getDescription() + " " + repo.getTopics();
        String lower = text.toLowerCase(Locale.ROOT);
        return SKILL_EXCLUSION.matcher(text).find() || (lower.contains("dify")
                && (lower.contains("workflow") || lower.contains("工作流")));
    }

    static boolean candidate(Repository repo, String pool, String track, LocalDateTime now) {
        if (repo.getArchived() != 0 || repo.getDisabled() != 0 || Boolean.TRUE.equals(repo.getIsFork())
                || repo.getPushedAt() == null || repo.getCreatedAt() == null
                || SPAM.matcher(String.valueOf(repo.getDescription())).find()) return false;
        int stars = repo.getStars();
        if ("skill".equals(pool)) {
            return !excludedSkill(repo) && stars >= 50 && !repo.getPushedAt().isBefore(now.minusDays(180));
        }
        if (LIST.matcher(repo.getName() + " " + repo.getTopics()).find()) return false;
        if ("trending".equals(pool)) {
            return !repo.getPushedAt().isBefore(now.minusDays(30))
                    && (stars >= 200 || !repo.getCreatedAt().isBefore(now.minusDays(30)))
                    && repo.getLanguage() != null;
        }
        int days = "agent".equals(track) || stars < 200 ? 180 : 365;
        return !repo.getPushedAt().isBefore(now.minusDays(days)) && withinBounds(stars, true)
                && repo.getLanguage() != null && !repo.getLanguage().isBlank()
                && !Set.of("markdown", "tex", "text", "html", "css").contains(repo.getLanguage().toLowerCase(Locale.ROOT))
                && !GIANT.matcher(repo.getFullName()).matches();
    }

    static boolean enrich(Repository repo, JsonNode node, String readme, LocalDateTime now) {
        if (node.path("isArchived").asBoolean(true) || node.path("isFork").asBoolean(true)) return false;
        Set<String> files = new HashSet<>();
        for (JsonNode entry : node.path("root").path("entries")) {
            files.add(entry.path("name").asText().toLowerCase(Locale.ROOT));
        }
        int size = node.path("diskUsage").asInt();
        repo.setSizeKb(size);
        repo.setIsTemplate(node.path("isTemplate").asBoolean());
        repo.setHasDockerCompose(has(files, "compose.yml", "compose.yaml", "docker-compose.yml", "docker-compose.yaml"));
        repo.setHasDockerfile(files.contains("dockerfile"));
        repo.setHasEnvExample(has(files, ".env.example", ".env.sample", ".env.template"));
        repo.setHasManifest(!Collections.disjoint(files, MANIFESTS));
        repo.setHasTests(has(files, "test", "tests", "__tests__", "spec") || node.path("tests").has("id"));
        repo.setHasReadmeSetup(SETUP.matcher(readme.substring(0, Math.min(8192, readme.length()))).find());
        repo.setLocalSignals(JsonNodeFactory.instance.objectNode()
                .put("hasDockerCompose", repo.getHasDockerCompose()).put("hasDockerfile", repo.getHasDockerfile())
                .put("hasEnvExample", repo.getHasEnvExample()).put("hasManifest", repo.getHasManifest())
                .put("hasTests", repo.getHasTests()).put("hasReadmeSetup", repo.getHasReadmeSetup()).toString());
        repo.setDeployMode(repo.getHasDockerCompose() ? "docker-compose"
                : repo.getHasDockerfile() ? "docker" : files.contains("bin") ? "local-cli" : "local-dev");
        if ("skill".equals(repo.getPoolType())) {
            if (readme.length() < 300 || excludedSkill(repo) || files.contains(".cursorrules")
                    || node.path("cursorRules").has("id")) return false;
            String topics = String.valueOf(repo.getTopics());
            if (files.contains("skill.md")) repo.setSkillKind("single_skill");
            else if (files.contains("skills") || topics.matches(".*(claude-skills|agent-skills|codex-skills).*"))
                repo.setSkillKind("skill_pack");
            else if (repo.getHasManifest() && (has(files, "mcp.json", "server.json")
                    || topics.matches(".*(mcp|model-context-protocol).*"))) repo.setSkillKind("mcp_server");
            else if (has(files, ".claude-plugin", ".codex", "agents.md", ".claude")) repo.setSkillKind("coding_harness");
            else return false;
            repo.setCategory("Agent Skill");
            return true;
        }
        if (size < 100 || size > 153_600 || !withinBounds(repo.getStars(), repo.getHasDockerCompose())
                || !(repo.getHasDockerCompose() || repo.getHasManifest() || repo.getHasDockerfile())) return false;
        String text = repo.getTopics() + " " + repo.getDescription();
        if ((repo.getIsTemplate() || text.matches("(?is).*\\b(starter|boilerplate|template)\\b.*"))
                && !repo.getHasReadmeSetup()) return false;
        boolean advanced = size > 40960 || text.matches("(?is).*(distributed|microservice|kubernetes|compiler|database-engine|multi-agent|kernel|runtime).*");
        boolean beginner = size < 10240 && node.path("languages").path("totalCount").asInt() == 1
                && (repo.getStars() < 3000 || text.matches("(?is).*(starter|minimal|tutorial|demo|example|simple|toy).*"));
        repo.setDifficulty(advanced ? "advanced" : beginner ? "beginner" : "intermediate");
        repo.setLearnScore(score(repo, files, readme.length(), now));
        return true;
    }

    private static boolean has(Set<String> files, String... options) {
        return !Collections.disjoint(files, Set.of(options));
    }

    private static int score(Repository r, Set<String> files, int readme, LocalDateTime now) {
        int size = r.getSizeKb();
        int stars = r.getStars();
        long age = ChronoUnit.DAYS.between(r.getPushedAt(), now);
        int local = (r.getHasDockerCompose() ? 10 : 0) + (r.getHasDockerfile() ? 5 : 0)
                + (r.getHasEnvExample() ? 5 : 0) + (r.getHasManifest() ? 6 : 0)
                + (r.getHasTests() ? 4 : 0) + (r.getHasReadmeSetup() ? 5 : 0);
        int scope = size < 300 ? 3 : size < 1024 ? 14 : size <= 30720 ? 20 : size <= 81920 ? 15 : 8;
        int freshness = age <= 30 ? 15 : age <= 90 ? 12 : age <= 180 ? 8 : 4;
        int sweet = stars < 200 ? 7 : stars < 500 ? 12 : stars <= 5000 ? 15
                : stars <= 12000 ? 12 : stars <= 20000 ? 8 : stars <= 30000 ? 4 : 1;
        int docs = (r.getLicense() != null && !"NOASSERTION".equals(r.getLicense()) ? 4 : 0)
                + (r.getDescription() != null && r.getDescription().length() >= 20 ? 3 : 0)
                + (readme >= 1024 && readme <= 40960 ? 3 : 0);
        return local + scope + freshness + sweet + docs + (r.getHasTests() ? 3 : 0)
                + (has(files, "makefile", ".github", ".devcontainer") ? 2 : 0);
    }
}
