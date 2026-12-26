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

import java.time.Duration;
import java.time.LocalDate;

class RankServiceTest {
    private final RepositoryMapper mapper = mock(RepositoryMapper.class);
    private final CacheService cache = mock(CacheService.class);
    private final CatalogProperties catalog = new CatalogProperties(true, "v2", 2, "v2", true, "repo_chunks_v2");
    private final RepoAssembler assembler = new RepoAssembler(new ObjectMapper());

    @BeforeAll static void metadata() {
        TableInfoHelper.initTableInfo(new MapperBuilderAssistant(new MybatisConfiguration(), "test"), Repository.class);
    }

    private final RankService ranks = new RankService(mapper, assembler, cache, new Categorizer(), catalog);

    @ParameterizedTest
    @CsvSource({"weekly,7,20", "monthly,30,20", "trending_weekly,7,20", "trending_monthly,30,30"})
    void deltasAndDeterministicTies(String type, int days, int limit) {
        ranks.rank(type, null, null, 0, null, null, null);
        ArgumentCaptor<Wrapper<Repository>> query = ArgumentCaptor.captor();
        verify(mapper).selectList(query.capture());
        String sql = query.getValue().getSqlSegment().replace(", ", ",");
        assertThat(sql).contains("in_catalog", "ORDER BY star_delta_" + days + "d DESC",
                "velocity_score DESC,stars DESC,id DESC LIMIT " + limit);
        if (type.startsWith("trending")) {
            assertThat(sql).contains("pool_type", "OR is_hot_featured").doesNotContain("heat_score");
        } else assertThat(sql).contains("heat_score");
    }

    @Test void hotBoardShowsSourceForTheRequestedWindow() {
        var repo = new Repository();
        repo.setId(42L);
        repo.setPoolType("frontier");
        repo.setLastSnapshotDate(LocalDate.now());
        repo.setDeltaSource("estimated");
        when(mapper.selectList(any())).thenReturn(List.of(repo));
        when(mapper.measuredFrontierIds(7)).thenReturn(List.of(42L));
        assertThat(ranks.rank("trending_monthly", null, null, 30, null, null, null).get(0).deltaSource())
                .isEqualTo("estimated");
        assertThat(ranks.rank("trending_weekly", null, null, 20, null, null, null).get(0).deltaSource())
                .isEqualTo("snapshot");
    }

    @Test void legacyFallbackBeforeFirstSnapshot() {
        var legacy = new RankService(mapper, assembler, cache, new Categorizer(),
                new CatalogProperties(false, "v1", 1, "v1", false, "repo_chunks"));
        legacy.rank("weekly", null, null, 12, null, null, null);
        when(mapper.snapshotDate(false)).thenReturn(LocalDate.now());
        legacy.rank("weekly", null, null, 12, null, null, null);
        ArgumentCaptor<Wrapper<Repository>> query = ArgumentCaptor.captor();
        verify(mapper, times(2)).selectList(query.capture());
        assertThat(query.getAllValues().get(0).getSqlSegment()).contains("pushed_at", "stars DESC")
                .doesNotContain("in_catalog");
        assertThat(query.getValue().getSqlSegment()).contains("star_delta_7d DESC");
    }

    @Test void filteringShadowRowsKeepsV1RankingsAcrossAllVisiblePools() {
        var live = new RankService(mapper, assembler, cache, new Categorizer(),
                new CatalogProperties(true, "v1", 1, "v1", false, "repo_chunks"));
        live.rank("total", null, null, 20, null, null, null);
        live.rank("weekly", null, null, 20, null, null, null);
        ArgumentCaptor<Wrapper<Repository>> query = ArgumentCaptor.captor();
        verify(mapper, times(2)).selectList(query.capture());
        assertThat(query.getAllValues().get(0).getSqlSegment()).contains("in_catalog").doesNotContain("pool_type");
        assertThat(query.getValue().getSqlSegment()).contains("in_catalog", "pushed_at", "stars DESC");
    }

    @ParameterizedTest
    @CsvSource({"frontier,0,30", "frontier,100,100", "frontier_growth,20,20", "frontier_growth,0,30"})
    void frontierRanksOnlyActiveMembers(String type, int limit, int expected) {
        ranks.rank(type, null, null, limit, null, null, false);
        ArgumentCaptor<com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper<Repository>> query =
                ArgumentCaptor.captor();
        verify(mapper).selectList(query.capture());
        String order = type.equals("frontier")
                ? "stars DESC,star_delta_7d DESC,pushed_at DESC"
                : "velocity_score DESC,star_delta_7d DESC,stars DESC";
        assertThat(query.getValue().getSqlSegment().replace(", ", ","))
                .contains("in_catalog =", "pool_type =").endsWith("ORDER BY " + order + ",id DESC LIMIT " + expected);
        assertThat(query.getValue().getParamNameValuePairs().values()).containsExactlyInAnyOrder(true, "frontier");
    }

    @Test void overviewComputesAllSevenSectionsAndCachesOnce() {
        when(cache.catalogKey("rank:overview")).thenReturn("rank:overview");
        when(mapper.snapshotDate(true)).thenReturn(LocalDate.now());
        when(mapper.deltaMode(true)).thenReturn("estimated");
        when(mapper.selectList(any())).thenReturn(List.of(new Repository()));
        var overview = ranks.overview();
        assertThat(overview.catalogVersion()).isEqualTo(2);
        assertThat(overview.deltaMode()).isEqualTo("estimated");
        assertThat(overview.learnAgent()).hasSize(1);
        assertThat(overview.hotSkills()).hasSize(1);
        ArgumentCaptor<Wrapper<Repository>> query = ArgumentCaptor.captor();
        verify(mapper, times(7)).selectList(query.capture());
        var sql = query.getAllValues().stream().map(Wrapper::getSqlSegment).toList();
        assertThat(sql.subList(0, 3)).allSatisfy(s -> assertThat(s)
                .contains("JSON_CONTAINS(tracks", "learn_score DESC", "velocity_score DESC", "LIMIT 6"));
        assertThat(sql.get(3)).contains("pool_type", "velocity_score DESC");
        assertThat(sql.subList(3, 6)).allSatisfy(s -> assertThat(s).endsWith("LIMIT 10"));
        assertThat(overview.frontier()).hasSize(1);
        assertThat(sql.get(6)).contains("pool_type", "stars DESC").endsWith("LIMIT 6");
        verify(cache).set("rank:overview", overview, Duration.ofMinutes(10));
    }
}
