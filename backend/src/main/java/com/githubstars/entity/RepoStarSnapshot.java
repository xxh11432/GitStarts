package com.githubstars.entity;

import com.baomidou.mybatisplus.annotation.TableName;
import java.time.LocalDate;

@TableName("repo_star_snapshots")
public record RepoStarSnapshot(long repoId, LocalDate snapshotDate, int stars, int forks, int openIssues) {}
