package com.githubstars.auth;

import com.githubstars.security.IdentityKey;
import com.githubstars.security.IdentityProtection;
import org.springframework.stereotype.Service;

@Service
public class WechatAuth {
    public record Start(String state, String appId, int expiresIn) {
        @Override public String toString() { return "Start"; }
    }

    private final WechatClient client;
    private final AuthStore store;
    private final AuthTokens tokens;
    private final IdentityProtection protection;

    public WechatAuth(WechatClient client, AuthStore store, AuthTokens tokens, IdentityProtection protection) {
        this.client = client;
        this.store = store;
        this.tokens = tokens;
        this.protection = protection;
    }

    public Start start(AuthScope scope) {
        String id = client.appId();
        String state = tokens.opaque();
        store.issue("wechat-state", tokens.handle("state", state), tokens.scope(scope), id, 300);
        return new Start(state, id, 300);
    }

    public IdentityKey verified(AuthScope scope, String state, String code) {
        if (code == null || !code.matches("[A-Za-z0-9_-]{1,256}")) throw AuthFailure.invalid();
        String id = store.consume("wechat-state", tokens.handle("state", state), tokens.scope(scope));
        return exchangeCode(id, code);
    }

    IdentityKey exchangeCode(String id, String code) {
        if (code == null || !code.matches("[A-Za-z0-9_-]{1,256}")) throw AuthFailure.invalid();
        if (!id.equals(client.appId())) throw AuthFailure.invalid();
        // One code cannot be used with a second state, even if the first provider request timed out.
        store.issue("wechat-used", tokens.tag("wechat-code", id, code), "used", "1", 600);
        String openId = client.exchange(code);
        return protection.wechat(id, openId);
    }
}
