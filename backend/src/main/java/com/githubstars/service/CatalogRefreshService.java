package com.githubstars.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.fasterxml.jackson.databind.JsonNode;
import com.githubstars.collector.GithubClient;
import com.githubstars.config.CatalogProperties;
import com.githubstars.entity.Repository;
import com.githubstars.mapper.RepositoryMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/** Incremental maintenance of the approved catalog. Initial loading is an offline operation. */
@Service
public record CatalogRefreshService(RepositoryMapper repositories, GithubClient github, SyncService sync,
                                    TagService tags, CatalogProperties catalog, TransactionTemplate transactions) {
    private static final Logger log = LoggerFactory.getLogger(CatalogRefreshService.class);
    private static final String SIGNALS = """
            diskUsage isArchived isFork isTemplate languages(first:1){totalCount}
            latestRelease{tagName publishedAt}
            root:object(expression:"HEAD:"){... on Tree{entries{name}}}
            tests:object(expression:"HEAD:src/test"){id}
            cursorRules:object(expression:"HEAD:.cursor/rules"){id}
            """;

    public void learnable() {
        refresh("learnable", "agent", 850, List.of("ai-agents", "rag", "langgraph", "ollama"));
        refresh("learnable", "backend", 750, List.of("spring-boot", "fastapi", "rbac", "backend"));
        refresh("learnable", "fullstack", 800, List.of("fullstack", "full-stack", "saas-starter", "mern"));
    }

    public void skills() {
        refresh("skill", null, 400, List.of("agent-skills", "claude-skills", "codex-skills", "mcp-server",
                "claude-code", "codex"));
    }

    public void trending() {
        refresh("trending", null, 200, List.of());
        Set<Long> hot = new HashSet<>(repositories.selectList(new LambdaQueryWrapper<Repository>()
                .select(Repository::getId).eq(Repository::getInCatalog, true)
                .in(Repository::getPoolType, "learnable", "skill")
                .gt(Repository::getStarDelta7d, 0)
                .orderByDesc(Repository::getStarDelta7d, Repository::getVelocityScore, Repository::getId)
                .last("LIMIT 100")).stream().map(Repository::getId).toList());
        for (Repository old : repositories.selectList(new LambdaQueryWrapper<Repository>()
                .select(Repository::getId).eq(Repository::getInCatalog, true)
                // Frontier membership is curated, independent of the rotating featured slots.
                .in(Repository::getPoolType, "learnable", "skill").eq(Repository::getIsHotFeatured, true))) {
            if (!hot.remove(old.getId())) {
                repositories.update(null, new LambdaUpdateWrapper<Repository>()
                        .eq(Repository::getId, old.getId()).set(Repository::getIsHotFeatured, false));
            }
        }
        if (!hot.isEmpty()) repositories.update(null, new LambdaUpdateWrapper<Repository>()
                .in(Repository::getId, hot).set(Repository::getIsHotFeatured, true));
    }

    private void refresh(String pool, String track, int target, List<String> topics) {
        LocalDateTime now = LocalDateTime.now();
        boolean learnable = "learnable".equals(pool);
        boolean trending = "trending".equals(pool);
        List<Repository> candidates = new ArrayList<>();
        Set<String> seen = new HashSet<>();
        if (trending) {
            search("created:>=" + now.minusDays(7).toLocalDate() + " stars:>=50", 1, 100, candidates);
            String month = "created:>=" + now.minusDays(30).toLocalDate() + " stars:>=150";
            search(month, 1, 100, candidates);
            search(month, 2, 100, candidates);
            if (candidates.size() > 250) candidates.subList(250, candidates.size()).clear();
        } else {
            for (String topic : topics) {
                String stars = learnable ? "80..50000" : ">=50";
                int days = learnable && !"agent".equals(track) ? 365 : 180;
                search("topic:" + topic + " stars:" + stars + " pushed:>=" + now.minusDays(days).toLocalDate(),
                        1, 50, candidates);
            }
        }
        candidates.removeIf(r -> !seen.add(r.getFullName()) || !SyncV2Rules.candidate(r, pool, track, now));
        if (candidates.isEmpty()) return;
        Set<String> known = new HashSet<>(repositories.selectList(new LambdaQueryWrapper<Repository>()
                .select(Repository::getFullName).in(Repository::getFullName, seen))
                .stream().map(Repository::getFullName).toList());
        candidates.removeIf(r -> known.contains(r.getFullName()));
        if (!trending) {
            List<Repository> qualified = new ArrayList<>();
            for (int from = 0; from < candidates.size(); from += 50) {
                var batch = candidates.subList(from, Math.min(from + 50, candidates.size()));
                JsonNode data = github.repositoryBatch(batch, SIGNALS);
                for (int i = 0; i < batch.size(); i++) {
                    Repository repo = batch.get(i);
                    JsonNode node = data.path("r" + i);
                    if (!node.isObject()) continue;
                    repo.setPoolType(pool);
                    try {
                        String readme = github.getReadme(repo.getOwner(), repo.getName());
                        if (readme == null || !SyncV2Rules.enrich(repo, node, readme, now)) continue;
                        String tag = node.path("latestRelease").path("tagName").asText(null);
                        if (tag != null && tag.length() <= 64) repo.setLatestReleaseTag(tag);
                        repo.setLatestReleaseAt(SyncService.parseDate(node.path("latestRelease").path("publishedAt")));
                        qualified.add(repo);
                    } catch (RuntimeException e) {
                        log.warn("Skipping {}: {}", repo.getFullName(), e.getMessage());
                    }
                }
            }
            candidates = qualified;
        }
        for (Repository repo : candidates) {
            repo.setPoolType(pool);
            repo.setInCatalog(true);
            repo.setCatalogVersion(catalog.activeVersion());
            if (learnable) {
                repo.setTrack(track);
                repo.setTracks("[\"" + track + "\"]");
                repo.setCategory(switch (track) {
                    case "agent" -> "AI Agent";
                    case "backend" -> "后端开发";
                    default -> "全栈开发";
                });
            }
            var delta = SnapshotService.calculate(repo.getStars(), null, null,
                    repo.getCreatedAt().toLocalDate(), now.toLocalDate());
            repo.setStarDelta7d(delta.week());
            repo.setDeltaSource(delta.source());
            repo.setVelocityScore(delta.velocity());
        }
        replace(pool, track, target, candidates, now);
    }

    private void search(String query, int page, int size, List<Repository> out) {
        var items = github.searchRepositories(query + " archived:false fork:false", "stars", "desc", page, size);
        for (JsonNode item : items.path("items")) out.add(sync.mapRepo(item));
    }

    private void replace(String pool, String track, int target, List<Repository> candidates, LocalDateTime now) {
        List<Repository> current = new ArrayList<>(repositories.selectList(new LambdaQueryWrapper<Repository>()
                .eq(Repository::getInCatalog, true).eq(Repository::getPoolType, pool)
                .eq(track != null, Repository::getTrack, track)));
        Comparator<Repository> quality = Comparator.comparingInt((Repository r) -> switch (pool) {
            case "learnable" -> r.getLearnScore();
            case "trending" -> r.getStarDelta7d() == null ? 0 : r.getStarDelta7d();
            default -> r.getVelocityScore();
        }).thenComparingInt(Repository::getStars);
        current.sort(Comparator.comparing((Repository r) -> !expired(r, now)).thenComparing(quality));
        candidates.sort(quality.reversed());
        // The separately reviewed frontier pool is maintained by daily snapshots only.
        long room = 3000 - repositories.selectCount(new LambdaQueryWrapper<Repository>()
                .eq(Repository::getInCatalog, true).in(Repository::getPoolType, "learnable", "skill", "trending"));
        int vacancies = Math.max(0, Math.min(target - current.size(), (int) room));
        int replaced = 0;
        int added = 0;
        for (Repository next : candidates) {
            if (added >= vacancies && replaced == current.size()) break;
            Repository old = added < vacancies ? null : current.get(replaced);
            if (old != null && !expired(old, now)
                    && ("learnable".equals(pool) || quality.compare(next, old) <= 0)) break;
            // Commit replacement and soft retirement together. No network calls under row locks.
            transactions.executeWithoutResult(tx -> {
                if (old != null && repositories.update(null, new LambdaUpdateWrapper<Repository>()
                        .eq(Repository::getId, old.getId()).eq(Repository::getPoolType, pool)
                        .eq(Repository::getInCatalog, true)
                        .set(Repository::getInCatalog, false).set(Repository::getExcludeReason, "refresh")) != 1) {
                    throw new IllegalStateException("Catalog changed during refresh");
                }
                repositories.insert(next);
                tags.syncTags(next);
            });
            if (old != null) replaced++;
            added++;
        }
        log.info("Catalog refresh {}/{} admitted {}, retired {}", pool, track, added, replaced);
    }

    private static boolean expired(Repository r, LocalDateTime now) {
        if (r.getArchived() == 1 || r.getDisabled() == 1 || r.getPushedAt() == null) return true;
        return switch (r.getPoolType()) {
            case "skill" -> SyncV2Rules.excludedSkill(r) || r.getStars() < 50 || r.getPushedAt().isBefore(now.minusDays(180));
            case "learnable" -> !SyncV2Rules.withinBounds(r.getStars(), Boolean.TRUE.equals(r.getHasDockerCompose()))
                    || r.getPushedAt().isBefore(now.minusMonths(18));
            default -> r.getPushedAt().isBefore(now.minusDays(30));
        };
    }
}
