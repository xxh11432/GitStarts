package com.githubstars.dto;

public record GithubSearchRequest(
        String query,
        Integer limit) {
}
