package com.githubstars.service;

import com.baomidou.mybatisplus.core.MybatisConfiguration;
import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.baomidou.mybatisplus.core.metadata.TableInfoHelper;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.githubstars.entity.RepoTag;
import com.githubstars.entity.Repository;
import com.githubstars.entity.Tag;
import com.githubstars.mapper.RepoTagMapper;
import com.githubstars.mapper.TagMapper;
import org.apache.ibatis.builder.MapperBuilderAssistant;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.mockito.ArgumentCaptor;
import org.springframework.dao.DuplicateKeyException;

import static org.assertj.core.api.Assertions.assertThat;
import static org.mockito.Mockito.*;

class TagServiceTest {
    private final TagMapper tags = mock(TagMapper.class);
    private final RepoTagMapper links = mock(RepoTagMapper.class);
    private final TagService service = new TagService(tags, links, new Categorizer(), new ObjectMapper());

    @BeforeAll static void metadata() {
        for (Class<?> type : new Class<?>[]{Tag.class, RepoTag.class}) {
            TableInfoHelper.initTableInfo(new MapperBuilderAssistant(new MybatisConfiguration(), "test"), type);
        }
    }

    @Test void languageAndTopicUseSeparateNamespaces() {
        var repo = new Repository();
        repo.setId(1L);
        repo.setLanguage("Java");
        repo.setTopics("[\"java\",\"agents\"]");
        when(tags.insert(any(Tag.class))).thenAnswer(call -> {
            Tag tag = call.getArgument(0);
            tag.setId("language".equals(tag.getType()) ? 10L : 20L);
            return 1;
        });
        service.syncTags(repo);
        ArgumentCaptor<LambdaQueryWrapper<Tag>> lookups = ArgumentCaptor.captor();
        verify(tags, times(3)).selectOne(lookups.capture());
        for (var lookup : lookups.getAllValues()) assertThat(lookup.getSqlSegment()).contains("type =", "slug =");
        assertThat(lookups.getAllValues().get(0).getParamNameValuePairs().values()).contains("language", "java");
        assertThat(lookups.getAllValues().get(1).getParamNameValuePairs().values()).contains("topic", "java");
        assertThat(lookups.getValue().getParamNameValuePairs()).containsValue("ai-agents");
    }

    @Test void legacyGlobalCollisionNeverLinksAnotherType() {
        var repo = new Repository();
        repo.setTopics("[\"java\"]");
        when(tags.insert(any(Tag.class))).thenThrow(new DuplicateKeyException("slug"));
        service.syncTags(repo);
        verify(tags, times(2)).selectOne(any());
        verifyNoInteractions(links);
    }
}
