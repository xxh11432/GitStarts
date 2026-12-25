package com.githubstars.controller;

import com.githubstars.auth.AuthScope;
import com.githubstars.auth.MobileLogin;
import com.githubstars.auth.GithubMobileAuth;
import com.githubstars.security.BusinessPrincipal;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class GithubMobileController {
    public record StartRequest(String redirectUri) {}
    public record Exchange(String state, String code) {
        @Override public String toString() { return "Exchange"; }
    }
    public record Register(String registrationTicket) {
        @Override public String toString() { return "Register"; }
    }

    private final GithubMobileAuth github;
    private final MobileLogin login;

    public GithubMobileController(GithubMobileAuth github, MobileLogin login) {
        this.github = github;
        this.login = login;
    }

    @PostMapping("/auth/github/start")
    public GithubMobileAuth.Start start(@RequestBody(required = false) StartRequest body,
                                         @AuthenticationPrincipal BusinessPrincipal principal,
                                         HttpServletRequest request) {
        return github.start(AuthScope.login(principal, request), body == null ? null : body.redirectUri());
    }

    @PostMapping("/auth/github/exchange")
    public MobileLogin.Reply exchange(@RequestBody Exchange body, @AuthenticationPrincipal BusinessPrincipal principal,
                                      HttpServletRequest request, HttpServletResponse response) {
        var scope = AuthScope.login(principal, request);
        return login.verified(github.verified(scope, body.state(), body.code()), scope, request, response);
    }

    @PostMapping("/auth/github/register")
    @ResponseStatus(HttpStatus.CREATED)
    public MobileLogin.Reply register(@RequestBody Register body, @AuthenticationPrincipal BusinessPrincipal principal,
                                      HttpServletRequest request, HttpServletResponse response) {
        return login.register("github", body.registrationTicket(), AuthScope.login(principal, request), request, response);
    }
}
