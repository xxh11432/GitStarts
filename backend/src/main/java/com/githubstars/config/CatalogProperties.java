package com.githubstars.config;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

@Component
public record CatalogProperties(
        @Value("${app.catalog.filter-in-catalog:false}") boolean filterInCatalog,
        @Value("${app.catalog.cache-prefix:v1}") String cachePrefix,
        @Value("${app.catalog.active-version:1}") int activeVersion,
        @Value("${app.catalog.sync-mode:v1}") String syncMode,
        @Value("${app.catalog.snapshot-enabled:false}") boolean snapshotEnabled,
        @Value("${app.catalog.qdrant-collection:repo_chunks}") String qdrantCollection) {

    public boolean v2() {
        return "v2".equalsIgnoreCase(syncMode);
    }

    public Boolean visibility(Boolean override) {
        if (override != null) return override;
        return filterInCatalog ? Boolean.TRUE : null;
    }
}
