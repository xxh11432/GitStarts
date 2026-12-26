package com.githubstars.service;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import java.util.regex.Pattern;

import static org.junit.jupiter.api.Assertions.*;

class InterviewSeedTest {
    private static final Path DEPLOY = Path.of("../deploy");
    private static final Path V3 = DEPLOY.resolve("v3-ecosystem");
    private static final Set<String> APP_IDS = Set.of("java-hot", "java-base", "java-col", "java-conc",
            "jvm", "ai-app", "ai-agent", "claude-code", "skill-rag", "mysql", "redis", "spring",
            "springboot", "android", "network", "os", "frontend", "python", "golang", "sysdesign");
    private static final Set<String> CORE = Set.of("java-hot", "ai-agent", "skill-rag", "mysql",
            "redis", "spring", "sysdesign", "frontend");
    private final ObjectMapper json = new ObjectMapper();

    @Test void freshInstallAndMigrationUseIdenticalTables() throws IOException {
        var schema = Files.readString(V3.resolve("01_ecosystem_schema.sql")).strip().replace("\r\n", "\n");
        assertTrue(Files.readString(DEPLOY.resolve("init.sql")).replace("\r\n", "\n").contains(schema));
        assertEquals(5, schema.lines().filter(s -> s.startsWith("CREATE TABLE IF NOT EXISTS ")).count());
        assertEquals(3, schema.split("REFERENCES users\\(id\\) ON DELETE CASCADE", -1).length - 1);
    }

    @Test void appIdsValidArraysAndQuestionCoverage() throws IOException {
        var sql = Files.readString(V3.resolve("02_seed_interview_bank.sql")).replace("\r\n", "\n");
        var banks = rows(sql, "interview_banks", 9);
        var questions = rows(sql, "interview_questions", 14);
        Map<String, Integer> counts = new HashMap<>();
        for (var b : banks) {
            assertNull(counts.put(b.get(0), 0));
            checkArray(b.get(3), 1);
        }
        assertEquals(APP_IDS, counts.keySet());
        assertTrue(questions.size() >= 80 && questions.size() <= 100);
        Set<String> ids = new HashSet<>(), titles = new HashSet<>(), kinds = new HashSet<>();
        for (var q : questions) {
            String bank = q.get(1);
            assertTrue(APP_IDS.contains(bank));
            assertTrue(ids.add(q.get(0)) && q.get(0).startsWith(bank + "-"));
            assertEquals(counts.merge(bank, 1, Integer::sum), Integer.valueOf(q.get(2)));
            assertTrue(titles.add(q.get(3)) && !q.get(3).isBlank());
            assertTrue(Set.of("EASY", "MEDIUM", "HARD").contains(q.get(4)));
            kinds.add(q.get(6));
            checkArray(q.get(7), 1);
            assertFalse(q.get(8).isBlank());
            checkArray(q.get(9), 2);
            assertFalse(q.get(11).isBlank());
            assertTrue(checkArray(q.get(12), 2) <= Integer.SIZE);
            assertTrue(q.get(13).isEmpty() || q.get(13).matches("[\\w-]+/[\\w.-]+"));
        }
        assertEquals(Set.of("bagu", "scenario"), kinds);
        counts.forEach((id, n) -> assertTrue(n >= (CORE.contains(id) ? 5 : 3), id));
    }

    private int checkArray(String text, int minSize) throws IOException {
        var array = json.readTree(text);
        assertTrue(array.isArray() && array.size() >= minSize);
        array.forEach(item -> assertTrue(item.isTextual() && !item.asText().isBlank()));
        return array.size();
    }

    // 种子仅使用十进制整数与单引号字符串。代码片段可能含逗号、括号、换行。
    private List<List<String>> rows(String sql, String table, int width) {
        String values = sql.split("INSERT INTO " + table + " ", 2)[1].split(" VALUES\n", 2)[1]
                .split("\nAS incoming ON DUPLICATE KEY UPDATE", 2)[0];
        var field = Pattern.compile("\\G\\s*(?:'((?:''|[^'])*)'|(\\d+))\\s*(,|$)");
        List<List<String>> rows = new ArrayList<>();
        for (String row : values.strip().split("\\),\n +\\(")) {
            row = row.replaceFirst("^\\(", "").replaceFirst("\\)$", "");
            var fields = new ArrayList<String>();
            var matcher = field.matcher(row);
            int end = 0;
            while (matcher.find()) {
                fields.add(matcher.group(1) == null ? matcher.group(2) : matcher.group(1).replace("''", "'"));
                end = matcher.end();
            }
            assertEquals(row.length(), end, row);
            assertEquals(width, fields.size(), row);
            rows.add(fields);
        }
        return rows;
    }
}
