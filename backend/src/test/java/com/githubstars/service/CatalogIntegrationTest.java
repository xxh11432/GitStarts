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
    }

    @Test void metaCountsEachAliasOncePerRepositoryAndOmitsNoise() {
        var tags = mock(TagMapper.class);
        when(tags.selectTopicArrays(true)).thenReturn(List.of("[\"agent\",\"ai-agent\",\"awesome\"]",
                "[\"agents\",\"open-source\",\"github\"]"));
        when(mapper.countByLanguage(true)).thenReturn(List.of(Map.of("name", "C++", "cnt", 2L)));
        var meta = new MetaService(mapper, tags, new Categorizer(), cache, catalog, assembler).meta();
        assertThat(meta.topics()).containsExactly(new FacetItem("ai-agents", "ai-agents", 2));
        assertThat(meta.languages()).containsExactly(new FacetItem("C++", "cpp", 2));
        verify(mapper).countByCategory(true);
        verify(mapper).countByPlatform(true);
        verify(mapper).countByPoolType(true);
        verify(mapper).countByTrack(true);
    }

    @Test void shadowIndexPagePreservesAllFieldsAndExplicitVisibility() {
        TableInfoHelper.initTableInfo(new MapperBuilderAssistant(new MybatisConfiguration(), "test"), RepoDocument.class);
        var repo = new Repository();
        repo.setId(89L);
        repo.setPoolType("learnable");
        repo.setTrack("agent");
        repo.setTracks("[\"agent\",\"backend\"]");
        repo.setHasDockerCompose(true);
        repo.setInCatalog(false);
        repo.setStarDelta7d(99);
        repo.setDeltaSource("snapshot");
        when(mapper.selectList(any())).thenReturn(List.of(repo));
        var documents = new DocumentService(mock(RepoDocumentMapper.class), mapper, assembler, catalog);
        var page = documents.listIndexRepos(0L, 100, "learnable", "backend", false);
        assertThat(page.nextCursor()).isEqualTo(89L);
        var item = page.items().get(0);
        assertThat(item.inCatalog()).isFalse();
        assertThat(item.tracks()).containsExactly("agent", "backend");
        assertThat(item.hasDockerCompose()).isTrue();
        assertThat(item.starDelta7d()).isEqualTo(99);
        ArgumentCaptor<LambdaQueryWrapper<Repository>> query = ArgumentCaptor.captor();
        verify(mapper).selectList(query.capture());
        assertThat(query.getValue().getSqlSegment()).contains("pool_type", "in_catalog", "JSON_CONTAINS(tracks");
        assertThat(query.getValue().getParamNameValuePairs()).containsValue(false);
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
