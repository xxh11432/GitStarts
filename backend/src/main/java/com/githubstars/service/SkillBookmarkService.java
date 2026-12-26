package com.githubstars.service;

import com.githubstars.dto.SkillBookmark;
import com.githubstars.mapper.SkillBookmarkMapper;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.List;
import java.util.regex.Pattern;

@Service
public class SkillBookmarkService {
    private static final Pattern OWNER = Pattern.compile("[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}");
    private static final Pattern REPO = Pattern.compile("[A-Za-z0-9_.-]{1,100}");
    private final SkillBookmarkMapper bookmarks;

    public SkillBookmarkService(SkillBookmarkMapper bookmarks) {
        this.bookmarks = bookmarks;
    }

    public List<SkillBookmark> list(long userId) {
        return bookmarks.list(userId);
    }

    @Transactional
    public SkillBookmark save(long userId, String owner, String repo) {
        String name = fullName(owner, repo);
        bookmarks.save(userId, name);
        return bookmarks.find(userId, name);
    }

    public void delete(long userId, String owner, String repo) {
        bookmarks.delete(userId, fullName(owner, repo));
    }

    private static String fullName(String owner, String repo) {
        if (!OWNER.matcher(owner).matches() || !REPO.matcher(repo).matches()
                || ".".equals(repo) || "..".equals(repo)) {
            throw new IllegalArgumentException("无效的 GitHub 仓库名");
        }
        return owner + "/" + repo;
    }
}
