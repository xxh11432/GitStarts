package com.githubstars.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import java.time.LocalDateTime;

@JsonInclude(JsonInclude.Include.ALWAYS)
public record SkillBookmark(String fullName, Long repoId, LocalDateTime savedAt) {}
