package com.githubstars.service;

import com.baomidou.mybatisplus.core.MybatisConfiguration;
import com.baomidou.mybatisplus.core.conditions.Wrapper;
import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.baomidou.mybatisplus.core.metadata.TableInfoHelper;
import com.baomidou.mybatisplus.extension.plugins.pagination.Page;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.githubstars.collector.GithubClient;
import com.githubstars.config.CatalogProperties;
import com.githubstars.controller.InternalController;
import com.githubstars.entity.Repository;
import com.githubstars.exception.GlobalExceptionHandler;
import com.githubstars.mapper.RepositoryMapper;
import com.githubstars.security.InternalTokenFilter;
import org.apache.ibatis.builder.MapperBuilderAssistant;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.test.web.servlet.setup.MockMvcBuilders;

import java.util.List;
import java.util.Map;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.Mockito.*;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.post;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.status;

class DescriptionZhTest {
    private final RepositoryMapper mapper = mock(RepositoryMapper.class);
    private final CatalogProperties catalog = new CatalogProperties(true, "v2", 2, "v2", true, "repo_chunks_v2");
    private final ObjectMapper json = new ObjectMapper();
    private final RepoAssembler assembler = new RepoAssembler(json);

    @BeforeAll static void metadata() {
        TableInfoHelper.initTableInfo(new MapperBuilderAssistant(new MybatisConfiguration(), "test"), Repository.class);
    }

    @Test void endpointRequiresTokenAndValidatesBeforeWriting() throws Exception {
        var documents = mock(DocumentService.class);
        var controller = new InternalController(null, null, null, null, documents, null, null, null);
        var mvc = MockMvcBuilders.standaloneSetup(controller).setControllerAdvice(new GlobalExceptionHandler())
                .addFilters(new InternalTokenFilter("test-token", json)).build();
        String path = "/internal/repos/7/description-zh";
        var request = post(path).servletPath(path).contentType("application/json");
        mvc.perform(request.content("{}")).andExpect(status().isUnauthorized());
        request.header(InternalTokenFilter.HEADER, "test-token");
        for (var invalid : List.of(Map.of("descriptionZh", "  "), Map.of("descriptionZh", "文".repeat(1001)),
                Map.of("descriptionZh", "中文", "sourceHash", "a".repeat(65)))) {
            mvc.perform(request.content(json.writeValueAsBytes(invalid))).andExpect(status().isBadRequest());
        }
        verifyNoInteractions(documents);
        mvc.perform(request.content(json.writeValueAsBytes(Map.of("descriptionZh", "中文"))))
                .andExpect(status().isOk());
        verify(documents).updateDescriptionZh(7L, "中文", null);
    }

    @Test void rejectsStaleTranslationsAndWritesOnlyTranslationColumns() {
        var documents = new DocumentService(null, mapper, assembler, catalog);
        var repo = new Repository();
        repo.setDescription(" abc  ");
        when(mapper.selectById(7L)).thenReturn(repo);
        assertThatThrownBy(() -> documents.updateDescriptionZh(7L, "中文", "wrong"))
                .isInstanceOf(IllegalArgumentException.class);
        when(mapper.update(isNull(), any())).thenReturn(1);
        documents.updateDescriptionZh(7L, "中文", null);
        ArgumentCaptor<LambdaUpdateWrapper<Repository>> query = ArgumentCaptor.captor();
        verify(mapper).update(isNull(), query.capture());
        assertThat(query.getValue().getSqlSet()).contains("description_zh=", "description_zh_hash=", "description_zh_at=")
                .doesNotContain("description=");
        assertThat(query.getValue().getSqlSegment()).contains("BINARY description");
        assertThat(query.getValue().getParamNameValuePairs()).containsValue("中文")
                .containsValue("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    }

    @Test void syncClearsChangedSourceAndCopiesChinese() {
        var old = new Repository();
        old.setId(1L);
        old.setDescription("CLI");
        old.setDescriptionZhHash(Descriptions.hash("CLI"));
        var next = new Repository();
        next.setDescription(" CLI ");
        assertThat(Descriptions.syncUpdate(old, next).getSqlSet()).isNullOrEmpty();
        next.setDescription("API");
        assertThat(Descriptions.syncUpdate(old, next).getSqlSet()).contains("description_zh_hash=", "description_zh=");
        next.setDescription("  中文简介" + "文".repeat(1000));
        Descriptions.copyChinese(next);
        assertThat(next.getDescriptionZh()).hasSize(1000);
        assertThat(next.getDescriptionZhHash()).isEqualTo(Descriptions.hash(next.getDescription()));
        assertThat(next.getDescriptionZhAt()).isNotNull();
        assertThat(Descriptions.syncUpdate(old, next).getSqlSet()).isNullOrEmpty();
    }

    @Test void incrementalSyncUsesTheNewGithubSourceWithoutReplayingAnOldTranslation() {
        var github = mock(GithubClient.class);
        var service = new SyncService(github, mapper, null, null, null, null, null, null);
        var repo = new Repository();
        repo.setId(7L);
        repo.setOwner("owner");
        repo.setName("repo");
        repo.setStars(1);
        repo.setForks(0);
        repo.setWatchers(0);
        repo.setOpenIssues(0);
        repo.setDescription("Old");
        repo.setDescriptionZh("旧简介");
        when(github.getRepository("owner", "repo")).thenReturn(json.createObjectNode().put("description", "新简介"));
        assertThat(service.updateRepoStats(repo)).isTrue();
        ArgumentCaptor<Repository> patch = ArgumentCaptor.captor();
        verify(mapper).update(patch.capture(), any());
        assertThat(patch.getValue().getDescription()).isEqualTo("新简介");
        assertThat(patch.getValue().getDescriptionZh()).isEqualTo("新简介");
        assertThat(patch.getValue().getDescriptionZhHash()).isEqualTo(Descriptions.hash("新简介"));
    }

    @Test void publicDtoAndBothKeywordPathsIncludeChinese() {
        var repo = new Repository();
        repo.setId(7L);
        repo.setDescription("A CLI");
        repo.setDescriptionZh("命令行工具");
        var dto = json.valueToTree(assembler.toResponse(repo));
        assertThat(dto.path("description").asText()).isEqualTo("A CLI");
        assertThat(dto.path("descriptionZh").asText()).isEqualTo("命令行工具");
        var bm25 = new RepoBm25Index(mapper, catalog, assembler);
        when(mapper.selectList(any())).thenReturn(List.of(repo));
        assertThat(bm25.search("命令行", null, null, null, null, CatalogFilter.of(null, null), true, 10))
                .containsExactly(7L);
        var service = new RepoService(mapper, null, catalog, assembler, null, null, null, null, bm25);
        when(mapper.selectPage(any(), any())).thenReturn(new Page<Repository>());
        service.listRepos("命令行", null, null, null, null, null, "stars", "desc", 1, 5);
        ArgumentCaptor<Wrapper<Repository>> query = ArgumentCaptor.captor();
        verify(mapper).selectPage(any(), query.capture());
        assertThat(query.getValue().getSqlSegment()).contains("description LIKE", "OR description_zh LIKE");
    }
}
