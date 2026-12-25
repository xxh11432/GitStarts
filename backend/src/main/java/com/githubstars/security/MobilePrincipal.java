package com.githubstars.security;

import com.githubstars.entity.User;

import java.io.Serial;
import java.security.Principal;

/** Never contains an email address, provider UID, OAuth credential or GitHub login. */
public record MobilePrincipal(Long userId, String nickname, String avatarUrl)
        implements BusinessPrincipal, Principal {
    @Serial private static final long serialVersionUID = 1L;

    public MobilePrincipal(User user) {
        this(user.getId(), user.getNickname(), user.getAvatarUrl());
    }

    @Override public Long getUserId() { return userId; }
    @Override public String getNickname() { return nickname; }
    @Override public String getAvatarUrl() { return avatarUrl; }
    @Override public String getName() { return BusinessPrincipal.sessionName(userId); }
    @Override public String toString() { return "MobilePrincipal"; }
}
