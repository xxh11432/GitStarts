package com.githubstars.service;

import com.githubstars.entity.User;
import com.githubstars.entity.UserIdentity;
import com.githubstars.exception.IdentityConflictException;
import com.githubstars.mapper.UserIdentityMapper;
import com.githubstars.mapper.UserMapper;
import com.githubstars.mapper.UserProfileMapper;
import com.githubstars.security.IdentityKey;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.dao.DuplicateKeyException;

import java.util.List;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class IdentityServiceTest {
    private final UserMapper users = mock(UserMapper.class);
    private final UserIdentityMapper mappings = mock(UserIdentityMapper.class);
    private final IdentityService identities = new IdentityService(mappings, users);
    private final UserService github = new UserService(users, mock(UserProfileMapper.class), identities);
    private final IdentityKey email = new IdentityKey("email", "email", "a".repeat(64), "protected");

    @BeforeEach void missingDatabaseRowsAreNull() {
        when(mappings.owner(anyString(), anyString(), anyString())).thenReturn(null);
        when(users.lockId(anyLong())).thenReturn(null);
    }

    private static User user(long id) {
        User user = new User();
        user.setId(id);
        user.setProvider("github");
        user.setProviderUid("101");
        return user;
    }

    @Test void existingGithubLoginKeepsIdAndOnlyRefreshesProfile() {
        User existing = user(41);
        when(mappings.owner("github", "github.com", "101")).thenReturn(41L);
        when(users.selectById(41L)).thenReturn(existing);
        when(users.lockId(41L)).thenReturn(41L);
        User result = github.findOrCreateGithub("101", "login", "new name", null, "shared@example.invalid");
        assertEquals(41L, result.getId());
        assertEquals("new name", result.getNickname());
        verify(users, never()).insert(any(User.class));
        verify(mappings, never()).insert(any(UserIdentity.class));
    }

    @Test void oldWriterIsBackfilledWithoutRecreatingAccount() {
        when(users.findByProviderUid("github", "101")).thenReturn(user(41));
        when(users.lockId(41L)).thenReturn(41L);
        assertEquals(41L, github.findOrCreateGithub("101", "login", "user", null, null).getId());
        verify(mappings).insert(argThat((UserIdentity row) -> row.getUserId() == 41L
                && row.getProviderUid().equals("101") && row.getProvider().equals("github")));
        verify(users, never()).insert(any(User.class));
    }

    @Test void sameEmailDoesNotAssociateAnotherGithubId() {
        when(users.insert(any(User.class))).thenAnswer(call -> {
            call.<User>getArgument(0).setId(55L);
            return 1;
        });
        when(users.lockId(55L)).thenReturn(55L);
        User another = github.findOrCreateGithub("102", "login", "user", null, "shared@example.invalid");
        assertEquals(55L, another.getId());
        verify(mappings).insert(argThat((UserIdentity row) -> row.getUserId() == 55L
                && row.getProviderUid().equals("102")));
    }

    @Test void linkedMobileIdentityUsesOriginalUserAndRejectsAnotherOwner() {
        when(mappings.owner("email", "email", email.uid())).thenReturn(41L);
        when(users.lockId(41L)).thenReturn(41L);
        when(users.lockId(42L)).thenReturn(42L);
        when(users.selectById(41L)).thenReturn(user(41));
        assertEquals(41L, identities.loginIfBound(email).getId());
        identities.bind(41L, email);
        assertThrows(IdentityConflictException.class, () -> identities.bind(42L, email));
        assertThrows(IdentityConflictException.class, () -> identities.register(email));
        verify(mappings, never()).insert(any(UserIdentity.class));
        verify(users, never()).insert(any(User.class));
    }

    @Test void unknownIdentityDoesNotRegisterAndSecondEmailCannotReplaceFirst() {
        assertNull(identities.loginIfBound(email));
        when(users.lockId(41L)).thenReturn(41L);
        when(mappings.providers(41L)).thenReturn(List.of("github", "email"));
        assertThrows(IdentityConflictException.class, () -> identities.bind(41L, email));
        verify(users, never()).insert(any(User.class));
        verify(mappings, never()).insert(any(UserIdentity.class));
    }

    @Test void deletedUserCannotReceiveABinding() {
        assertThrows(IdentityConflictException.class, () -> identities.bind(99L, email));
        verify(mappings, never()).insert(any(UserIdentity.class));
    }

    @Test void databaseRaceIsReportedAsConflict() {
        when(users.lockId(41L)).thenReturn(41L);
        when(mappings.insert(any(UserIdentity.class))).thenThrow(new DuplicateKeyException("private SQL"));
        var error = assertThrows(IdentityConflictException.class, () -> identities.bind(41L, email));
        assertFalse(error.getMessage().contains("SQL"));
    }
}
