package com.githubstars.service;

import org.springframework.stereotype.Component;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import java.util.stream.Stream;

@Component
public class Categorizer {
    private static final Map<String, Pattern> RULES = new LinkedHashMap<>();
    private static final Map<String, String> ALIASES = Map.ofEntries(
            Map.entry("selfhosted", "self-hosted"), Map.entry("ai-agent", "ai-agents"),
            Map.entry("agent", "ai-agents"), Map.entry("agents", "ai-agents"),
            Map.entry("golang", "go"), Map.entry("nextjs", "next-js"), Map.entry("nodejs", "node-js"),
            Map.entry("model-context-protocol", "mcp"), Map.entry("claude-skills", "agent-skills"),
            Map.entry("claude-code-skill", "agent-skills"), Map.entry("agent-skill", "agent-skills"));
    private static final Set<String> NOISE = Set.of("hacktoberfest", "open-source", "opensource",
            "awesome", "awesome-list", "github", "free", "curated", "first-timers-only");

    static {
        rule("Agent Skill", "agent-skills?|claude-skills?|mcp-server|codex-skills?", "技能包");
        rule("全栈开发", "full[ -]?stack|mern|t3-stack", "全栈|前后端分离");
        rule("AI Agent", "ai|ml|llms?|agents?|rag|gpt|openai|ollama|langchain|pytorch|tensorflow|machine-learning|nlp", "智能体|大模型");
        rule("前端开发", "react|vue|angular|svelte|frontend|tailwind|css|next-?js|ui", "前端");
        rule("后端开发", "backend|rest|microservices?|graphql|spring|fastapi|django|node-?js|rbac|go|java", "后端|微服务");
        rule("数据库", "database|db|sql|nosql|mysql|postgres|redis|mongodb|sqlite", "数据库");
        rule("DevOps", "docker|kubernetes|k8s|ci|devops|ansible|terraform|monitoring", "运维");
        rule("安全", "security|authentication|crypto|vulnerability", "安全");
        rule("移动开发", "android|ios|mobile|flutter|react-native|swift", "移动开发");
        rule("开发工具", "cli|developer-tools|devtools|editor|ide|tool|shell", "开发工具");
    }

    private static void rule(String category, String english, String chinese) {
        RULES.put(category, Pattern.compile("\\b(?:" + english + ")\\b|" + chinese, Pattern.CASE_INSENSITIVE));
    }

    public String categorize(String description, String topics, String language) {
        if (topics != null && topics.matches("(?is).*\"(?:awesome(?:-list)?|roadmap|books?|interview)\".*")) {
            return "其他";
        }
        int best = 0;
        String category = "其他";
        for (var entry : RULES.entrySet()) {
            Pattern rule = entry.getValue();
            int score = (topics != null && rule.matcher(topics).find() ? 3 : 0)
                    + (description != null && rule.matcher(description).find() ? 2 : 0)
                    + (language != null && rule.matcher(language).find() ? 1 : 0);
            if (score > best) {
                category = entry.getKey();
                best = score;
            }
        }
        return category;
    }

    public String slugifyLanguage(String name) {
        if (name == null) return null;
        return switch (name.trim().toLowerCase(Locale.ROOT)) {
            case "c++" -> "cpp";
            case "c#" -> "csharp";
            case "f#" -> "fsharp";
            case "objective-c" -> "objective-c";
            case "shell" -> "shell";
            case "jupyter notebook" -> "jupyter-notebook";
            default -> slugify(name);
        };
    }

    public String normalizeTopic(String topic) {
        if (topic == null) return null;
        String slug = slugify(topic);
        return ALIASES.getOrDefault(slug, slug);
    }

    public boolean isNoiseTopic(String topic) {
        return topic != null && NOISE.contains(normalizeTopic(topic));
    }

    public List<String> topicVariants(String topic) {
        String slug = normalizeTopic(topic);
        return Stream.concat(Stream.of(slug), ALIASES.keySet().stream()
                .filter(alias -> slug.equals(ALIASES.get(alias)))).toList();
    }

    public String slugify(String value) {
        if (value == null) {
            return null;
        }
        String slug = value.trim().toLowerCase(Locale.ROOT);
        slug = slug.replaceAll("[^a-z0-9\\u4e00-\\u9fa5]+", "-");
        slug = slug.replaceAll("(^-|-$)", "");
        return slug.isBlank() ? value : slug;
    }
}
