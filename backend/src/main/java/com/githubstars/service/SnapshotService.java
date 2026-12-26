package com.githubstars.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.fasterxml.jackson.databind.JsonNode;
import com.githubstars.collector.GithubClient;
import com.githubstars.dto.RepoHistory;
import com.githubstars.exception.RepoNotFoundException;
import com.githubstars.entity.RepoStarSnapshot;
import com.githubstars.entity.Repository;
import com.githubstars.mapper.RepoStarSnapshotMapper;
import com.githubstars.mapper.RepositoryMapper;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;
import org.springframework.transaction.support.TransactionTemplate;

import java.time.LocalDate;
import java.time.ZoneId;
import java.time.temporal.ChronoUnit;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

@Service
public record SnapshotService(RepositoryMapper repositories, RepoStarSnapshotMapper snapshots,
                              GithubClient github, TransactionTemplate transactions) {
    private static final Logger log = LoggerFactory.getLogger(SnapshotService.class);
    private static final String FIELDS = "stargazerCount forkCount issues(states:OPEN){totalCount} pushedAt isArchived";

    private static final int HISTORY_DAYS = 90;
    private static final ZoneId SNAPSHOT_ZONE = ZoneId.of("Asia/Shanghai");

    public RepoHistory history(String fullName, String requestedDays) {
        int days = switch (requestedDays) {
            case "7" -> 7;
            case "90" -> HISTORY_DAYS;
            default -> 30;
        };
        Long id = repositories.idByFullName(fullName);
        if (id == null) throw new RepoNotFoundException(fullName);
        LocalDate today = LocalDate.now(SNAPSHOT_ZONE);
        var points = snapshots.series(id, today.minusDays(days - 1L)).stream()
                .filter(row -> !row.snapshotDate().isAfter(today))
                .map(row -> new RepoHistory.Point(row.snapshotDate(), row.stars(), row.forks(), row.openIssues()))
                .toList();
        return new RepoHistory(fullName, days, points);
    }

    public void capture() {
        LocalDate date = LocalDate.now(SNAPSHOT_ZONE);
        long after = 0;
        while (true) {
            var batch = repositories.selectList(new LambdaQueryWrapper<Repository>()
                    .select(Repository::getId, Repository::getOwner, Repository::getName,
                            Repository::getCreatedAt, Repository::getPoolType)
                    .eq(Repository::getInCatalog, true).gt(Repository::getId, after)
                    .orderByAsc(Repository::getId).last("LIMIT 50"));
            if (batch.isEmpty()) break;
            after = batch.get(batch.size() - 1).getId();
            try {
                JsonNode data = github.repositoryBatch(batch, FIELDS);
                transactions.executeWithoutResult(tx -> save(batch, data, date));
            } catch (RuntimeException ex) {
                log.warn("Snapshot batch ending at {} failed", after, ex);
            }
        }
        while (snapshots.prune(date.minusDays(HISTORY_DAYS - 1L)) == 500) {
            // Bound the transaction and row locks for each delete.
        }
    }

    private void save(List<Repository> repos, JsonNode data, LocalDate date) {
        LocalDate week = date.minusDays(7);
        LocalDate month = date.minusDays(30);
        Map<Long, Integer> weekly = new HashMap<>();
        Map<Long, Integer> monthly = new HashMap<>();
        for (var row : snapshots.history(repos.stream().map(Repository::getId).toList(), week, month)) {
            (week.equals(row.snapshotDate()) ? weekly : monthly).put(row.repoId(), row.stars());
        }
        for (int i = 0; i < repos.size(); i++) {
            Repository repo = repos.get(i);
            long id = repo.getId();
            JsonNode node = data.path("r" + i);
            if (!node.path("stargazerCount").isInt() || !node.path("forkCount").isInt()
                    || !node.path("issues").path("totalCount").isInt()) continue;
            int stars = node.get("stargazerCount").asInt();
            int forks = node.get("forkCount").asInt();
            int issues = node.get("issues").get("totalCount").asInt();
            var pushed = SyncService.parseDate(node.path("pushedAt"));
            var delta = calculate(stars, weekly.get(id), monthly.get(id),
                    repo.getCreatedAt() == null ? null : repo.getCreatedAt().toLocalDate(), date, repo.getPoolType());
            snapshots.upsert(new RepoStarSnapshot(id, date, stars, forks, issues));
            // Explicit SET also clears stale deltas when a historical day is missing.
            repositories.update(null, new LambdaUpdateWrapper<Repository>()
                    .eq(Repository::getId, id).eq(Repository::getInCatalog, true)
                    .set(Repository::getStars, stars).set(Repository::getForks, forks)
                    .set(Repository::getOpenIssues, issues).set(Repository::getPushedAt, pushed)
                    .set(Repository::getArchived, node.path("isArchived").asBoolean() ? 1 : 0)
                    .set(Repository::getHeatScore, ActivityScore.score(stars, pushed))
                    .set(Repository::getStarDelta7d, delta.week()).set(Repository::getStarDelta30d, delta.month())
                    .set(Repository::getVelocityScore, delta.velocity()).set(Repository::getDeltaSource, delta.source())
                    .set(Repository::getLastSnapshotDate, date));
        }
    }

    record Delta(Integer week, Integer month, String source, int velocity) {}

    static Delta calculate(int stars, Integer previousWeek, Integer previousMonth, LocalDate created, LocalDate date) {
        return calculate(stars, previousWeek, previousMonth, created, date, null);
    }

    static Delta calculate(int stars, Integer previousWeek, Integer previousMonth, LocalDate created, LocalDate date,
                           String pool) {
        Integer week = previousWeek == null ? null : stars - previousWeek;
        Integer month = previousMonth == null ? null : stars - previousMonth;
        long age = created == null ? Long.MAX_VALUE : ChronoUnit.DAYS.between(created, date);
        String source = week == null ? "pending" : "snapshot";
        boolean breakout = "frontier".equals(pool) && created != null
                && !created.isBefore(LocalDate.of(2025, 1, 1)) && age >= 0;
        // Estimate only the missing window. Combined velocity remains estimated until both are measured.
        if (breakout && month == null) {
            month = (int) Math.round(stars * 30.0 / Math.max(1, age));
            source = "estimated";
        }
        if (week == null && (breakout || (age >= 0 && age <= 90))) {
            week = (int) Math.round(stars * 7.0 / Math.max(1, age));
            source = "estimated";
        }
        int velocity = (int) Math.round(growth(week) * 70 + growth(month) * 30);
        return new Delta(week, month, source, velocity);
    }

    private static double growth(Integer delta) {
        return delta == null ? 0 : Math.log10(1.0 + Math.max(delta, 0));
    }
}
