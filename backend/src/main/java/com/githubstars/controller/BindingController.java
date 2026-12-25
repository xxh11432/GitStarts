package com.githubstars.controller;

import com.githubstars.auth.AuthScope;
import com.githubstars.security.BusinessPrincipal;
import com.githubstars.service.IdentityService;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
public class BindingController {
    public record Status(List<String> providers, boolean recent) {}

    private final IdentityService identities;

    public BindingController(IdentityService identities) {
        this.identities = identities;
    }

    @GetMapping("/account/identities")
    public Status status(@AuthenticationPrincipal BusinessPrincipal principal, HttpServletRequest request) {
        return new Status(identities.providers(principal.getUserId()), AuthScope.recent(request));
    }
}
