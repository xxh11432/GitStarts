package com.githubstars.service;

import com.baomidou.mybatisplus.core.MybatisConfiguration;
import com.baomidou.mybatisplus.core.conditions.Wrapper;
import com.baomidou.mybatisplus.core.metadata.TableInfoHelper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.githubstars.config.CatalogProperties;
import com.githubstars.entity.Repository;
import com.githubstars.mapper.RepositoryMapper;
import org.apache.ibatis.builder.MapperBuilderAssistant;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;
import org.mockito.ArgumentCaptor;

import java.util.List;
import java.util.Locale;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.Mockito.*;

class RepoPaginationTest {
    @BeforeAll static void metadata() {
        TableInfoHelper.initTableInfo(new MapperBuilderAssistant(new MybatisConfiguration(), "test"), Repository.class);
    }

    @ParameterizedTest
    @CsvSource({"stars,stars", "forks,forks", "pushedAt,pushed_at", "pushed,pushed_at",
            "created,created_at", "active,heat_score", "heat,heat_score", "unknown,stars", ",stars"})
    void ordersByColumnThenPrimaryKey(String sort, String column) {
        for (String order : List.of("asc", "desc")) {
            var mapper = mock(RepositoryMapper.class);
            var catalog = new CatalogProperties(false, "v1", 1, "v1", false, "repo_chunks");
            var service = new RepoService(mapper, null, catalog, mock(RepoAssembler.class),
                    null, null, null, null, null);
            when(mapper.selectPage(any(), any())).thenReturn(new Page<Repository>());
            service.listRepos(null, null, null, null, null, null, sort, order, 1, 5);
            ArgumentCaptor<Wrapper<Repository>> query = ArgumentCaptor.captor();
            verify(mapper).selectPage(any(), query.capture());
            String direction = order.toUpperCase(Locale.ROOT);
            assertEquals("ORDER BY " + column + " " + direction + ",id " + direction,
                    query.getValue().getSqlSegment().trim().replace(", ", ","));
        }
    }
}
