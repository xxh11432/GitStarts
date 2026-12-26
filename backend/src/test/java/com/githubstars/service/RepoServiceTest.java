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
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.mockito.ArgumentCaptor;

import java.util.List;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.*;

import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.githubstars.entity.Favorite;
import com.githubstars.mapper.FavoriteMapper;

class RepoServiceTest {
    private final RepositoryMapper mapper = mock(RepositoryMapper.class);
    private final CacheService cache = mock(CacheService.class);
    private final CatalogProperties catalog = new CatalogProperties(true, "v2", 2, "v2", true, "repo_chunks_v2");
    private final RepoAssembler assembler = new RepoAssembler(new ObjectMapper());

    @BeforeAll static void metadata() {
        TableInfoHelper.initTableInfo(new MapperBuilderAssistant(new MybatisConfiguration(), "test"), Repository.class);
    }

    private final RepoService service = new RepoService(mapper, null, catalog, assembler, new Categorizer(),
            cache, null, null, null);

    @ParameterizedTest
    @CsvSource({"learnScore,learn_score", "velocity,velocity_score", "starDelta7d,star_delta_7d", "starDelta30d,star_delta_30d"})
    void filtersAndStableSort(String sort, String column) {
        when(mapper.selectPage(any(), any())).thenReturn(new Page<Repository>());
        service.listRepos(null, null, null, "agents", null, null, sort, "desc", 3, 20,
                new CatalogFilter("learnable", "agent", "beginner", "docker-compose", "single_skill",
                        true, 60, 80, 30000));
        ArgumentCaptor<Wrapper<Repository>> query = ArgumentCaptor.captor();
        verify(mapper).selectPage(any(), query.capture());
        assertThat(query.getValue().getSqlSegment().replace(", ", ","))
                .contains("in_catalog =", "pool_type =", "track =", "OR JSON_CONTAINS(tracks",
                        "difficulty =", "skill_kind =", "deploy_mode =", "has_docker_compose =",
                        "learn_score >=", "stars >=", "stars <=", "JSON_CONTAINS(topics")
                .endsWith("ORDER BY " + column + " DESC,id DESC");
    }

    @Test void frontierListFiltersActivePool() {
        when(mapper.selectPage(any(), any())).thenReturn(new Page<Repository>());
        service.listRepos(null, null, null, null, null, null, "stars", "desc", 1, 20,
                CatalogFilter.of("frontier", null));
        ArgumentCaptor<com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper<Repository>> query =
                ArgumentCaptor.captor();
        verify(mapper).selectPage(any(), query.capture());
        assertThat(query.getValue().getSqlSegment()).contains("in_catalog =", "pool_type =", "stars DESC");
        assertThat(query.getValue().getParamNameValuePairs().values()).containsExactlyInAnyOrder(true, "frontier");
    }

    @Test void detailAndFavoritesKeepHistoricalRows() throws Exception {
        var repo = new Repository();
        repo.setId(42L);
        repo.setInCatalog(false);
        repo.setTracks("[\"agent\",\"backend\"]");
        repo.setHasDockerCompose(true);
        repo.setIsHotFeatured(true);
        when(mapper.selectOne(any())).thenReturn(repo);
        var detail = service.getRepo("/test/old");
        assertThat(detail.inCatalog()).isFalse();
        assertThat(detail.legacyNote()).isEqualTo("该仓库为早期历史收录，已移出当前主目录");
        assertThat(detail.tracks()).containsExactly("agent", "backend");
        var json = new ObjectMapper().writeValueAsString(detail);
        assertThat(json).contains("\"isHotFeatured\":true", "\"hasDockerCompose\":true");
        assertThat(new ObjectMapper().readValue(json, detail.getClass())).isEqualTo(detail);
        var favorite = new Favorite();
        favorite.setRepoId(42L);
        var favorites = mock(FavoriteMapper.class);
        when(favorites.selectPage(any(), any())).thenReturn(new Page<Favorite>().setRecords(List.of(favorite)));
        when(mapper.selectBatchIds(List.of(42L))).thenReturn(List.of(repo));
        assertThat(new FavoriteService(favorites, mapper, assembler).list(1L, 1, 10).items().get(0).repo())
                .isEqualTo(detail);
        repo.setInCatalog(null);
        assertThat(assembler.toResponse(repo).inCatalog()).isTrue();
    }

    @Test void bm25FiltersBeforeLimitingAndRefreshesOnInvalidation() {
        var doc = new Repository();
        doc.setId(42L);
        doc.setName("local-agent");
        doc.setPoolType("learnable");
        doc.setTracks("[\"backend\",\"agent\"]");
        doc.setHasDockerCompose(true);
        when(mapper.selectList(any())).thenReturn(List.of(doc), List.of());
        var index = new RepoBm25Index(mapper, catalog, assembler);
        var filter = new CatalogFilter("learnable", "agent", null, null, null, true, null, null, null);
        assertThat(index.search("local", null, null, null, null, filter, true, 1)).containsExactly(42L);
        assertThat(index.search("local", null, null, null, null, CatalogFilter.of("skill", null), true, 1)).isEmpty();
        index.invalidate();
        assertThat(index.search("local", null, null, null, null, filter, true, 1)).isEmpty();
    }
}
