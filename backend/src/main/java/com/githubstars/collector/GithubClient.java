package com.githubstars.collector;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

import java.util.List;
import com.githubstars.entity.Repository;

@Component
public class GithubClient {

    private final RestClient restClient;
    private final ObjectMapper objectMapper;
    private final TokenBucketRateLimiter searchRateLimiter;
    private final TokenBucketRateLimiter restRateLimiter;

    public GithubClient(@Value("${github.api-base}") String apiBase,
                        @Value("${github.token}") String token,
                        ObjectMapper objectMapper,
                        @Qualifier("searchRateLimiter") TokenBucketRateLimiter searchRateLimiter,
                        @Qualifier("restRateLimiter") TokenBucketRateLimiter restRateLimiter) {
        this.objectMapper = objectMapper;
        this.searchRateLimiter = searchRateLimiter;
        this.restRateLimiter = restRateLimiter;

        RestClient.Builder builder = RestClient.builder()
                .baseUrl(apiBase)
                .defaultHeader("Accept", "application/vnd.github+json")
                .defaultHeader("X-GitHub-Api-Version", "2022-11-28")
                .defaultHeader("User-Agent", "github-stars-aggregator");
        if (token != null && !token.isBlank()) {
            builder.defaultHeader("Authorization", "Bearer " + token);
        }
        this.restClient = builder.build();
    }

    public JsonNode searchRepositories(String query, String sort, String order, int page, int perPage) {
        searchRateLimiter.acquire();
        String body = restClient.get()
                .uri(uriBuilder -> uriBuilder.path("/search/repositories")
                        .queryParam("q", query)
                        .queryParam("sort", sort)
                        .queryParam("order", order)
                        .queryParam("page", page)
                        .queryParam("per_page", perPage)
                        .build())
                .retrieve()
                .body(String.class);
        return parse(body);
    }

    /**
     * GitHub GraphQL：用于批量读取 latestRelease（一次 50 个仓库，远低于逐个 REST 调用）。
     */
    public JsonNode repositoryBatch(List<Repository> batch, String fields) {
        if (batch.size() > 50) throw new IllegalArgumentException("At most 50 repositories per query");
        StringBuilder query = new StringBuilder("query {");
        for (int i = 0; i < batch.size(); i++) {
            Repository repo = batch.get(i);
            if (repo.getOwner() == null || repo.getName() == null
                    || !repo.getOwner().matches("[A-Za-z0-9_.-]+") || !repo.getName().matches("[A-Za-z0-9_.-]+")) continue;
            query.append("r").append(i).append(":repository(owner:\"").append(repo.getOwner())
                    .append("\",name:\"").append(repo.getName()).append("\"){").append(fields).append("} ");
        }
        return graphql(query.append("}").toString()).path("data");
    }

    public JsonNode graphql(String query) {
        restRateLimiter.acquire();
        String body = restClient.post()
                .uri("/graphql")
                .contentType(MediaType.APPLICATION_JSON)
                .body(java.util.Map.of("query", query))
                .retrieve()
                .body(String.class);
        JsonNode node = parse(body);
        if (!node.path("data").isObject() && node.has("errors") && node.path("errors").isArray() && node.path("errors").size() > 0) {
            throw new GithubApiException("GitHub GraphQL 返回错误："
                    + node.path("errors").path(0).path("message").asText("unknown"));
        }
        return node;
    }

    public JsonNode getRepository(String owner, String name) {
        restRateLimiter.acquire();
        String body = restClient.get()
                .uri("/repos/{owner}/{repo}", owner, name)
                .retrieve()
                .body(String.class);
        return parse(body);
    }

    /**
     * 读取 README 原文（Markdown）。私有仓库或未配置 README 时返回 null。
     */
    public String getReadme(String owner, String name) {
        restRateLimiter.acquire();
        return restClient.get()
                .uri("/repos/{owner}/{repo}/readme", owner, name)
                .headers(headers -> headers.setAccept(List.of(MediaType.valueOf("application/vnd.github.raw"))))
                .retrieve()
                .body(String.class);
    }

    private JsonNode parse(String body) {
        try {
            return objectMapper.readTree(body);
        } catch (Exception e) {
            throw new GithubApiException("解析 GitHub 响应失败", e);
        }
    }
}
