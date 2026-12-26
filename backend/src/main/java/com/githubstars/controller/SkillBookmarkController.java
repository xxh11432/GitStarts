package com.githubstars.controller;

import com.githubstars.dto.SkillBookmark;
import com.githubstars.security.BusinessPrincipal;
import com.githubstars.service.SkillBookmarkService;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.Map;

@RestController
@RequestMapping("/me/skills/bookmarks")
public class SkillBookmarkController {
    private final SkillBookmarkService bookmarks;

    public SkillBookmarkController(SkillBookmarkService bookmarks) {
        this.bookmarks = bookmarks;
    }

    @GetMapping
    public List<SkillBookmark> list(@AuthenticationPrincipal BusinessPrincipal principal) {
        return bookmarks.list(principal.getUserId());
    }

    @PutMapping("/{owner}/{repo}")
    public SkillBookmark save(@AuthenticationPrincipal BusinessPrincipal principal,
                              @PathVariable String owner, @PathVariable String repo) {
        return bookmarks.save(principal.getUserId(), owner, repo);
    }

    @DeleteMapping("/{owner}/{repo}")
    public Map<String, Boolean> delete(@AuthenticationPrincipal BusinessPrincipal principal,
                                       @PathVariable String owner, @PathVariable String repo) {
        bookmarks.delete(principal.getUserId(), owner, repo);
        return Map.of("ok", true);
    }
}
