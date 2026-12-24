package com.githubstars.auth;

import com.githubstars.security.IdentityKey;
import com.githubstars.security.IdentityProtection;
import org.springframework.stereotype.Service;

@Service
public class PhoneChallenges {
    public record Sent(String challengeId, int expiresIn, int retryAfter) {
        @Override public String toString() { return "Sent"; }
    }

    private final SmsSender sender;
    private final AuthStore store;
    private final AuthTokens tokens;
    private final IdentityProtection protection;

    public PhoneChallenges(SmsSender sender, AuthStore store, AuthTokens tokens, IdentityProtection protection) {
        this.sender = sender;
        this.store = store;
        this.tokens = tokens;
        this.protection = protection;
    }

    public Sent send(String number, AuthScope scope, String source) {
        String phone = IdentityProtection.normalizePhone(number);
        if (!sender.configured() || !protection.available()) throw AuthFailure.sms(0);
        String handle = tokens.opaque();
        String id = tokens.handle("challenge", handle);
        String code = tokens.code();
        IdentityKey identity = protection.phone(phone);
        AuthStore.Challenge challenge = new AuthStore.Challenge(id, tokens.scope(scope),
                tokens.tag("proof", id, code), identity.uid(), tokens.tag("source", source),
                tokens.tag("device-session", scope.sessionId()), scope.purpose(), identity);
        store.reserve(challenge);
        long start = System.nanoTime();
        SmsSender.Result result;
        try {
            result = sender.send(phone, code, 5);
        } catch (RuntimeException ignored) {
            result = SmsSender.Result.UNKNOWN;
        }
        if (result != SmsSender.Result.ACCEPTED) {
            store.abandon(id);
            throw AuthFailure.sms(60);
        }
        store.activate(challenge);
        int elapsed = (int) ((System.nanoTime() - start) / 1_000_000_000L);
        return new Sent(handle, 300, Math.max(1, 60 - elapsed));
    }

    public IdentityKey verify(String challengeId, String code, AuthScope scope) {
        if (code == null || !code.matches("[0-9]{6}")) throw AuthFailure.invalid();
        String id = tokens.handle("challenge", challengeId);
        return store.verify(id, tokens.scope(scope), tokens.tag("proof", id, code));
    }
}
