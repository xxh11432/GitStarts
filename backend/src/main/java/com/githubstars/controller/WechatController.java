package com.githubstars.controller;

import com.githubstars.auth.AuthScope;
import com.githubstars.auth.MobileLogin;
import com.githubstars.auth.WechatAuth;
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
public class WechatController {
    public record Exchange(String state, String code) {
        @Override public String toString() { return "Exchange"; }
    }
    public record Register(String registrationTicket) {
        @Override public String toString() { return "Register"; }
    }

    private final WechatAuth wechat;
    private final MobileLogin login;
    private final IdentityService identities;

    public WechatController(WechatAuth wechat, MobileLogin login, IdentityService identities) {
        this.wechat = wechat;
        this.login = login;
        this.identities = identities;
    }

    @PostMapping("/auth/wechat/start")
    public WechatAuth.Start start(@AuthenticationPrincipal BusinessPrincipal principal, HttpServletRequest request) {
        return wechat.start(AuthScope.login(principal, request));
    }

    @PostMapping("/auth/wechat/exchange")
    public MobileLogin.Reply exchange(@RequestBody Exchange body, @AuthenticationPrincipal BusinessPrincipal principal,
                                      HttpServletRequest request, HttpServletResponse response) {
        var scope = AuthScope.login(principal, request);
        return login.verified(wechat.verified(scope, body.state(), body.code()), scope, request, response);
    }

    @PostMapping("/auth/wechat/register")
    @ResponseStatus(HttpStatus.CREATED)
    public MobileLogin.Reply register(@RequestBody Register body, @AuthenticationPrincipal BusinessPrincipal principal,
                                      HttpServletRequest request, HttpServletResponse response) {
        return login.register("wechat", body.registrationTicket(), AuthScope.login(principal, request), request, response);
    }

    @PostMapping("/account/wechat/start")
    public WechatAuth.Start startBinding(@AuthenticationPrincipal BusinessPrincipal principal,
                                         HttpServletRequest request) {
        return wechat.start(AuthScope.bind(principal, request));
    }

    @PostMapping("/account/wechat/bind")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    public void bind(@RequestBody Exchange body, @AuthenticationPrincipal BusinessPrincipal principal,
                     HttpServletRequest request) {
        var scope = AuthScope.bind(principal, request);
        identities.bind(scope.userId(), wechat.verified(scope, body.state(), body.code()));
    }
}
