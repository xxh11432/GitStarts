package com.githubstars.controller;

import com.githubstars.auth.AuthScope;
import com.githubstars.auth.MobileLogin;
import com.githubstars.auth.PhoneChallenges;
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
public class PhoneController {
    public record Send(String phoneE164) {
        @Override public String toString() { return "Send"; }
    }
    public record Verify(String challengeId, String code) {
        @Override public String toString() { return "Verify"; }
    }
    public record Register(String registrationTicket) {
        @Override public String toString() { return "Register"; }
    }

    private final PhoneChallenges challenges;
    private final MobileLogin login;
    private final IdentityService identities;

    public PhoneController(PhoneChallenges challenges, MobileLogin login, IdentityService identities) {
        this.challenges = challenges;
        this.login = login;
        this.identities = identities;
    }

    @PostMapping("/auth/phone/send")
    @ResponseStatus(HttpStatus.ACCEPTED)
    public PhoneChallenges.Sent send(@RequestBody Send body, @AuthenticationPrincipal BusinessPrincipal principal,
                                     HttpServletRequest request) {
        return challenges.send(body.phoneE164(), AuthScope.login(principal, request), request.getRemoteAddr());
    }

    @PostMapping("/auth/phone/verify")
    public MobileLogin.Reply verify(@RequestBody Verify body, @AuthenticationPrincipal BusinessPrincipal principal,
                                    HttpServletRequest request, HttpServletResponse response) {
        var scope = AuthScope.login(principal, request);
        return login.verified(challenges.verify(body.challengeId(), body.code(), scope), scope, request, response);
    }

    @PostMapping("/auth/phone/register")
    @ResponseStatus(HttpStatus.CREATED)
    public MobileLogin.Reply register(@RequestBody Register body, @AuthenticationPrincipal BusinessPrincipal principal,
                                      HttpServletRequest request, HttpServletResponse response) {
        return login.register("phone", body.registrationTicket(), AuthScope.login(principal, request), request, response);
    }

    @PostMapping("/account/phone/send")
    @ResponseStatus(HttpStatus.ACCEPTED)
    public PhoneChallenges.Sent sendForBinding(@RequestBody Send body,
                                               @AuthenticationPrincipal BusinessPrincipal principal,
                                               HttpServletRequest request) {
        return challenges.send(body.phoneE164(), AuthScope.bind(principal, request), request.getRemoteAddr());
    }

    @PostMapping("/account/phone/bind")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void bind(@RequestBody Verify body, @AuthenticationPrincipal BusinessPrincipal principal,
                     HttpServletRequest request) {
        var scope = AuthScope.bind(principal, request);
        identities.bind(scope.userId(), challenges.verify(body.challengeId(), body.code(), scope));
    }
}
