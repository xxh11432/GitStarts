package com.githubstars.entity;

import com.baomidou.mybatisplus.annotation.TableName;

/** 专题与即时聚合的难度分布。 */
@TableName("interview_banks")
public record InterviewBank(String id, String name, String category, String tags, String tabGroup,
                            String iconKey, String colorKey, String description, int sortOrder,
                            int questionCount, int easyCount, int mediumCount, int hardCount) {}
