package com.githubstars.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.githubstars.entity.Repository;
import org.springframework.util.StringUtils;

public record CatalogFilter(String pool, String track, String difficulty, String deployMode, String skillKind,
                            Boolean hasDockerCompose, Integer minLearnScore, Integer minStars, Integer maxStars) {
    public static CatalogFilter of(String pool, String track) {
        return new CatalogFilter(pool, track, null, null, null, null, null, null, null);
    }

    public LambdaQueryWrapper<Repository> query(Boolean visible) {
        var query = new LambdaQueryWrapper<Repository>()
                .eq(visible != null, Repository::getInCatalog, visible)
                .eq(StringUtils.hasText(pool) && !"all".equals(pool), Repository::getPoolType, pool)
                .eq(StringUtils.hasText(difficulty), Repository::getDifficulty, difficulty)
                .eq(StringUtils.hasText(deployMode), Repository::getDeployMode, deployMode)
                .eq(StringUtils.hasText(skillKind), Repository::getSkillKind, skillKind)
                .eq(hasDockerCompose != null, Repository::getHasDockerCompose, hasDockerCompose)
                .ge(minLearnScore != null, Repository::getLearnScore, minLearnScore)
                .ge(minStars != null, Repository::getStars, minStars)
                .le(maxStars != null, Repository::getStars, maxStars);
        matchTrack(query, track);
        return query;
    }

    static void matchTrack(LambdaQueryWrapper<Repository> query, String track) {
        if (StringUtils.hasText(track)) {
            query.and(w -> w.eq(Repository::getTrack, track)
                    .or().apply("JSON_CONTAINS(tracks, JSON_QUOTE({0}))", track));
        }
    }

    static void matchTopic(LambdaQueryWrapper<Repository> query, String topic, Categorizer categorizer) {
        if (StringUtils.hasText(topic)) {
            query.and(w -> categorizer.topicVariants(topic).forEach(alias ->
                    w.or().apply("JSON_CONTAINS(topics, JSON_QUOTE({0}))", alias)));
        }
    }
}
