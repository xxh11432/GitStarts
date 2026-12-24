package com.githubstars.controller;

import com.githubstars.security.MobilePrincipal;
import com.githubstars.security.OAuth2UserPrincipal;
import com.githubstars.service.OpsMetricsService;
import com.githubstars.service.QuotaService;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.context.SecurityContextHolder;

import java.util.List;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class PrincipalAccessTest {
    private final QuotaService quota = mock(QuotaService.class);
    private final MobilePrincipal mobile = new MobilePrincipal(41L, "operator", null);
    private final OAuth2UserPrincipal github = new OAuth2UserPrincipal(41L, "Operator", "name", null, List.of());

    @AfterEach void cleanup() { SecurityContextHolder.clearContext(); }

    @Test void nicknameOrSameUserIdNeverGrantsOps() {
        var ops = new OpsController(mock(OpsMetricsService.class), quota, "operator");
        assertEquals(403, ops.metrics(mobile, 7).getStatusCode().value());
        assertEquals(403, ops.ledger(mobile, null, null).getStatusCode().value());
        assertEquals(403, ops.refund(mobile, null).getStatusCode().value());
        assertEquals(200, ops.metrics(github, 7).getStatusCode().value());
        assertEquals(403, new OpsController(null, null, "").metrics(github, 7).getStatusCode().value());
        verifyNoInteractions(quota);
    }

    @Test void sameBusinessUserForMeAndGatewayBothChannels() {
        var auth = new AuthController(quota);
        var internal = new InternalController(quota, null, null, null, null, null, null, null);
        assertEquals(401, internal.session().getStatusCode().value());
        for (var principal : List.of(mobile, github)) {
            assertEquals(41L, auth.me(principal).id());
            SecurityContextHolder.getContext().setAuthentication(
                    UsernamePasswordAuthenticationToken.authenticated(principal, null, List.of()));
            assertEquals("41", internal.session().getHeaders().getFirst("X-User-Id"));
        }
        verify(quota, times(2)).current(41L);
    }
}
