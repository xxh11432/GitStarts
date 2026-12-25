package com.githubstars.entity;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;

import com.baomidou.mybatisplus.annotation.TableField;
import java.time.LocalDate;
import java.time.LocalDateTime;

@TableName("repositories")
public class Repository {

    @TableId(type = IdType.AUTO)
    private Long id;
    private String fullName;
    private String name;
    private String owner;
    private String description;
    private String descriptionZh;
    private String descriptionZhHash;
    private LocalDateTime descriptionZhAt;
    private String homepage;
    private String language;
    private String license;
    private Integer stars;
    private Integer forks;
    private Integer watchers;
    private Integer openIssues;
    private Integer heatScore;
    private String topics;
    private String category;
    private String platform;
    private String platforms;
    private String latestReleaseTag;
    private LocalDateTime latestReleaseAt;
    private LocalDateTime releaseCheckedAt;
    private String defaultBranch;
    private LocalDateTime pushedAt;
    private LocalDateTime createdAt;
    private Integer archived;
    private Integer disabled;
    private LocalDateTime syncedAt;
    private String readmeSha;
    private LocalDateTime docsIndexedAt;
    private String repoSummary;
    private LocalDateTime summaryGeneratedAt;

    private String poolType;
    private String track;
    private String tracks;
    private String skillKind;
    private String difficulty;
    private String deployMode;
    private Integer learnScore;
    private Boolean isHotFeatured;
    private Integer sizeKb;
    private Boolean isFork;
    private Boolean isTemplate;
    private Boolean hasDockerCompose;
    private Boolean hasDockerfile;
    private Boolean hasEnvExample;
    private Boolean hasManifest;
    private Boolean hasTests;
    private Boolean hasReadmeSetup;
    private String localSignals;
    @TableField("star_delta_7d")
    private Integer starDelta7d;
    @TableField("star_delta_30d")
    private Integer starDelta30d;
    private String deltaSource;
    private Integer velocityScore;
    private LocalDate lastSnapshotDate;
    private Boolean inCatalog;
    private Integer catalogVersion;
    private String excludeReason;

    public Long getId() {
        return id;
    }

    public void setId(Long id) {
        this.id = id;
    }

    public String getFullName() {
        return fullName;
    }

    public void setFullName(String fullName) {
        this.fullName = fullName;
    }

    public String getName() {
        return name;
    }

    public void setName(String name) {
        this.name = name;
    }

    public String getOwner() {
        return owner;
    }

    public void setOwner(String owner) {
        this.owner = owner;
    }

    public String getDescription() {
        return description;
    }

    public void setDescription(String description) {
        this.description = description;
    }

    public String getDescriptionZh() { return descriptionZh; }
    public void setDescriptionZh(String value) { descriptionZh = value; }
    public String getDescriptionZhHash() { return descriptionZhHash; }
    public void setDescriptionZhHash(String value) { descriptionZhHash = value; }
    public LocalDateTime getDescriptionZhAt() { return descriptionZhAt; }
    public void setDescriptionZhAt(LocalDateTime value) { descriptionZhAt = value; }

    public String getHomepage() {
        return homepage;
    }

    public void setHomepage(String homepage) {
        this.homepage = homepage;
    }

    public String getLanguage() {
        return language;
    }

    public void setLanguage(String language) {
        this.language = language;
    }

    public String getLicense() {
        return license;
    }

    public void setLicense(String license) {
        this.license = license;
    }

    public Integer getHeatScore() {
        return heatScore;
    }

    public void setHeatScore(Integer heatScore) {
        this.heatScore = heatScore;
    }

    public Integer getStars() {
        return stars;
    }

    public void setStars(Integer stars) {
        this.stars = stars;
    }

    public Integer getForks() {
        return forks;
    }

    public void setForks(Integer forks) {
        this.forks = forks;
    }

    public Integer getWatchers() {
        return watchers;
    }

    public void setWatchers(Integer watchers) {
        this.watchers = watchers;
    }

    public Integer getOpenIssues() {
        return openIssues;
    }

    public void setOpenIssues(Integer openIssues) {
        this.openIssues = openIssues;
    }

    public String getTopics() {
        return topics;
    }

    public void setTopics(String topics) {
        this.topics = topics;
    }

    public String getCategory() {
        return category;
    }

    public void setCategory(String category) {
        this.category = category;
    }

    public String getPlatform() {
        return platform;
    }

    public void setPlatform(String platform) {
        this.platform = platform;
    }

    public String getPlatforms() {
        return platforms;
    }

    public void setPlatforms(String platforms) {
        this.platforms = platforms;
    }

    public String getLatestReleaseTag() {
        return latestReleaseTag;
    }

    public void setLatestReleaseTag(String latestReleaseTag) {
        this.latestReleaseTag = latestReleaseTag;
    }

    public LocalDateTime getLatestReleaseAt() {
        return latestReleaseAt;
    }

    public void setLatestReleaseAt(LocalDateTime latestReleaseAt) {
        this.latestReleaseAt = latestReleaseAt;
    }

    public LocalDateTime getReleaseCheckedAt() {
        return releaseCheckedAt;
    }

    public void setReleaseCheckedAt(LocalDateTime releaseCheckedAt) {
        this.releaseCheckedAt = releaseCheckedAt;
    }

    public String getDefaultBranch() {
        return defaultBranch;
    }

    public void setDefaultBranch(String defaultBranch) {
        this.defaultBranch = defaultBranch;
    }

    public LocalDateTime getPushedAt() {
        return pushedAt;
    }

    public void setPushedAt(LocalDateTime pushedAt) {
        this.pushedAt = pushedAt;
    }

    public LocalDateTime getCreatedAt() {
        return createdAt;
    }

    public void setCreatedAt(LocalDateTime createdAt) {
        this.createdAt = createdAt;
    }

    public Integer getArchived() {
        return archived;
    }

    public void setArchived(Integer archived) {
        this.archived = archived;
    }

    public Integer getDisabled() {
        return disabled;
    }

    public void setDisabled(Integer disabled) {
        this.disabled = disabled;
    }

    public LocalDateTime getSyncedAt() {
        return syncedAt;
    }

    public void setSyncedAt(LocalDateTime syncedAt) {
        this.syncedAt = syncedAt;
    }

    public String getReadmeSha() {
        return readmeSha;
    }

    public void setReadmeSha(String readmeSha) {
        this.readmeSha = readmeSha;
    }

    public LocalDateTime getDocsIndexedAt() {
        return docsIndexedAt;
    }

    public void setDocsIndexedAt(LocalDateTime docsIndexedAt) {
        this.docsIndexedAt = docsIndexedAt;
    }

    public String getRepoSummary() {
        return repoSummary;
    }

    public void setRepoSummary(String repoSummary) {
        this.repoSummary = repoSummary;
    }

    public LocalDateTime getSummaryGeneratedAt() {
        return summaryGeneratedAt;
    }

    public void setSummaryGeneratedAt(LocalDateTime summaryGeneratedAt) {
        this.summaryGeneratedAt = summaryGeneratedAt;
    }

    public String getPoolType() { return poolType; }
    public void setPoolType(String poolType) { this.poolType = poolType; }

    public String getTrack() { return track; }
    public void setTrack(String track) { this.track = track; }

    public String getTracks() { return tracks; }
    public void setTracks(String tracks) { this.tracks = tracks; }

    public String getSkillKind() { return skillKind; }
    public void setSkillKind(String skillKind) { this.skillKind = skillKind; }

    public String getDifficulty() { return difficulty; }
    public void setDifficulty(String difficulty) { this.difficulty = difficulty; }

    public String getDeployMode() { return deployMode; }
    public void setDeployMode(String deployMode) { this.deployMode = deployMode; }

    public Integer getLearnScore() { return learnScore; }
    public void setLearnScore(Integer learnScore) { this.learnScore = learnScore; }

    public Boolean getIsHotFeatured() { return isHotFeatured; }
    public void setIsHotFeatured(Boolean isHotFeatured) { this.isHotFeatured = isHotFeatured; }

    public Integer getSizeKb() { return sizeKb; }
    public void setSizeKb(Integer sizeKb) { this.sizeKb = sizeKb; }

    public Boolean getIsFork() { return isFork; }
    public void setIsFork(Boolean isFork) { this.isFork = isFork; }

    public Boolean getIsTemplate() { return isTemplate; }
    public void setIsTemplate(Boolean isTemplate) { this.isTemplate = isTemplate; }

    public Boolean getHasDockerCompose() { return hasDockerCompose; }
    public void setHasDockerCompose(Boolean hasDockerCompose) { this.hasDockerCompose = hasDockerCompose; }

    public Boolean getHasDockerfile() { return hasDockerfile; }
    public void setHasDockerfile(Boolean hasDockerfile) { this.hasDockerfile = hasDockerfile; }

    public Boolean getHasEnvExample() { return hasEnvExample; }
    public void setHasEnvExample(Boolean hasEnvExample) { this.hasEnvExample = hasEnvExample; }

    public Boolean getHasManifest() { return hasManifest; }
    public void setHasManifest(Boolean hasManifest) { this.hasManifest = hasManifest; }

    public Boolean getHasTests() { return hasTests; }
    public void setHasTests(Boolean hasTests) { this.hasTests = hasTests; }

    public Boolean getHasReadmeSetup() { return hasReadmeSetup; }
    public void setHasReadmeSetup(Boolean hasReadmeSetup) { this.hasReadmeSetup = hasReadmeSetup; }

    public String getLocalSignals() { return localSignals; }
    public void setLocalSignals(String localSignals) { this.localSignals = localSignals; }

    public Integer getStarDelta7d() { return starDelta7d; }
    public void setStarDelta7d(Integer starDelta7d) { this.starDelta7d = starDelta7d; }

    public Integer getStarDelta30d() { return starDelta30d; }
    public void setStarDelta30d(Integer starDelta30d) { this.starDelta30d = starDelta30d; }

    public String getDeltaSource() { return deltaSource; }
    public void setDeltaSource(String deltaSource) { this.deltaSource = deltaSource; }

    public Integer getVelocityScore() { return velocityScore; }
    public void setVelocityScore(Integer velocityScore) { this.velocityScore = velocityScore; }

    public LocalDate getLastSnapshotDate() { return lastSnapshotDate; }
    public void setLastSnapshotDate(LocalDate lastSnapshotDate) { this.lastSnapshotDate = lastSnapshotDate; }

    public Boolean getInCatalog() { return inCatalog; }
    public void setInCatalog(Boolean inCatalog) { this.inCatalog = inCatalog; }

    public Integer getCatalogVersion() { return catalogVersion; }
    public void setCatalogVersion(Integer catalogVersion) { this.catalogVersion = catalogVersion; }

    public String getExcludeReason() { return excludeReason; }
    public void setExcludeReason(String excludeReason) { this.excludeReason = excludeReason; }
}
