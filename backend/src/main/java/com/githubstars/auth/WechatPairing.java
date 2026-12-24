package com.githubstars.auth;

import com.githubstars.security.IdentityKey;
import org.springframework.stereotype.Service;

import java.security.SecureRandom;
import java.util.Locale;

/** Bridge a browser session to the SAME mobile AppID without transferring a provider code. */
@Service
public class WechatPairing {
    static final String ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ";
    public record Pass(String pairingCode, int expiresIn) {
        @Override public String toString() { return "PairingPass"; }
    }

    private final SecureRandom random = new SecureRandom();
    private final AuthTokens tokens;
    private final AuthStore store;
    private final WechatAuth wechat;
    private final WechatClient client;

    public WechatPairing(AuthTokens tokens, AuthStore store, WechatAuth wechat, WechatClient client) {
        this.tokens = tokens;
        this.store = store;
        this.wechat = wechat;
        this.client = client;
    }

    public Pass begin(AuthScope web) {
        if (web.userId() == null) throw AuthFailure.authenticate();
        client.appId();
        String code = generate();
        store.issue("pair-start", digest(code), "web", tokens.scope(web), 300);
        return new Pass(code, 300);
    }

    public WechatAuth.Start enter(AuthScope mobile, String code) {
        if (mobile.userId() != null) throw AuthFailure.signedIn();
        String appId = client.appId();
        String web = store.consume("pair-start", digest(code), "web");
        String state = tokens.opaque();
        store.issue("pair-exchange", tokens.handle("state", state), tokens.scope(mobile),
                appId + "." + web, 300);
        return new WechatAuth.Start(state, appId, 300);
    }

    public Pass complete(AuthScope mobile, String state, String code) {
        if (mobile.userId() != null) throw AuthFailure.signedIn();
        String payload = store.consume("pair-exchange", tokens.handle("state", state), tokens.scope(mobile));
        int split = payload.indexOf('.');
        if (split <= 0) throw AuthFailure.invalid();
        IdentityKey verified = wechat.exchangeCode(payload.substring(0, split), code);
        String proof = generate();
        store.issue("pair-confirm", digest(proof), payload.substring(split + 1), tokens.serialize(verified), 300);
        return new Pass(proof, 300);
    }

    public IdentityKey confirm(AuthScope web, String proof) {
        if (web.userId() == null) throw AuthFailure.authenticate();
        IdentityKey key = tokens.parse(store.consume("pair-confirm", digest(proof), tokens.scope(web)));
        if (!"wechat".equals(key.provider()) || !client.appId().equals(key.issuer())) throw AuthFailure.invalid();
        return key;
    }

    private String generate() {
        StringBuilder text = new StringBuilder();
        for (int i = 0; i < 12; i++) text.append(ALPHABET.charAt(random.nextInt(ALPHABET.length())));
        return text.toString();
    }

    private String digest(String value) {
        if (value == null || value.length() > 18) throw AuthFailure.invalid();
        String code = value.replace("-", "").replace(" ", "").toUpperCase(Locale.ROOT);
        if (!code.matches("[2-9A-HJ-NP-Z]{12}")) throw AuthFailure.invalid();
        return tokens.tag("pair", code);
    }
}
