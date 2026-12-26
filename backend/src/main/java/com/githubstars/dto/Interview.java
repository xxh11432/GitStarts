package com.githubstars.dto;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.annotation.JsonProperty;
import java.time.LocalDateTime;
import java.util.List;

public final class Interview {
    private Interview() {}

    public record Bank(String id, String name, String category, List<String> tags, String tabGroup,
                       String iconKey, String colorKey, String description, int sortOrder,
                       int questionCount, int easyCount, int mediumCount, int hardCount) {}

    public record Question(String id, String bankId, int seq, String title, String difficulty,
                           @JsonProperty("isFeatured") boolean isFeatured, String sourceKind,
                           List<String> tags, String quickAnswer, List<String> bullets, String codeSnippet,
                           String followUp, List<String> oralChecklist, String repoFullName) {}

    // 保留 JSON 元素的原始类型，避免 Jackson 将小数或字符串自动转成整数索引。
    public record ProgressRequest(boolean favorite, boolean flagged, String mastery, List<?> checkedPoints) {}

    public record Progress(String questionId, String bankId, boolean favorite, boolean flagged,
                           String mastery, List<Integer> checkedPoints, LocalDateTime updatedAt) {}

    @JsonInclude(JsonInclude.Include.ALWAYS)
    public record Last(String lastBankId, String lastQuestionId, boolean resumeDismissed) {}

    @JsonInclude(JsonInclude.Include.ALWAYS)
    public record State(List<Progress> progress, String lastBankId, String lastQuestionId, boolean resumeDismissed) {}
}
