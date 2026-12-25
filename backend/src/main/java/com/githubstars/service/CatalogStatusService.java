package com.githubstars.service;

import com.githubstars.config.CatalogProperties;
import com.githubstars.mapper.CatalogBatchMapper;
import com.githubstars.mapper.RepositoryMapper;
import org.springframework.stereotype.Service;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;

@Service
public record CatalogStatusService(CatalogProperties catalog, RepositoryMapper repositories, CatalogBatchMapper batches) {
    public record Status(int activeVersion, boolean filterInCatalog, String cachePrefix, String qdrantCollection,
                         Map<String, Long> poolCounts, Map<String, Long> trackCounts, LocalDate lastSnapshotDate,
                         double deltaCoveragePct, String lastBatchStatus, long legacyFavoritedCount) {}

    public Status status() {
        return new Status(catalog.activeVersion(), catalog.filterInCatalog(), catalog.cachePrefix(),
                catalog.qdrantCollection(), counts(repositories.countByPoolType(true)),
                counts(repositories.countByTrack(true)), repositories.snapshotDate(true),
                repositories.deltaCoveragePct(), batches.lastStatus(), repositories.legacyFavoritedCount());
    }

    private static Map<String, Long> counts(List<Map<String, Object>> rows) {
        return rows.stream().collect(Collectors.toMap(row -> row.get("name").toString(),
                row -> ((Number) row.get("cnt")).longValue()));
    }
}
