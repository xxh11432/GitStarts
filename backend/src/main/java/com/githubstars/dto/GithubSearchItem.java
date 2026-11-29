package com.githubstars.dto;

import java.util.List;

public record GithubSearchItem(
        String fullName,
        String description,
        String language,
        String license,
        int stars,
        String pushedAt,
        List<String> topics,
        String readmeSnippet) {
}
