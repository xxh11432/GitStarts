package com.githubstars.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.githubstars.config.CatalogProperties;
import com.githubstars.dto.IndexRepoItem;
import com.githubstars.dto.IndexRepoPage;
import com.githubstars.dto.PendingDocItem;
import com.githubstars.dto.PendingDocPage;
import com.githubstars.dto.RepoDocumentUpsertRequest;
import com.githubstars.dto.RepoReadmeResponse;
import com.githubstars.dto.RepoResponse;
import com.githubstars.entity.RepoDocument;
import com.githubstars.entity.Repository;
import com.githubstars.mapper.RepoDocumentMapper;
import com.githubstars.mapper.RepositoryMapper;
import org.springframework.stereotype.Service;

import java.time.LocalDateTime;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;

/**
 * 文档与索引状态：ingest-worker 经内部接口读写，backend 仍是唯一数据出口。
 */
@Service
public class DocumentService {

    private static final String KIND_README = "readme";
    private static final int CONTENT_MAX_LENGTH = 2_000_000;
    // 摘要回填只需要 README 开头部分，截断后传输更轻
    private static final int README_EXCERPT_LENGTH = 8000;

    private final RepoDocumentMapper documentMapper;
    private final RepositoryMapper repositoryMapper;
    private final RepoAssembler assembler;

    private final CatalogProperties catalog;

    public DocumentService(RepoDocumentMapper documentMapper, RepositoryMapper repositoryMapper,
                           RepoAssembler assembler, CatalogProperties catalog) {
        this.catalog = catalog;
        this.documentMapper = documentMapper;
        this.repositoryMapper = repositoryMapper;
        this.assembler = assembler;
    }

    public IndexRepoPage listIndexRepos(Long cursor, int limit, String poolType, String track,
                                        Boolean inCatalog, Integer targetCatalogVersion) {
        int pageSize = Math.min(Math.max(limit, 1), 500);
        long after = cursor == null ? 0L : cursor;
        // Approved overlaps keep V1 visibility and may still carry stale V1 archive flags.
        boolean targeted = targetCatalogVersion != null;
        List<Repository> repos = repositoryMapper.selectList(
                CatalogFilter.of(poolType, track).query(targeted ? null : catalog.visibility(inCatalog))
                        .eq(targeted, Repository::getCatalogVersion, targetCatalogVersion)
                        .gt(Repository::getId, after)
                        .eq(!targeted, Repository::getArchived, 0)
                        .eq(!targeted, Repository::getDisabled, 0)
                        .orderByAsc(Repository::getId)
                        .last("LIMIT " + pageSize));
        if (repos.isEmpty()) return new IndexRepoPage(List.of(), null);
        Map<Long, String> etags = documentMapper.selectList(new LambdaQueryWrapper<RepoDocument>()
                        .select(RepoDocument::getRepoId, RepoDocument::getEtag)
                        .eq(RepoDocument::getKind, KIND_README)
                        .in(RepoDocument::getRepoId, repos.stream().map(Repository::getId).toList()))
                .stream().filter(document -> document.getEtag() != null)
                .collect(Collectors.toMap(RepoDocument::getRepoId, RepoDocument::getEtag));
        List<IndexRepoItem> items = repos.stream()
                .map(repo -> new IndexRepoItem(repo.getId(), repo.getFullName(), repo.getDefaultBranch(),
                        repo.getPushedAt(), repo.getReadmeSha(), etags.get(repo.getId()), repo.getDocsIndexedAt(),
                        repo.getLanguage(), repo.getCategory(), repo.getLicense(), repo.getPlatform(),
                        repo.getStars(), repo.getForks(), repo.getLatestReleaseAt(),
                        repo.getRepoSummary(), repo.getDescription(),
                        repo.getDescriptionZh(), repo.getDescriptionZhHash(),
                        assembler.parseTopics(repo.getTopics()), repo.getSizeKb(), Integer.valueOf(1).equals(repo.getArchived()),
                        repo.getPoolType(), repo.getTrack(),
                        assembler.parseTopics(repo.getTracks()), repo.getSkillKind(), repo.getDifficulty(),
                        repo.getDeployMode(), repo.getLearnScore(), repo.getHasDockerCompose(),
                        !Boolean.FALSE.equals(repo.getInCatalog()), repo.getStarDelta7d(), repo.getStarDelta30d(),
                        repo.getDeltaSource(), repo.getCatalogVersion())).toList();
        Long nextCursor = items.get(items.size() - 1).repoId();
        return new IndexRepoPage(items, nextCursor);
    }

    /**
     * 语言检测回填：返回尚未检测（lang_checked_at 为空）或翻译失败（lang=2）的 README。
     * 由 ingest-worker 定期拉取，翻译成功后回写 content 与 lang。
     */
    public PendingDocPage listPendingLangDocs(Long cursor, int limit, Integer targetCatalogVersion) {
        int pageSize = Math.min(Math.max(limit, 1), 50);
        long after = cursor == null ? 0L : cursor;
        List<RepoDocument> docs = documentMapper.selectList(
                new LambdaQueryWrapper<RepoDocument>()
                        .eq(RepoDocument::getKind, KIND_README)
                        .apply(targetCatalogVersion != null,
                                "repo_id IN (SELECT id FROM repositories WHERE catalog_version={0})", targetCatalogVersion)
                        .inSql(targetCatalogVersion == null && catalog.filterInCatalog(), RepoDocument::getRepoId,
                                "SELECT id FROM repositories WHERE in_catalog=1")
                        .gt(RepoDocument::getRepoId, after)
                        .isNotNull(RepoDocument::getContent)
                        .ne(RepoDocument::getContent, "")
                        .and(w -> w.isNull(RepoDocument::getLangCheckedAt)
                                .or()
                                .eq(RepoDocument::getLang, 2))
                        .orderByAsc(RepoDocument::getRepoId)
                        .last("LIMIT " + pageSize));
        if (docs.isEmpty()) {
            return new PendingDocPage(List.of(), null);
        }
        List<Long> repoIds = docs.stream().map(RepoDocument::getRepoId).toList();
        Map<Long, Repository> repos = repositoryMapper.selectBatchIds(repoIds).stream()
                .collect(Collectors.toMap(Repository::getId, repo -> repo));
        List<PendingDocItem> items = docs.stream()
                .filter(doc -> repos.containsKey(doc.getRepoId()))
                .map(doc -> {
                    Repository repo = repos.get(doc.getRepoId());
                    return new PendingDocItem(doc.getRepoId(), repo.getFullName(), doc.getSourceUrl(),
                            doc.getSha(), doc.getEtag(), doc.getContent(), doc.getTokenCount(),
                            doc.getLang(), repo.getPushedAt(), repo.getLanguage(), repo.getCategory(),
                            repo.getLicense(), repo.getPlatform(), repo.getStars(),
                            repo.getDescription(), repo.getDescriptionZh(), repo.getDescriptionZhHash(),
                            repo.getPoolType(), repo.getTrack(), assembler.parseTopics(repo.getTracks()),
                            repo.getSkillKind(), repo.getDifficulty(), repo.getDeployMode(), repo.getLearnScore(),
                            repo.getHasDockerCompose(), !Boolean.FALSE.equals(repo.getInCatalog()), repo.getCatalogVersion());
                })
                .toList();
        Long nextCursor = docs.get(docs.size() - 1).getRepoId();
        return new PendingDocPage(items, nextCursor);
    }

    public Long upsert(RepoDocumentUpsertRequest request) {
        if (request.repoId() == null) {
            throw new IllegalArgumentException("repoId 必填");
        }
        String kind = request.kind() == null || request.kind().isBlank() ? KIND_README : request.kind();
        if (request.content() != null && request.content().length() > CONTENT_MAX_LENGTH) {
            throw new IllegalArgumentException("文档内容超出长度上限");
        }
        Repository repo = repositoryMapper.selectById(request.repoId());
        if (repo == null) {
            throw new IllegalArgumentException("仓库不存在：" + request.repoId());
        }

        RepoDocument existing = documentMapper.selectOne(new LambdaQueryWrapper<RepoDocument>()
                .eq(RepoDocument::getRepoId, request.repoId())
                .eq(RepoDocument::getKind, kind));

        LocalDateTime now = LocalDateTime.now();
        RepoDocument document = existing == null ? new RepoDocument() : existing;
        document.setRepoId(request.repoId());
        document.setKind(kind);
        document.setSourceUrl(request.sourceUrl());
        document.setSha(request.sha());
        document.setEtag(request.etag());
        document.setContent(request.content());
        document.setTokenCount(request.tokenCount());
        if (request.lang() != null) {
            // 只有 worker 明确上报语言状态时才覆盖，manifest 等其它 kind 不受影响
            document.setLang(request.lang());
            document.setLangCheckedAt(now);
        }
        document.setFetchedAt(now);
        if (existing == null) {
            documentMapper.insert(document);
        } else {
            documentMapper.updateById(document);
        }

        if (KIND_README.equals(kind)) {
            repositoryMapper.update(null, new LambdaUpdateWrapper<Repository>()
                    .eq(Repository::getId, request.repoId())
                    .set(Repository::getReadmeSha, request.sha()));
        }
        return document.getId();
    }

    /**
     * 读取已存 README 原文，供 worker 回填摘要；内容在服务端截断，避免大文档传输。
     */
    public RepoReadmeResponse getReadme(Long repoId) {
        if (repoId == null) {
            throw new IllegalArgumentException("repoId 必填");
        }
        RepoDocument document = documentMapper.selectOne(new LambdaQueryWrapper<RepoDocument>()
                .eq(RepoDocument::getRepoId, repoId)
                .eq(RepoDocument::getKind, KIND_README));
        if (document == null || document.getContent() == null) {
            return new RepoReadmeResponse(repoId, "", null, null, null);
        }
        String content = document.getContent();
        if (content.length() > README_EXCERPT_LENGTH) {
            content = content.substring(0, README_EXCERPT_LENGTH);
        }
        return new RepoReadmeResponse(repoId, content, document.getSha(), document.getEtag(),
                document.getLang());
    }

    /**
     * worker 生成仓库档案摘要后回写；500 字符上限在服务端再裁一次。
     */
    public void updateSummary(Long repoId, String summary) {
        if (repoId == null) {
            throw new IllegalArgumentException("repoId 必填");
        }
        String value = summary == null ? null : summary.trim();
        if (value != null && value.length() > 500) {
            value = value.substring(0, 500);
        }
        repositoryMapper.update(null, new LambdaUpdateWrapper<Repository>()
                .eq(Repository::getId, repoId)
                .set(Repository::getRepoSummary, value)
                .set(Repository::getSummaryGeneratedAt, LocalDateTime.now()));
    }

    public void updateDescriptionZh(Long repoId, String translation, String sourceHash) {
        Repository repo = repositoryMapper.selectById(repoId);
        if (repo == null || repo.getDescription() == null || repo.getDescription().isBlank()) {
            throw new IllegalArgumentException("仓库或原简介不存在");
        }
        String hash = Descriptions.hash(repo.getDescription());
        if (sourceHash != null && !hash.equals(sourceHash)) {
            throw new IllegalArgumentException("仓库简介已变更");
        }
        // Match bytes, including case, even on a case-insensitive MySQL collation.
        int updated = repositoryMapper.update(null, new LambdaUpdateWrapper<Repository>()
                .eq(Repository::getId, repoId)
                .apply("BINARY description = BINARY {0}", repo.getDescription())
                .set(Repository::getDescriptionZh, translation.strip())
                .set(Repository::getDescriptionZhHash, hash)
                .set(Repository::getDescriptionZhAt, LocalDateTime.now()));
        if (updated == 0) throw new IllegalArgumentException("仓库简介已变更");
    }

    public void markIndexed(List<Long> repoIds) {
        if (repoIds == null || repoIds.isEmpty()) {
            return;
        }
        LocalDateTime now = LocalDateTime.now();
        repositoryMapper.update(null, new LambdaUpdateWrapper<Repository>()
                .in(Repository::getId, repoIds)
                .set(Repository::getDocsIndexedAt, now));
    }

    public List<RepoResponse> batch(List<String> fullNames) {
        if (fullNames == null || fullNames.isEmpty()) {
            return List.of();
        }
        List<String> unique = fullNames.stream()
                .filter(name -> name != null && !name.isBlank())
                .distinct()
                .limit(100)
                .toList();
        if (unique.isEmpty()) {
            return List.of();
        }
        List<Repository> repos = repositoryMapper.selectList(
                new LambdaQueryWrapper<Repository>().eq(catalog.filterInCatalog(), Repository::getInCatalog, true)
                        .in(Repository::getFullName, unique));
        Set<String> requested = Set.copyOf(unique);
        return repos.stream()
                .filter(repo -> requested.contains(repo.getFullName()))
                .sorted((left, right) -> Integer.compare(
                        unique.indexOf(left.getFullName()), unique.indexOf(right.getFullName())))
                .map(assembler::toResponse)
                .toList();
    }
}
