package com.githubstars.dto;

import java.time.LocalDateTime;
import java.util.List;

/**
 * 索引 worker 的仓库游标分页：只返回索引需要的字段，避免传输 README。
 */
public record IndexRepoItem(
        Long repoId,
        String fullName,
        String defaultBranch,
        LocalDateTime pushedAt,
        String readmeSha,
        String readmeEtag,
        LocalDateTime docsIndexedAt,
        String language,
        String category,
        String license,
        String platform,
        Integer stars,
        Integer forks,
        LocalDateTime latestReleaseAt,
        String repoSummary,
        String description,
        String descriptionZh, String descriptionZhHash,
        List<String> topics, Integer sizeKb, Boolean archived,
        String poolType, String track, List<String> tracks, String skillKind, String difficulty,
        String deployMode, Integer learnScore, Boolean hasDockerCompose, Boolean inCatalog,
        Integer starDelta7d, Integer starDelta30d, String deltaSource, Integer catalogVersion) {
}
