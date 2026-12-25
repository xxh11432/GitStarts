package com.githubstars.service;

import com.githubstars.entity.User;
import com.githubstars.entity.UserIdentity;
import com.githubstars.exception.IdentityConflictException;
import com.githubstars.mapper.UserIdentityMapper;
import com.githubstars.mapper.UserMapper;
import com.githubstars.security.IdentityKey;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

import java.time.LocalDateTime;
import java.util.List;
import java.util.UUID;

@Service
public class IdentityService {
    private final UserIdentityMapper identities;
    private final UserMapper users;

    public IdentityService(UserIdentityMapper identities, UserMapper users) {
        this.identities = identities;
        this.users = users;
    }

    public Long owner(IdentityKey key) {
        return identities.owner(key.provider(), key.issuer(), key.uid());
    }

    public List<String> providers(Long userId) {
        return identities.providers(userId);
    }

    // Lock on users coordinates with account deletion and serializes competing links for this account.
    @Transactional(isolation = Isolation.READ_COMMITTED)
    public void bind(Long userId, IdentityKey key) {
        if (userId == null || users.lockId(userId) == null) throw new IdentityConflictException();
        Long owner = owner(key);
        if (userId.equals(owner)) return;
        if (owner != null || providers(userId).contains(key.provider())) throw new IdentityConflictException();
        insert(userId, key);
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public User register(IdentityKey key) {
        if (owner(key) != null) throw new IdentityConflictException();
        LocalDateTime now = LocalDateTime.now();
        User user = new User();
        user.setProvider(key.provider());
        // Web OAuth also looks up GitHub accounts by this legacy unique key.
        user.setProviderUid("github".equals(key.provider()) ? key.uid() : UUID.randomUUID().toString());
        user.setNickname("GitStars 用户");
        user.setCreatedAt(now);
        user.setLastLoginAt(now);
        try {
            users.insert(user);
        } catch (DuplicateKeyException race) {
            throw new IdentityConflictException();
        }
        insert(user.getId(), key);
        return user;
    }

    @Transactional(isolation = Isolation.READ_COMMITTED)
    public User loginIfBound(IdentityKey key) {
        Long owner = owner(key);
        if (owner == null) return null;
        if (users.lockId(owner) == null || !owner.equals(owner(key))) throw new IdentityConflictException();
        User user = users.selectById(owner);
        user.setLastLoginAt(LocalDateTime.now());
        users.updateById(user);
        return user;
    }

    private void insert(Long userId, IdentityKey key) {
        UserIdentity row = new UserIdentity();
        row.setUserId(userId);
        row.setProvider(key.provider());
        row.setIssuer(key.issuer());
        row.setProviderUid(key.uid());
        row.setEncryptedUid(key.encryptedUid());
        row.setCreatedAt(LocalDateTime.now());
        row.setVerifiedAt(row.getCreatedAt());
        try {
            identities.insert(row);
        } catch (DuplicateKeyException race) {
            // Do not leak SQL details and roll the entire registration transaction back.
            throw new IdentityConflictException();
        }
    }
}
