package com.githubstars.dto;

import com.fasterxml.jackson.annotation.JsonProperty;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;

public record RepoResponse(
        Long id,
        String fullName,
        String name,
        String owner,
        String description,
        String descriptionZh,
        String homepage,
        String language,
        String license,
        Integer stars,
        Integer forks,
        Integer watchers,
        Integer openIssues,
        Integer heatScore,
        List<String> topics,
        String category,
        String platform,
        List<String> platforms,
        String latestReleaseTag,
        LocalDateTime latestReleaseAt,
        String defaultBranch,
        LocalDateTime pushedAt,
        LocalDateTime createdAt,
        String repoSummary,
        String poolType, String track, List<String> tracks, String skillKind,
        String difficulty, String deployMode, Integer learnScore, Boolean isHotFeatured,
        Integer sizeKb, Boolean isFork, Boolean isTemplate, LocalSignals localSignals,
        Integer starDelta7d, Integer starDelta30d, String deltaSource, Integer velocityScore,
        LocalDate lastSnapshotDate, Boolean inCatalog, Integer catalogVersion, String legacyNote) {

    public record LocalSignals(Boolean hasDockerCompose, Boolean hasDockerfile, Boolean hasEnvExample,
                               Boolean hasManifest, Boolean hasTests, Boolean hasReadmeSetup) {}

    @JsonProperty(value = "hasDockerCompose", access = JsonProperty.Access.READ_ONLY)
    public Boolean hasDockerCompose() {
        return localSignals == null ? null : localSignals.hasDockerCompose();
    }
}
