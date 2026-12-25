package com.githubstars.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import java.time.LocalDateTime;

@TableName("catalog_batches")
public record CatalogBatch(Long id, Integer catalogVersion, String status, String qdrantColl, Integer totalRepos,
                           Integer learnableCount, Integer skillCount, Integer trendingCount, String reportJson,
                           LocalDateTime startedAt, LocalDateTime cutoverAt, LocalDateTime rolledBackAt, String notes) {}
