package com.githubstars.service;

import com.baomidou.mybatisplus.core.MybatisConfiguration;
import com.baomidou.mybatisplus.core.conditions.Wrapper;
import com.baomidou.mybatisplus.core.metadata.TableInfoHelper;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.githubstars.config.CatalogProperties;
import com.githubstars.entity.Repository;
import com.githubstars.mapper.RepositoryMapper;
import org.apache.ibatis.builder.MapperBuilderAssistant;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.*;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.githubstars.entity.RepoDocument;
import com.githubstars.mapper.RepoDocumentMapper;
import com.githubstars.mapper.TagMapper;
import com.githubstars.dto.FacetItem;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.ValueOperations;

import java.time.Duration;
import java.util.Map;

class CatalogIntegrationTest {
    private final RepositoryMapper mapper = mock(RepositoryMapper.class);
    private final CacheService cache = mock(CacheService.class);
    private final CatalogProperties catalog = new CatalogProperties(true, "v2", 2, "v2", true, "repo_chunks_v2");
    private final RepoAssembler assembler = new RepoAssembler(new ObjectMapper());

    @BeforeAll static void metadata() {
        TableInfoHelper.initTableInfo(new MapperBuilderAssistant(new MybatisConfiguration(), "test"), Repository.class);
        TableInfoHelper.initTableInfo(new MapperBuilderAssistant(new MybatisConfiguration(), "test"), RepoDocument.class);
    }

    @Test void metaCountsEachAliasOncePerRepositoryAndOmitsNoise() {
        var tags = mock(TagMapper.class);
        when(tags.selectTopicArrays(true)).thenReturn(List.of("[\"agent\",\"ai-agent\",\"awesome\"]",
                "[\"agents\",\"open-source\",\"github\"]"));
        when(mapper.countByLanguage(true)).thenReturn(List.of(Map.of("name", "C++", "cnt", 2L)));
        when(mapper.countByPoolType(true)).thenReturn(List.of(Map.of("name", "frontier", "cnt", 100L)));
        var meta = new MetaService(mapper, tags, new Categorizer(), cache, catalog, assembler).meta();
        assertThat(meta.pools()).containsExactly(new FacetItem("前沿高星", "frontier", 100));
        assertThat(meta.topics()).containsExactly(new FacetItem("ai-agents", "ai-agents", 2));
        assertThat(meta.languages()).containsExactly(new FacetItem("C++", "cpp", 2));
        verify(mapper).countByCategory(true);
        verify(mapper).countByPlatform(true);
        verify(mapper).countByPoolType(true);
        verify(mapper).countByTrack(true);
    }

    @Test void shadowIndexPagePreservesAllFieldsAndExplicitVisibility() {
        var repo = new Repository();
        repo.setId(89L);
        repo.setPoolType("learnable");
        repo.setTrack("agent");
        repo.setTracks("[\"agent\",\"backend\"]");
        repo.setHasDockerCompose(true);
        repo.setInCatalog(false);
        repo.setStarDelta7d(99);
        repo.setSizeKb(512);
        repo.setTopics("[\"boilerplate\"]");
        repo.setDeltaSource("snapshot");
        when(mapper.selectList(any())).thenReturn(List.of(repo));
        var documents = new DocumentService(mock(RepoDocumentMapper.class), mapper, assembler, catalog);
        var page = documents.listIndexRepos(0L, 100, "learnable", "backend", false, null);
        assertThat(page.nextCursor()).isEqualTo(89L);
        var item = page.items().get(0);
        assertThat(item.inCatalog()).isFalse();
        assertThat(item.tracks()).containsExactly("agent", "backend");
        assertThat(item.hasDockerCompose()).isTrue();
        assertThat(item.starDelta7d()).isEqualTo(99);
        assertThat(item.sizeKb()).isEqualTo(512);
        assertThat(item.topics()).containsExactly("boilerplate");
        ArgumentCaptor<LambdaQueryWrapper<Repository>> query = ArgumentCaptor.captor();
        verify(mapper).selectList(query.capture());
        assertThat(query.getValue().getSqlSegment()).contains("pool_type", "in_catalog", "JSON_CONTAINS(tracks");
        assertThat(query.getValue().getParamNameValuePairs()).containsValue(false);
    }

    @Test void targetVersionOverridesVisibilityBeforePaginationAndPreservesBothPayloads() {
        var docs = mock(RepoDocumentMapper.class);
        var documents = new DocumentService(docs, mapper, assembler, catalog);
        var overlap = new Repository();
        overlap.setId(1L);
        overlap.setInCatalog(true);
        overlap.setCatalogVersion(2);
        var shadow = new Repository();
        shadow.setId(2L);
        shadow.setInCatalog(false);
        shadow.setCatalogVersion(2);
        shadow.setPoolType("skill");
        shadow.setTrack("agent");
        shadow.setTracks("[\"agent\",\"backend\"]");
        shadow.setSkillKind("mcp_server");
        shadow.setDifficulty("beginner");
        shadow.setDeployMode("local-cli");
        shadow.setLearnScore(70);
        shadow.setHasDockerCompose(false);
        shadow.setDescription("A CLI");
        shadow.setDescriptionZh("命令行工具");
        shadow.setDescriptionZhHash(Descriptions.hash("A CLI"));
        var rows = List.of(overlap, shadow);
        when(mapper.selectList(any())).thenReturn(rows);
        when(mapper.selectBatchIds(anyList())).thenReturn(rows);
        var pending = rows.stream().map(repo -> {
            var doc = new RepoDocument();
            doc.setRepoId(repo.getId());
            doc.setContent("README");
            return doc;
        }).toList();
        when(docs.selectList(any())).thenReturn(List.of(), pending);

        var index = documents.listIndexRepos(0L, 2, null, null, true, 2);
        var backfill = documents.listPendingLangDocs(0L, 2, 2);
        assertThat(backfill.nextCursor()).isEqualTo(2L);
        assertThat(backfill.items()).extracting("inCatalog").containsExactly(true, false);
        var json = new ObjectMapper();
        var indexed = json.valueToTree(index.items().get(1));
        var translated = json.valueToTree(backfill.items().get(1));
        for (String field : List.of("poolType", "track", "tracks", "skillKind", "difficulty",
                "deployMode", "learnScore", "hasDockerCompose", "inCatalog", "catalogVersion",
                "description", "descriptionZh", "descriptionZhHash")) {
            assertThat(translated.hasNonNull(field)).as(field).isTrue();
            assertThat(translated.get(field)).as(field).isEqualTo(indexed.get(field));
        }
        ArgumentCaptor<LambdaQueryWrapper<Repository>> indexQuery = ArgumentCaptor.captor();
        verify(mapper).selectList(indexQuery.capture());
        ArgumentCaptor<LambdaQueryWrapper<RepoDocument>> docsQuery = ArgumentCaptor.captor();
        verify(docs, times(2)).selectList(docsQuery.capture());
        for (var query : List.of(indexQuery.getValue(), docsQuery.getValue())) {
            assertThat(query.getSqlSegment()).contains("catalog_version", "LIMIT 2").doesNotContain("in_catalog");
            assertThat(query.getParamNameValuePairs()).containsValue(2);
        }
    }

    @Test void pendingWithoutTargetKeepsConfiguredVisibility() {
        var docs = mock(RepoDocumentMapper.class);
        new DocumentService(docs, mapper, assembler, catalog).listPendingLangDocs(null, 10, null);
        ArgumentCaptor<LambdaQueryWrapper<RepoDocument>> query = ArgumentCaptor.captor();
        verify(docs).selectList(query.capture());
        assertThat(query.getValue().getSqlSegment()).contains("in_catalog=1").doesNotContain("catalog_version");
    }

    @Test void cacheSeparatesVersionsAndRotatesWithoutScanningKeys() {
        var redis = mock(StringRedisTemplate.class);
        ValueOperations<String, String> values = mock(ValueOperations.class);
        when(redis.opsForValue()).thenReturn(values);
        var service = new CacheService(redis, new ObjectMapper(), catalog);
        when(values.get("v2:2:active:generation")).thenReturn(null, "1");
        String first = service.catalogKey("rank:overview");
        service.invalidateCatalog();
        assertThat(service.catalogKey("rank:overview")).isNotEqualTo(first);
        service.set(first, "ok", Duration.ofMinutes(10));
        verify(values).set("v2:2:active:0:rank:overview", "\"ok\"", Duration.ofMinutes(10));
        verify(values).increment("v2:2:active:generation");
    }
}
