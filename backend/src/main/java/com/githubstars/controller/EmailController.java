package com.githubstars.controller;

import com.githubstars.auth.AuthScope;
import com.githubstars.auth.MobileLogin;
import com.githubstars.auth.EmailChallenges;
import com.githubstars.security.BusinessPrincipal;
import com.githubstars.service.IdentityService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class EmailController {
    public record Send(String email) {
        @Override public String toString() { return "Send"; }
    }
    public record Verify(String challengeId, String code) {
        @Override public String toString() { return "Verify"; }
    }
    public record Register(String registrationTicket) {
        @Override public String toString() { return "Register"; }
    }

    private final EmailChallenges challenges;
    private final MobileLogin login;
    private final IdentityService identities;

    public EmailController(EmailChallenges challenges, MobileLogin login, IdentityService identities) {
        this.challenges = challenges;
        this.login = login;
        this.identities = identities;
    }

    @PostMapping("/auth/email/send")
    @ResponseStatus(HttpStatus.ACCEPTED)
    public EmailChallenges.Sent send(@RequestBody Send body, @AuthenticationPrincipal BusinessPrincipal principal,
                                     HttpServletRequest request) {
        return challenges.send(body.email(), AuthScope.login(principal, request), request.getRemoteAddr());
    }

    @PostMapping("/auth/email/verify")
    public MobileLogin.Reply verify(@RequestBody Verify body, @AuthenticationPrincipal BusinessPrincipal principal,
                                    HttpServletRequest request, HttpServletResponse response) {
        var scope = AuthScope.login(principal, request);
        return login.verified(challenges.verify(body.challengeId(), body.code(), scope), scope, request, response);
    }

    @PostMapping("/auth/email/register")
    @ResponseStatus(HttpStatus.CREATED)
    public MobileLogin.Reply register(@RequestBody Register body, @AuthenticationPrincipal BusinessPrincipal principal,
                                      HttpServletRequest request, HttpServletResponse response) {
        return login.register("email", body.registrationTicket(), AuthScope.login(principal, request), request, response);
    }

    @PostMapping("/account/email/send")
    @ResponseStatus(HttpStatus.ACCEPTED)
    public EmailChallenges.Sent sendForBinding(@RequestBody Send body,
                                               @AuthenticationPrincipal BusinessPrincipal principal,
                                               HttpServletRequest request) {
        return challenges.send(body.email(), AuthScope.bind(principal, request), request.getRemoteAddr());
    }

    @PostMapping("/account/email/bind")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void bind(@RequestBody Verify body, @AuthenticationPrincipal BusinessPrincipal principal,
                     HttpServletRequest request) {
        var scope = AuthScope.bind(principal, request);
        identities.bind(scope.userId(), challenges.verify(body.challengeId(), body.code(), scope));
    }
}
