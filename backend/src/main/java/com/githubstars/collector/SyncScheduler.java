package com.githubstars.collector;

import com.githubstars.service.SyncService;
import com.githubstars.service.CacheService;
import com.githubstars.service.RepoBm25Index;
import com.githubstars.service.SnapshotService;
import com.githubstars.service.CatalogRefreshService;
import com.githubstars.config.CatalogProperties;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Component
@ConditionalOnProperty(name = "github.sync-enabled", havingValue = "true", matchIfMissing = true)
public class SyncScheduler {

    private static final Logger log = LoggerFactory.getLogger(SyncScheduler.class);

    private final SyncService syncService;
    private final RepoBm25Index index;
    private final CacheService cache;

    private final CatalogProperties catalog;
    private final SnapshotService snapshots;
    private final CatalogRefreshService refresh;

    public SyncScheduler(SyncService syncService, CatalogProperties catalog, SnapshotService snapshots,
                         CatalogRefreshService refresh, RepoBm25Index index, CacheService cache) {
        this.index = index;
        this.cache = cache;
        this.catalog = catalog;
        this.snapshots = snapshots;
        this.refresh = refresh;
        this.syncService = syncService;
    }

    /** 每小时增量更新已收录仓库的最新数据。 */
    @Scheduled(initialDelay = 60_000, fixedDelay = 3_600_000)
    public void incrementalJob() {
        if (catalog.v2()) return;
        log.info("开始增量同步");
        syncService.incrementalSync();
    }

    /** 每天按分层策略补齐到目标仓库总量（高星基石 + 近期活跃 + 语言覆盖）。 */
    @Scheduled(initialDelay = 120_000, fixedDelay = 24 * 3_600_000)
    public void discoveryJob() {
        if (catalog.v2()) return;
        log.info("开始分层发现补齐");
        syncService.discoverySync();
    }

    /** 每天刷新一批仓库的最新 Release 版本号（GraphQL 批量）。 */
    @Scheduled(initialDelay = 180_000, fixedDelay = 24 * 3_600_000)
    public void releaseJob() {
        if (catalog.v2()) return;
        log.info("开始刷新 Release 版本");
        syncService.refreshReleases(syncService.releaseRefreshBudget());
    }

    private void runCatalogJob(Runnable task) {
        syncService.runCatalogJob(() -> {
            try {
                task.run();
            } finally {
                // A failed later batch can still leave committed changes from earlier ones.
                cache.invalidateCatalog();
                index.invalidate();
            }
        });
    }

    @Scheduled(cron = "0 30 2 * * *", zone = "Asia/Shanghai")
    public void snapshotJob() {
        if (catalog.v2() && catalog.snapshotEnabled()) runCatalogJob(snapshots::capture);
    }

    @Scheduled(cron = "0 30 3 * * *", zone = "Asia/Shanghai")
    public void trendingRefreshJob() {
        if (catalog.v2()) runCatalogJob(refresh::trending);
    }

    @Scheduled(cron = "0 0 4 * * SUN", zone = "Asia/Shanghai")
    public void skillRefreshJob() {
        if (catalog.v2()) runCatalogJob(refresh::skills);
    }

    @Scheduled(cron = "0 0 4 * * WED", zone = "Asia/Shanghai")
    public void learnableRefreshJob() {
        if (catalog.v2()) runCatalogJob(refresh::learnable);
    }
}
