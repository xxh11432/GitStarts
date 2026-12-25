package com.githubstars.auth;

import com.githubstars.security.IdentityKey;
import com.githubstars.security.IdentityProtection;
import org.springframework.stereotype.Service;

@Service
public class EmailChallenges {
    public record Sent(String challengeId, int expiresIn, int retryAfter) {
        @Override public String toString() { return "Sent"; }
    }

    private final EmailSender sender;
    private final AuthStore store;
    private final AuthTokens tokens;
    private final IdentityProtection protection;

    public EmailChallenges(EmailSender sender, AuthStore store, AuthTokens tokens, IdentityProtection protection) {
        this.sender = sender;
        this.store = store;
        this.tokens = tokens;
        this.protection = protection;
    }

    public Sent send(String address, AuthScope scope, String source) {
        String email = IdentityProtection.normalizeEmail(address);
        if (!sender.configured() || !protection.available()) throw AuthFailure.email(0);
        String handle = tokens.opaque();
        String id = tokens.handle("challenge", handle);
        String code = tokens.code();
        IdentityKey identity = protection.email(email);
        AuthStore.Challenge challenge = new AuthStore.Challenge(id, tokens.scope(scope),
                tokens.tag("proof", id, code), identity.uid(), tokens.tag("source", source),
                tokens.tag("device-session", scope.sessionId()), scope.purpose(), identity);
        store.reserve(challenge);
        long start = System.nanoTime();
        EmailSender.Result result;
        try {
            result = sender.send(email, code, 5);
        } catch (RuntimeException ignored) {
            result = EmailSender.Result.UNKNOWN;
        }
        if (result != EmailSender.Result.ACCEPTED) {
            store.abandon(id);
            throw AuthFailure.email(60);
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
