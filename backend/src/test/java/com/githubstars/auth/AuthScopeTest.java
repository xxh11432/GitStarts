package com.githubstars.auth;

import com.githubstars.controller.MobileAuthErrors;
import com.githubstars.security.MobilePrincipal;

import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;

import java.util.Objects;

import static org.junit.jupiter.api.Assertions.*;

class AuthScopeTest {
    @Test void anonymousAndStaleSessionsAreNeverAcceptedForBinding() {
        var principal = new MobilePrincipal(1L, "user", null);
        var request = new MockHttpServletRequest();
        assertThrows(AuthFailure.class, () -> AuthScope.bind(null, request));
        assertThrows(AuthFailure.class, () -> AuthScope.bind(principal, request));
        assertThrows(AuthFailure.class, () -> AuthScope.login(principal, request));
        var session = request.getSession(true);
        session.setAttribute(AuthScope.VERIFIED_AT, System.currentTimeMillis() - AuthScope.RECENT_MILLIS - 1);
        assertThrows(AuthFailure.class, () -> AuthScope.bind(principal, request));
        session.setAttribute(AuthScope.VERIFIED_AT, System.currentTimeMillis() + 120_000);
        assertThrows(AuthFailure.class, () -> AuthScope.bind(principal, request));
        session.setAttribute(AuthScope.VERIFIED_AT, System.currentTimeMillis());
        assertEquals(1L, AuthScope.bind(principal, request).userId());
    }

    @Test void errorsContainOnlySafeFields() {
        var advice = new MobileAuthErrors();
        var response = advice.handle(new RuntimeException("private provider failure"));
        assertEquals(503, response.getStatusCode().value());
        assertFalse(Objects.requireNonNull(response.getBody()).toString().contains("private"));
        assertEquals("60", advice.handle(AuthFailure.email(60)).getHeaders().getFirst("Retry-After"));
        assertEquals("1", advice.handle(AuthFailure.limited(0)).getHeaders().getFirst("Retry-After"));
    }
}
