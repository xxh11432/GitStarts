package com.githubstars.dto;

import java.time.LocalDate;
import java.util.List;

public record RepoHistory(String fullName, int days, List<Point> points) {
    public record Point(LocalDate date, int stars, int forks, int openIssues) {}
}
