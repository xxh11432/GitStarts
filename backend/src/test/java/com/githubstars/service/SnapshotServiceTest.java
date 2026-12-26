package com.githubstars.service;

import com.baomidou.mybatisplus.core.MybatisConfiguration;
import com.baomidou.mybatisplus.core.metadata.TableInfoHelper;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.githubstars.collector.GithubClient;
import com.githubstars.entity.Repository;
import com.githubstars.entity.RepoStarSnapshot;
import org.springframework.transaction.support.TransactionTemplate;
import org.springframework.transaction.TransactionStatus;
import java.util.List;
import java.util.function.Consumer;
import com.githubstars.mapper.RepoStarSnapshotMapper;
import com.githubstars.mapper.RepositoryMapper;
import org.apache.ibatis.builder.MapperBuilderAssistant;
import org.junit.jupiter.api.Test;

import java.time.LocalDate;
import java.time.ZoneId;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class SnapshotServiceTest {
    private final LocalDate today = LocalDate.of(2026, 12, 25);

    @Test void exactDeltasAndVelocity() {
        var delta = SnapshotService.calculate(100, 91, 1, today.minusYears(1), today);
        assertEquals(9, delta.week());
        assertEquals(99, delta.month());
        assertEquals("snapshot", delta.source());
        assertEquals(130, delta.velocity());
        assertEquals(0, SnapshotService.calculate(100, 101, null, null, today).velocity());
    }

    @Test void estimateOnlyTheWeekUpToDayNinety() {
        var estimate = SnapshotService.calculate(900, null, null, today.minusDays(90), today);
        assertEquals("estimated", estimate.source());
        assertEquals(70, estimate.week());
        assertNull(estimate.month());
        assertEquals(700, SnapshotService.calculate(100, null, null, today, today).week());
        var pending = SnapshotService.calculate(900, null, null, today.minusDays(91), today);
        assertEquals("pending", pending.source());
        assertNull(pending.week());
        assertNull(pending.month());
    }

    @Test void frontierUsesBothWindowsUntilEachBaselineArrives() {
        var created = today.minusDays(500);
        var cold = SnapshotService.calculate(50000, null, null, created, today, "frontier");
        assertEquals(new SnapshotService.Delta(700, 3000, "estimated", 304), cold);
        var partial = SnapshotService.calculate(50000, 50010, null, created, today, "frontier");
        assertEquals(-10, partial.week());
        assertEquals(3000, partial.month());
        assertEquals("estimated", partial.source());
        var monthOnly = SnapshotService.calculate(50000, null, 48000, created, today, "frontier");
        assertEquals(700, monthOnly.week());
        assertEquals(2000, monthOnly.month());
        assertEquals("estimated", monthOnly.source());
        var measured = SnapshotService.calculate(50000, 49990, 49000, created, today, "frontier");
        assertEquals(10, measured.week());
        assertEquals(1000, measured.month());
        assertEquals("snapshot", measured.source());
        assertEquals("pending", SnapshotService.calculate(50000, null, null,
                LocalDate.of(2024, 12, 31), today, "frontier").source());
    }

    @Test void captureWritesOnlyCompleteGraphqlAliasesAndUsesExactDates() throws Exception {
        TableInfoHelper.initTableInfo(new MapperBuilderAssistant(new MybatisConfiguration(), "test"), Repository.class);
        var repositories = mock(RepositoryMapper.class);
        var snapshots = mock(RepoStarSnapshotMapper.class);
        var github = mock(GithubClient.class);
        var transaction = mock(TransactionTemplate.class);
        doAnswer(call -> {
            Consumer<TransactionStatus> callback = call.getArgument(0);
            callback.accept(mock(TransactionStatus.class));
            return null;
        }).when(transaction).executeWithoutResult(any());
        var date = LocalDate.now(ZoneId.of("Asia/Shanghai"));
        var first = new Repository();
        first.setId(81L);
        var second = new Repository();
        second.setId(82L);
        var batch = List.of(first, second);
        when(repositories.selectList(any())).thenReturn(batch, List.of());
        when(github.repositoryBatch(eq(batch), anyString())).thenReturn(new ObjectMapper().readTree("""
                {"r0":{"stargazerCount":123,"forkCount":5,"issues":{"totalCount":7},"isArchived":false},
                 "r1":null}
                """));
        when(snapshots.history(List.of(81L, 82L), date.minusDays(7), date.minusDays(30))).thenReturn(List.of(
                new RepoStarSnapshot(81, date.minusDays(7), 117, 0, 0),
                new RepoStarSnapshot(81, date.minusDays(30), 94, 0, 0)));
        new SnapshotService(repositories, snapshots, github, transaction).capture();
        verify(snapshots).upsert(new RepoStarSnapshot(81, date, 123, 5, 7));
        verify(snapshots, times(1)).upsert(any());
        verify(repositories).update(isNull(), argThat(wrapper -> {
            var patch = (com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper<Repository>) wrapper;
            return patch.getSqlSet().contains("star_delta_7d")
                    && patch.getParamNameValuePairs().values().containsAll(List.of(6, 29, "snapshot"));
        }));
    }

    @Test void prunesInBatchesOnlyBeforeCutoff() {
        TableInfoHelper.initTableInfo(new MapperBuilderAssistant(new MybatisConfiguration(), "test"), Repository.class);
        var snapshots = mock(RepoStarSnapshotMapper.class);
        var cutoff = LocalDate.now(ZoneId.of("Asia/Shanghai")).minusDays(45);
        when(snapshots.prune(cutoff)).thenReturn(500, 10);
        new SnapshotService(mock(RepositoryMapper.class), snapshots, null, null).capture();
        verify(snapshots, times(2)).prune(cutoff);
    }
}
