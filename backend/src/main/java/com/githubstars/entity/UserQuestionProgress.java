package com.githubstars.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import java.time.LocalDateTime;

@TableName("user_question_progress")
public record UserQuestionProgress(String questionId, String bankId, boolean favorite, boolean flagged,
                                   String mastery, String checkedPoints, LocalDateTime updatedAt) {}
