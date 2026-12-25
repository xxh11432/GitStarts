package com.githubstars.dto;

import jakarta.validation.constraints.AssertTrue;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record DescriptionZhRequest(@NotBlank String descriptionZh, @Size(max = 64) String sourceHash) {
    // MySQL utf8mb4 and the worker count Unicode code points, including emoji.
    @AssertTrue
    public boolean isWithinLimit() {
        return descriptionZh == null || descriptionZh.codePointCount(0, descriptionZh.length()) <= 1000;
    }
}
