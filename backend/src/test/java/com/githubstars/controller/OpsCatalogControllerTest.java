package com.githubstars.controller;

import com.githubstars.security.MobilePrincipal;
import com.githubstars.security.OAuth2UserPrincipal;
import com.githubstars.service.CatalogStatusService;
import org.junit.jupiter.api.Test;
import java.util.List;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.mockito.Mockito.*;

class OpsCatalogControllerTest {
    @Test void onlyAllowlistedGitHubLoginCanReadStatus() {
        var status = mock(CatalogStatusService.class);
        var controller = new OpsController(null, null, " other, Operator ", status);
        var operator = new OAuth2UserPrincipal(1L, "operator", null, null, List.of());
        assertEquals(403, controller.catalogStatus(null).getStatusCode().value());
        assertEquals(403, controller.catalogStatus(new MobilePrincipal(1L, "Operator", null)).getStatusCode().value());
        assertEquals(403, new OpsController(null, null, "", status).catalogStatus(operator).getStatusCode().value());
        assertEquals(403, new OpsController(null, null, "another", status).catalogStatus(operator).getStatusCode().value());
        verifyNoInteractions(status);
        assertEquals(200, controller.catalogStatus(operator).getStatusCode().value());
        verify(status).status();
    }
}
