package com.githubstars.entity;

import com.baomidou.mybatisplus.annotation.TableName;

@TableName("interview_questions")
public record InterviewQuestion(String id, String bankId, int seq, String title, String difficulty,
                                boolean isFeatured, String sourceKind, String tags, String quickAnswer,
                                String bullets, String codeSnippet, String followUp, String oralChecklist,
                                String repoFullName) {}
