package com.githubstars.security;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.githubstars.mapper.UserMapper;
import com.githubstars.service.AccountService.AccountDeleted;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;
import org.springframework.context.annotation.AnnotationConfigApplicationContext;
import org.springframework.mock.web.MockFilterChain;
import org.springframework.mock.web.MockHttpServletRequest;
import org.springframework.mock.web.MockHttpServletResponse;
import org.springframework.mock.web.MockHttpSession;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;

import java.util.List;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class AccountSessionFilterTest {
    private final UserMapper users = mock(UserMapper.class);
    private final AccountSessionFilter filter = new AccountSessionFilter(users, new ObjectMapper());
    private final MockHttpServletResponse response = new MockHttpServletResponse();
    private final MockFilterChain chain = new MockFilterChain();

    @AfterEach void cleanup() { SecurityContextHolder.clearContext(); }

    @Test void anonymousPublicRequestDoesNotQueryUsersOrCreateSession() throws Exception {
        var request = new MockHttpServletRequest("GET", "/api/repos");
        filter.doFilter(request, response, chain);
        assertSame(request, chain.getRequest());
        assertNull(request.getSession(false));
        verifyNoInteractions(users);
    }

    @ParameterizedTest
    @ValueSource(strings = {"/auth/me", "/conversations", "/favorites", "/quota", "/internal/auth/session"})
    void deletedUserIsRejectedWithoutRedis(String path) throws Exception {
        var request = new MockHttpServletRequest("GET", "/api" + path);
        var session = (MockHttpSession) request.getSession();
        SecurityContextHolder.getContext().setAuthentication(UsernamePasswordAuthenticationToken.authenticated(
                new MobilePrincipal(42L, "old-name", null), null, List.of()));
        filter.doFilter(request, response, chain);
        verify(users).existsById(42L);
        assertTrue(session.isInvalid());
        assertNull(SecurityContextHolder.getContext().getAuthentication());
        assertNull(chain.getRequest());
        assertEquals(401, response.getStatus());
        assertNull(response.getHeader("X-User-Id"));
        assertFalse(response.getContentAsString().contains("old-name"));
    }

    @Test void noIndexRepositoryIsRequiredForEmbeddedSessions() {
        try (var context = new AnnotationConfigApplicationContext(AccountSessionRevoker.class)) {
            var revoker = context.getBean(AccountSessionRevoker.class);
            assertDoesNotThrow(() -> revoker.revoke(new AccountDeleted(42L)));
        }
    }
}
