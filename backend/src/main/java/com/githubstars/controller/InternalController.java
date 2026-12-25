package com.githubstars.controller;

import com.githubstars.dto.AiMetricRequest;
import com.githubstars.dto.ComparisonSaveRequest;
import com.githubstars.dto.ConversationCreateRequest;
import com.githubstars.dto.DescriptionZhRequest;
import com.githubstars.dto.GithubSearchItem;
import com.githubstars.dto.GithubSearchRequest;
import com.githubstars.dto.IdeaCreateRequest;
import com.githubstars.dto.IdeaResponse;
import com.githubstars.dto.IdeaUpdateRequest;
import com.githubstars.dto.IndexMarkRequest;
import com.githubstars.dto.IndexRepoPage;
import com.githubstars.dto.MessageCreateRequest;
import com.githubstars.dto.PendingDocPage;
import com.githubstars.dto.QuotaCommitRequest;
import com.githubstars.dto.QuotaReleaseRequest;
import com.githubstars.dto.QuotaReserveRequest;
import com.githubstars.dto.QuotaReserveResponse;
import com.githubstars.dto.QuotaResponse;
import com.githubstars.dto.RepoBatchRequest;
import com.githubstars.dto.RepoDocumentUpsertRequest;
import com.githubstars.dto.RepoReadmeResponse;
import com.githubstars.dto.RepoResponse;
import com.githubstars.dto.RepoSummaryUpdateRequest;
import com.githubstars.security.BusinessPrincipal;
import com.githubstars.service.ComparisonService;
import com.githubstars.service.CatalogFilter;
import com.githubstars.service.ConversationService;
import com.githubstars.service.DocumentService;
import com.githubstars.service.IdeaService;
import com.githubstars.service.OpsMetricsService;
import com.githubstars.service.QuotaKind;
import com.githubstars.service.QuotaService;
import com.githubstars.service.RankService;
import com.githubstars.service.RepoService;
import jakarta.validation.Valid;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.authentication.AnonymousAuthenticationToken;
import org.springframework.security.core.Authentication;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 服务间接口：仅 llm-service 调用（X-Internal-Token + Nginx 外网 404）。
 */
@RestController
@RequestMapping("/internal")
public class InternalController {

    private final QuotaService quotaService;
    private final RepoService repoService;
    private final RankService rankService;
    private final ConversationService conversationService;
    private final DocumentService documentService;
    private final IdeaService ideaService;
    private final ComparisonService comparisonService;
    private final OpsMetricsService opsMetricsService;

    public InternalController(QuotaService quotaService, RepoService repoService,
                              RankService rankService, ConversationService conversationService,
                              DocumentService documentService, IdeaService ideaService,
                              ComparisonService comparisonService, OpsMetricsService opsMetricsService) {
        this.quotaService = quotaService;
        this.repoService = repoService;
        this.rankService = rankService;
        this.conversationService = conversationService;
        this.documentService = documentService;
        this.ideaService = ideaService;
        this.comparisonService = comparisonService;
        this.opsMetricsService = opsMetricsService;
    }

    @PostMapping("/quota/reserve")
    public ResponseEntity<Object> reserveQuota(@RequestBody QuotaReserveRequest request) {
        if (request.userId() == null) {
            throw new IllegalArgumentException("userId 必填");
        }
        QuotaKind kind = QuotaKind.from(request.kind());
        QuotaService.Reservation reservation = quotaService.reserve(request.userId(), kind,
                request.clientKey(), request.fingerprint(), request.requestId());
        String resetAt = quotaService.resetAt();

        if (!reservation.allowed()) {
            String code = reservation.reason() == null ? "quota_exceeded" : reservation.reason();
            Map<String, Object> body = new LinkedHashMap<>();
            body.put("code", code);
            body.put("message", "token_budget_exceeded".equals(code)
                    ? quotaService.costLimitMessage() : quotaService.limitMessage(kind));
            body.put("kind", kind.value());
            body.put("used", reservation.used());
            body.put("limit", reservation.limit());
            body.put("resetAt", resetAt);
            body.put("idemKey", reservation.idemKey());
            return ResponseEntity.status(HttpStatus.TOO_MANY_REQUESTS).body(body);
        }

        return ResponseEntity.ok(new QuotaReserveResponse(true, reservation.used(), reservation.limit(),
                reservation.remaining(), resetAt, reservation.idemKey(), reservation.replayed()));
    }

    @PostMapping("/quota/commit")
    public Map<String, Object> commitQuota(@RequestBody QuotaCommitRequest request) {
        if (request.userId() == null || request.idemKey() == null || request.idemKey().isBlank()) {
            throw new IllegalArgumentException("userId / idemKey 必填");
        }
        QuotaKind kind = QuotaKind.from(request.kind());
        boolean ok = quotaService.commit(request.userId(), kind, request.idemKey(),
                request.tokensIn() == null ? 0 : request.tokensIn(),
                request.tokensOut() == null ? 0 : request.tokensOut(),
                request.requestId());
        return Map.of("ok", ok);
    }

    @PostMapping("/quota/release")
    public Map<String, Object> releaseQuota(@RequestBody QuotaReleaseRequest request) {
        if (request.idemKey() == null || request.idemKey().isBlank()) {
            throw new IllegalArgumentException("idemKey 必填");
        }
        boolean ok = quotaService.release(request.idemKey(), request.reason());
        return Map.of("ok", ok);
    }

    /**
     * 配额只读查询：供运营看板与排障使用。
     */
    @GetMapping("/quota")
    public QuotaResponse quota(@RequestParam Long userId) {
        return quotaService.current(userId);
    }

    /**
     * AI 工具 search_repos：关键字与硬条件检索。
     */
    @GetMapping("/repos/search")
    public List<RepoResponse> searchRepos(
            @RequestParam(required = false) String q,
            @RequestParam(required = false) String language,
            @RequestParam(required = false) String category,
            @RequestParam(required = false) String license,
            @RequestParam(required = false) String platform,
            @RequestParam(required = false) String poolType,
            @RequestParam(required = false) String track,
            @RequestParam(required = false) Boolean inCatalog,
            @RequestParam(required = false) String difficulty,
            @RequestParam(required = false) String deployMode,
            @RequestParam(required = false) String skillKind,
            @RequestParam(required = false) Boolean hasDockerCompose,
            @RequestParam(required = false) Integer minLearnScore,
            @RequestParam(required = false) Integer maxStars,
            @RequestParam(required = false) Integer minStars,
            @RequestParam(defaultValue = "stars") String sort,
            @RequestParam(defaultValue = "10") int limit) {
        return repoService.searchForAi(q, language, category, license, platform,
                new CatalogFilter(poolType, track, difficulty, deployMode, skillKind, hasDockerCompose,
                        minLearnScore, minStars, maxStars), inCatalog, sort, limit);
    }

    /**
     * AI 工具联网补充检索：由 backend 统一持有 GitHub Token 与限流。
     */
    @PostMapping("/repos/search-github")
    public List<GithubSearchItem> searchGithub(@RequestBody GithubSearchRequest request) {
        int limit = request.limit() == null ? 6 : request.limit();
        return repoService.searchGithub(request.query(), limit);
    }

    /**
     * 语义匹配：按 fullName 批量取仓库元信息（Qdrant 召回结果补全）。
     */
    @PostMapping("/repos/batch")
    public List<RepoResponse> batchRepos(@RequestBody RepoBatchRequest request) {
        return documentService.batch(request.fullNames());
    }

    /**
     * 索引 worker：按 id 游标分页取待索引仓库。
     */
    @GetMapping("/index/repos")
    public IndexRepoPage indexRepos(
            @RequestParam(required = false) Long cursor,
            @RequestParam(required = false) String poolType,
            @RequestParam(required = false) String track,
            @RequestParam(required = false) Boolean inCatalog,
            @RequestParam(required = false) Integer targetCatalogVersion,
            @RequestParam(defaultValue = "100") int limit) {
        return documentService.listIndexRepos(cursor, limit, poolType, track, inCatalog, targetCatalogVersion);
    }

    /**
     * 索引 worker：上报 README 文档与 sha。
     */
    @PostMapping("/repo-documents")
    public Map<String, Object> upsertDocument(@RequestBody RepoDocumentUpsertRequest request) {
        return Map.of("id", documentService.upsert(request));
    }

    /**
     * 索引 worker：回写仓库档案摘要（功能/体量/活跃度/部署/许可，≤500 字符）。
     */
    @PostMapping("/repos/{id}/summary")
    public Map<String, Object> updateRepoSummary(@PathVariable Long id,
                                                 @RequestBody RepoSummaryUpdateRequest request) {
        documentService.updateSummary(id, request.summary());
        return Map.of("id", id);
    }

    @PostMapping("/repos/{id}/description-zh")
    public Map<String, Object> updateDescriptionZh(@PathVariable Long id,
                                                    @Valid @RequestBody DescriptionZhRequest request) {
        documentService.updateDescriptionZh(id, request.descriptionZh(), request.sourceHash());
        return Map.of("id", id);
    }

    /**
     * 索引 worker：读取已存 README（摘要回填用，不重新消耗 GitHub 额度）。
     */
    @GetMapping("/repo-documents/{repoId}")
    public RepoReadmeResponse repoReadme(@PathVariable Long repoId) {
        return documentService.getReadme(repoId);
    }

    /**
     * 索引 worker：分页拉取待语言检测 / 翻译失败的 README（存量回填）。
     */
    @GetMapping("/repo-documents/pending")
    public PendingDocPage pendingDocuments(@RequestParam(required = false) Long cursor,
                                           @RequestParam(required = false) Integer targetCatalogVersion,
                                           @RequestParam(defaultValue = "10") int limit) {
        return documentService.listPendingLangDocs(cursor, limit, targetCatalogVersion);
    }

    /**
     * 索引 worker：标记一批仓库完成索引（断点续跑时用于跳过已完成仓库）。
     */
    @PostMapping("/index/mark")
    public Map<String, Object> markIndexed(@RequestBody IndexMarkRequest request) {
        documentService.markIndexed(request.repoIds());
        return Map.of("ok", true);
    }

    /**
     * 语义匹配：读取想法（llm-service 侧确认归属）。
     */
    @GetMapping("/ideas/{id}")
    public IdeaResponse idea(@PathVariable Long id,
                             @RequestParam(required = false) Long userId) {
        return ideaService.get(id, userId);
    }

    /**
     * 语义匹配：落库结构化后的想法。
     */
    @PostMapping("/ideas")
    public Map<String, Object> createIdea(@RequestBody IdeaCreateRequest request) {
        return Map.of("id", ideaService.create(request).id());
    }

    /**
     * 语义匹配：模型重新结构化后回写条件。
     */
    @PatchMapping("/ideas/{id}")
    public IdeaResponse updateIdea(@PathVariable Long id, @RequestBody IdeaUpdateRequest request) {
        return ideaService.update(id, null, request);
    }

    /**
     * AI 工具 get_rank：榜单。
     */
    @GetMapping("/repos/rank")
    public List<RepoResponse> rankRepos(
            @RequestParam(required = false) String poolType,
            @RequestParam(required = false) String track,
            @RequestParam(required = false) Boolean inCatalog,
            @RequestParam(required = false) String topic,
            @RequestParam(defaultValue = "total") String type,
            @RequestParam(required = false) String language,
            @RequestParam(defaultValue = "10") int limit) {
        return rankService.rank(type, language, topic, limit, poolType, track, inCatalog);
    }

    /**
     * AI 工具 get_repo：按 fullName 取详情。
     */
    @GetMapping("/repos/{*fullName}")
    public RepoResponse repo(@PathVariable String fullName) {
        return repoService.getRepo(fullName);
    }

    @PostMapping("/conversations")
    public Map<String, Object> createConversation(@RequestBody ConversationCreateRequest request) {
        Long id = conversationService.create(request);
        return Map.of("id", id);
    }

    /**
     * 扣费前的会话归属校验：不存在或不属于该用户时返回 404，避免白扣额度。
     */
    @GetMapping("/conversations/{id}")
    public Map<String, Object> conversation(@PathVariable Long id,
                                            @RequestParam Long userId) {
        conversationService.exists(userId, id);
        return Map.of("id", id, "userId", userId);
    }

    @PostMapping("/messages")
    public Map<String, Object> createMessage(@RequestBody MessageCreateRequest request) {
        Long id = conversationService.append(request);
        return Map.of("id", id);
    }

    /**
     * 深度对比：llm-service 生成结果后在此落库。
     */
    @PostMapping("/comparisons")
    public Map<String, Object> createComparison(@RequestBody ComparisonSaveRequest request) {
        return Map.of("id", comparisonService.create(request));
    }

    /**
     * 成本看板：llm-service 在请求结束时上报 token、延迟与结果。
     */
    @PostMapping("/ai-metrics")
    public Map<String, Object> recordAiMetric(@RequestBody AiMetricRequest request) {
        opsMetricsService.record(request.kind(), request.status(), request.tokensIn(),
                request.tokensOut(), request.latencyMs(), request.cached());
        return Map.of("ok", true);
    }

    /**
     * Nginx auth_request 子请求：校验会话并回传 X-User-Id，供 llm-service 使用。
     */
    @GetMapping("/auth/session")
    public ResponseEntity<Map<String, Object>> session() {
        Authentication authentication = SecurityContextHolder.getContext().getAuthentication();
        if (authentication == null
                || !authentication.isAuthenticated()
                || authentication instanceof AnonymousAuthenticationToken
                || !(authentication.getPrincipal() instanceof BusinessPrincipal principal)) {
            return ResponseEntity.status(HttpStatus.UNAUTHORIZED)
                    .body(Map.of("code", "unauthorized"));
        }
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("userId", principal.getUserId());
        body.put("nickname", principal.getNickname());
        return ResponseEntity.ok()
                .header("X-User-Id", String.valueOf(principal.getUserId()))
                .header(HttpHeaders.CACHE_CONTROL, "no-store")
                .body(body);
    }
}
