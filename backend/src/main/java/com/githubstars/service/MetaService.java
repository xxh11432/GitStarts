package com.githubstars.service;

import com.githubstars.config.CatalogProperties;
import com.githubstars.dto.FacetItem;
import java.util.Comparator;
import java.util.HashMap;
import java.util.function.Function;
import com.githubstars.dto.MetaResponse;
import com.githubstars.mapper.RepositoryMapper;
import com.githubstars.mapper.TagMapper;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.util.List;
import java.util.Map;

@Service
public class MetaService {

    private final RepositoryMapper repositoryMapper;
    private final TagMapper tagMapper;
    private final Categorizer categorizer;
    private final CacheService cacheService;

    private final CatalogProperties catalog;
    private final RepoAssembler assembler;

    public MetaService(RepositoryMapper repositoryMapper, TagMapper tagMapper, Categorizer categorizer,
                       CacheService cacheService,
                       CatalogProperties catalog, RepoAssembler assembler) {
        this.catalog = catalog;
        this.assembler = assembler;
        this.repositoryMapper = repositoryMapper;
        this.tagMapper = tagMapper;
        this.categorizer = categorizer;
        this.cacheService = cacheService;
    }

    private static final Map<String, String> PLATFORM_LABELS = Map.of(
            "windows", "Windows",
            "mac", "macOS",
            "linux", "Linux",
            "android", "Android",
            "ios", "iOS",
            "harmony", "HarmonyOS",
            "extension", "浏览器扩展",
            "other", "其他");

    public MetaResponse meta() {
        String key = cacheService.catalogKey("meta:facets:v3");
        return cacheService.get(key, MetaResponse.class).orElseGet(() -> {
            boolean active = catalog.filterInCatalog();
            MetaResponse response = new MetaResponse(
                    facets(repositoryMapper.countByCategory(active), categorizer::slugify, Map.of()),
                    facets(repositoryMapper.countByLanguage(active), categorizer::slugifyLanguage, Map.of()),
                    topics(active),
                    facets(repositoryMapper.countByPlatform(active), Function.identity(), PLATFORM_LABELS),
                    facets(repositoryMapper.countByPoolType(active), Function.identity(),
                            Map.of("learnable", "可学习项目", "skill", "Agent Skill", "trending", "热门风向标",
                                    "frontier", "前沿高星")),
                    facets(repositoryMapper.countByTrack(active), Function.identity(),
                            Map.of("agent", "AI Agent", "backend", "后端开发", "fullstack", "全栈开发")),
                    facets(repositoryMapper.countByDifficulty(active), Function.identity(),
                            Map.of("beginner", "入门", "intermediate", "进阶", "advanced", "深入")),
                    facets(repositoryMapper.countByDeployMode(active), Function.identity(), Map.of()),
                    facets(repositoryMapper.countBySkillKind(active), Function.identity(), Map.of()),
                    catalog.activeVersion(), repositoryMapper.snapshotDate(active));
            cacheService.set(key, response, Duration.ofMinutes(10));
            return response;
        });
    }

    // Count once per repository, even if it carries multiple aliases of a topic.
    private List<FacetItem> topics(boolean active) {
        Map<String, Long> counts = new HashMap<>();
        for (String topics : tagMapper.selectTopicArrays(active)) {
            assembler.parseTopics(topics).stream().map(categorizer::normalizeTopic)
                    .filter(slug -> !slug.isBlank() && !categorizer.isNoiseTopic(slug)).distinct()
                    .forEach(slug -> counts.merge(slug, 1L, Long::sum));
        }
        return counts.entrySet().stream()
                .sorted(Map.Entry.<String, Long>comparingByValue(Comparator.reverseOrder())
                        .thenComparing(Map.Entry.comparingByKey()))
                .limit(50)
                .map(e -> new FacetItem("next-js".equals(e.getKey()) ? "Next.js" : e.getKey(), e.getKey(), e.getValue()))
                .toList();
    }

    private List<FacetItem> facets(List<Map<String, Object>> rows, Function<String, String> slugify,
                                   Map<String, String> labels) {
        return rows.stream().map(row -> {
            String name = String.valueOf(row.get("name"));
            return new FacetItem(labels.getOrDefault(name, name), slugify.apply(name),
                    ((Number) row.get("cnt")).longValue());
        }).toList();
    }
}
