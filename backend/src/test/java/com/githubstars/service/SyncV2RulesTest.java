package com.githubstars.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.githubstars.entity.Repository;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

import java.time.LocalDateTime;

import static org.junit.jupiter.api.Assertions.*;

class SyncV2RulesTest {
    @ParameterizedTest
    @ValueSource(strings = {"cursor-rules", "Cursor Rules", "Dify Workflow", "dify_workflows", ".cursorrules", "Dify 工作流"})
    void bannedEvenWithSkillTopic(String name) {
        Repository repo = new Repository();
        repo.setFullName("example/" + name);
        repo.setTopics("[\"agent-skills\"]");
        assertTrue(SyncV2Rules.excludedSkill(repo));
    }

    @Test void inclusiveBounds() {
        assertFalse(SyncV2Rules.withinBounds(79, true));
        assertTrue(SyncV2Rules.withinBounds(80, false));
        assertTrue(SyncV2Rules.withinBounds(30000, false));
        assertFalse(SyncV2Rules.withinBounds(30001, false));
        assertTrue(SyncV2Rules.withinBounds(50000, true));
        assertFalse(SyncV2Rules.withinBounds(50001, true));
    }

    @Test void composeEvidenceRequiredAboveThirtyThousand() throws Exception {
        var repo = new Repository();
        repo.setStars(45000);
        repo.setPushedAt(LocalDateTime.now());
        var node = new ObjectMapper().readTree("""
                {"isArchived":false,"isFork":false,"diskUsage":2048,
                 "root":{"entries":[{"name":"package.json"}]}}
                """);
        assertFalse(SyncV2Rules.enrich(repo, node, "Quick start", LocalDateTime.now()));
        ((com.fasterxml.jackson.databind.node.ArrayNode) node.at("/root/entries")).addObject().put("name","compose.yml");
        assertTrue(SyncV2Rules.enrich(repo, node, "Quick start", LocalDateTime.now()));
        assertEquals("docker-compose", repo.getDeployMode());
        assertTrue(repo.getLearnScore() > 0);
    }
}
