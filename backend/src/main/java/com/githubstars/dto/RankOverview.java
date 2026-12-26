package com.githubstars.dto;

import java.time.LocalDate;
import java.util.List;

public record RankOverview(int catalogVersion, LocalDate snapshotDate, String deltaMode,
                           List<RepoResponse> learnAgent, List<RepoResponse> learnBackend,
                           List<RepoResponse> learnFullstack, List<RepoResponse> hotSkills,
                           List<RepoResponse> trendingWeekly, List<RepoResponse> trendingMonthly,
                           List<RepoResponse> frontier) {}
