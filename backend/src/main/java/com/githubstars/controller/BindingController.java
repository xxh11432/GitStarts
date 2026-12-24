package com.githubstars.controller;

import com.githubstars.auth.AuthScope;
import com.githubstars.auth.WechatAuth;
import com.githubstars.auth.WechatPairing;
import com.githubstars.security.BusinessPrincipal;
import com.githubstars.service.IdentityService;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

@RestController
public class BindingController {
    public record Code(String pairingCode) {
        @Override public String toString() { return "PairingCode"; }
    }

    public record Status(List<String> providers, boolean recent) {}

    private final WechatPairing pairing;
    private final IdentityService identities;

    public BindingController(WechatPairing pairing, IdentityService identities) {
        this.pairing = pairing;
        this.identities = identities;
    }

    @GetMapping("/account/identities")
    public Status status(@AuthenticationPrincipal BusinessPrincipal principal, HttpServletRequest request) {
        return new Status(identities.providers(principal.getUserId()), AuthScope.recent(request));
    }

    @PostMapping("/account/wechat/pair/start")
    public WechatPairing.Pass begin(@AuthenticationPrincipal BusinessPrincipal principal, HttpServletRequest request) {
        return pairing.begin(AuthScope.bind(principal, request));
    }

    @PostMapping("/auth/wechat/pair/start")
    public WechatAuth.Start enter(@RequestBody Code code, @AuthenticationPrincipal BusinessPrincipal principal,
                                  HttpServletRequest request) {
        return pairing.enter(AuthScope.login(principal, request), code.pairingCode());
    }

    @PostMapping("/auth/wechat/pair/exchange")
    public WechatPairing.Pass complete(@RequestBody WechatController.Exchange body,
                                        @AuthenticationPrincipal BusinessPrincipal principal,
                                        HttpServletRequest request) {
        return pairing.complete(AuthScope.login(principal, request), body.state(), body.code());
    }

    @PostMapping("/account/wechat/pair/confirm")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void confirm(@RequestBody Code code, @AuthenticationPrincipal BusinessPrincipal principal,
                        HttpServletRequest request) {
        var scope = AuthScope.bind(principal, request);
        identities.bind(scope.userId(), pairing.confirm(scope, code.pairingCode()));
    }
}
