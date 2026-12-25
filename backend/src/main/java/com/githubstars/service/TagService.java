package com.githubstars.service;

import com.baomidou.mybatisplus.core.conditions.query.LambdaQueryWrapper;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.githubstars.entity.RepoTag;
import com.githubstars.entity.Repository;
import com.githubstars.entity.Tag;
import com.githubstars.mapper.RepoTagMapper;
import com.githubstars.mapper.TagMapper;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.List;

@Service
public class TagService {

    private final TagMapper tagMapper;
    private final RepoTagMapper repoTagMapper;
    private final Categorizer categorizer;
    private final ObjectMapper objectMapper;

    public TagService(TagMapper tagMapper, RepoTagMapper repoTagMapper, Categorizer categorizer, ObjectMapper objectMapper) {
        this.tagMapper = tagMapper;
        this.repoTagMapper = repoTagMapper;
        this.categorizer = categorizer;
        this.objectMapper = objectMapper;
    }

    public void syncTags(Repository repo) {
        if (repo.getLanguage() != null && !repo.getLanguage().isBlank()) {
            linkTag(repo, repo.getLanguage(), "language");
        }
        if (repo.getCategory() != null && !repo.getCategory().isBlank()) {
            linkTag(repo, repo.getCategory(), "category");
        }
        for (String topic : parseTopics(repo.getTopics())) {
            linkTag(repo, categorizer.normalizeTopic(topic), "topic");
        }
    }

    private List<String> parseTopics(String topicsJson) {
        if (topicsJson == null || topicsJson.isBlank()) {
            return List.of();
        }
        try {
            JsonNode node = objectMapper.readTree(topicsJson);
            List<String> result = new ArrayList<>();
            if (node.isArray()) {
                for (JsonNode topic : node) {
                    result.add(topic.asText());
                }
            }
            return result;
        } catch (Exception e) {
            return List.of();
        }
    }

    private Tag find(String type, String slug) {
        return tagMapper.selectOne(new LambdaQueryWrapper<Tag>()
                .eq(Tag::getType, type).eq(Tag::getSlug, slug));
    }

    private void linkTag(Repository repo, String name, String type) {
        String slug = "language".equals(type) ? categorizer.slugifyLanguage(name) : categorizer.slugify(name);
        Tag tag = find(type, slug);
        if (tag == null) {
            tag = new Tag();
            tag.setName(name);
            tag.setSlug(slug);
            tag.setType(type);
            try {
                tagMapper.insert(tag);
            } catch (DuplicateKeyException collision) {
                tag = find(type, slug);
                // During migration the old global unique key may block the second type.
                // Keep the canonical topic in repositories.topics, never link the wrong tag.
                if (tag == null) return;
            }
        }
        Long count = repoTagMapper.selectCount(new LambdaQueryWrapper<RepoTag>()
                .eq(RepoTag::getRepoId, repo.getId())
                .eq(RepoTag::getTagId, tag.getId()));
        if (count == null || count == 0) {
            repoTagMapper.insert(new RepoTag(repo.getId(), tag.getId()));
        }
    }
}
