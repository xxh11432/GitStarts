package com.githubstars.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.fasterxml.jackson.core.type.TypeReference;
import com.githubstars.config.CatalogProperties;
import com.githubstars.dto.RankOverview;
import com.githubstars.dto.RepoResponse;
import com.githubstars.entity.Repository;
import com.githubstars.mapper.RepositoryMapper;
import org.springframework.stereotype.Service;
import org.springframework.util.StringUtils;

import java.time.Duration;
import java.time.LocalDateTime;
import java.util.Arrays;
import java.util.List;

@Service
public record RankService(RepositoryMapper repositories, RepoAssembler assembler, CacheService cache,
                          Categorizer categorizer, CatalogProperties catalog) {
    private static final Duration TTL = Duration.ofMinutes(10);

    public List<RepoResponse> rank(String type, String language, String topic, int limit,
                                   String pool, String track, Boolean inCatalog) {
        String board = StringUtils.hasText(type) ? type : "total";
        int max = switch (board) {
            case "trending_weekly" -> 20;
            case "trending_monthly" -> 30;
            default -> 100;
        };
        boolean frontier = board.equals("frontier") || board.equals("frontier_growth");
        int fallback = frontier || board.equals("trending_monthly") || board.startsWith("learn_") ? 30 : 20;
        int size = limit <= 0 || limit > 100 ? fallback : Math.min(max, limit);
        Boolean visible = frontier ? Boolean.TRUE : catalog.visibility(inCatalog);
        String key = cache.catalogKey("rank:" + Arrays.asList(visible, board, language, topic, pool, track, size));
        return cache.get(key, new TypeReference<List<RepoResponse>>() {}).orElseGet(() -> {
            String scope = "total".equals(board) && catalog.activeVersion() >= 2 && !StringUtils.hasText(pool)
                    ? "learnable" : pool;
            var query = CatalogFilter.of(scope, track).query(visible);
            query.eq(StringUtils.hasText(language), Repository::getLanguage, language);
            CatalogFilter.matchTopic(query, topic, categorizer);
            List<RepoResponse> rows = compute(board, query, size);
            cache.set(key, rows, TTL);
            return rows;
        });
    }

    public RankOverview overview() {
        String key = cache.catalogKey("rank:overview");
        return cache.get(key, RankOverview.class).orElseGet(() -> {
            boolean active = catalog.filterInCatalog();
            RankOverview overview = new RankOverview(catalog.activeVersion(), repositories.snapshotDate(active),
                    repositories.deltaMode(active), section("learn_agent", 6), section("learn_backend", 6),
                    section("learn_fullstack", 6), section("skill_hot", 10), section("trending_weekly", 10),
                    section("trending_monthly", 10), section("frontier", 6));
            cache.set(key, overview, TTL);
            return overview;
        });
    }

    private List<RepoResponse> section(String board, int size) {
        Boolean visible = board.equals("frontier") ? Boolean.TRUE : catalog.visibility(null);
        return compute(board, CatalogFilter.of(null, null).query(visible), size);
    }

    private List<RepoResponse> compute(String board, LambdaQueryWrapper<Repository> query, int limit) {
        boolean v2 = catalog.activeVersion() >= 2;
        switch (board) {
            case "weekly", "monthly", "trending_weekly", "trending_monthly" -> {
                boolean weekly = board.endsWith("weekly");
                boolean trending = board.startsWith("trending_");
                if (trending) {
                    query.and(w -> w.eq(Repository::getPoolType, "trending").or().eq(Repository::getIsHotFeatured, true));
                    if (weekly) query.orderByDesc(Repository::getStarDelta7d);
                    else query.orderByDesc(Repository::getStarDelta30d);
                    query.orderByDesc(Repository::getVelocityScore, Repository::getStars, Repository::getId)
                            .last("LIMIT " + limit);
                    return hotRows(query, weekly ? 7 : 30);
                }
                if (!v2 && repositories.snapshotDate(catalog.filterInCatalog()) == null) {
                    query.ge(Repository::getPushedAt, LocalDateTime.now().minusDays(weekly ? 7 : 30))
                            .orderByDesc(Repository::getStars);
                } else {
                    // NULL deltas follow measured rows (including negative deltas). Rank pending rows by heat.
                    String delta = weekly ? "star_delta_7d" : "star_delta_30d";
                    query.last("ORDER BY " + delta + " DESC, IF(" + delta
                            + " IS NULL, heat_score, NULL) DESC, velocity_score DESC, stars DESC, id DESC LIMIT " + limit);
                    return fetch(query);
                }
            }
            case "learn_agent", "learn_backend", "learn_fullstack" -> {
                query.eq(Repository::getPoolType, "learnable");
                CatalogFilter.matchTrack(query, board.substring("learn_".length()));
                query.orderByDesc(Repository::getLearnScore, Repository::getVelocityScore, Repository::getStars);
            }
            case "frontier" -> query.eq(Repository::getPoolType, "frontier")
                    .orderByDesc(Repository::getStars, Repository::getStarDelta7d, Repository::getPushedAt);
            case "frontier_growth" -> query.eq(Repository::getPoolType, "frontier")
                    .orderByDesc(Repository::getVelocityScore, Repository::getStarDelta7d, Repository::getStars);
            case "skill_hot" -> query.eq(Repository::getPoolType, "skill")
                    .orderByDesc(Repository::getVelocityScore, Repository::getStars);
            case "active" -> query.orderByDesc(Repository::getHeatScore, Repository::getStars);
            case "new" -> query.ge(v2, Repository::getCreatedAt, LocalDateTime.now().minusDays(90))
                    .orderByDesc(Repository::getCreatedAt);
            default -> query.orderByDesc(Repository::getStars);
        }
        return fetch(query.orderByDesc(Repository::getId).last("LIMIT " + limit));
    }

    private List<RepoResponse> hotRows(LambdaQueryWrapper<Repository> query, int days) {
        var rows = repositories.selectList(query);
        // Between days 7 and 30 the weekly result may be real while the combined score is estimated.
        var partial = rows.stream().filter(r -> "frontier".equals(r.getPoolType())
                && r.getLastSnapshotDate() != null && "estimated".equals(r.getDeltaSource())).toList();
        if (!partial.isEmpty()) {
            var measured = repositories.measuredFrontierIds(days);
            return rows.stream().map(r -> assembler.toResponse(r,
                    measured.contains(r.getId()) ? "snapshot" : r.getDeltaSource())).toList();
        }
        return rows.stream().map(assembler::toResponse).toList();
    }

    private List<RepoResponse> fetch(LambdaQueryWrapper<Repository> query) {
        return repositories.selectList(query).stream().map(assembler::toResponse).toList();
    }
}
