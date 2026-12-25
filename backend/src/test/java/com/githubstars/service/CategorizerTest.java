package com.githubstars.service;

import org.junit.jupiter.api.Test;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;

class CategorizerTest {
    private final Categorizer categories = new Categorizer();

    @Test void wordsAndWeights() {
        for (String name : List.of("free-programming-books", "developer-roadmap", "awesome")) {
            assertThat(categories.categorize(name + " main email contains training chain available",
                    "[\"resources\"]", null)).isNotIn("AI Agent", "后端开发");
        }
        assertThat(categories.categorize("an AI application", "[\"full-stack\"]", "Go")).isEqualTo("全栈开发");
        assertThat(categories.categorize("a minimal AI agent", null, "Go")).isEqualTo("AI Agent");
        assertThat(categories.categorize("集成后端服务", null, null)).isEqualTo("后端开发");
    }

    @Test void languagesAreDistinct() {
        assertThat(List.of("C", "C++", "C#", "F#", "Objective-C", "Shell", "Jupyter Notebook"))
                .extracting(categories::slugifyLanguage)
                .containsExactly("c", "cpp", "csharp", "fsharp", "objective-c", "shell", "jupyter-notebook");
    }

    @Test void aliasesAndNoise() {
        assertThat(List.of("agent", "agents", "ai-agent", "selfhosted", "golang", "nextjs", "nodejs",
                "model-context-protocol", "claude-skills", "claude-code-skill", "agent-skill"))
                .extracting(categories::normalizeTopic).containsExactly("ai-agents", "ai-agents", "ai-agents",
                        "self-hosted", "go", "next-js", "node-js", "mcp", "agent-skills", "agent-skills", "agent-skills");
        assertThat(List.of("hacktoberfest", "open-source", "opensource", "awesome", "awesome-list",
                "github", "free", "curated", "first-timers-only")).allMatch(categories::isNoiseTopic);
    }
}
