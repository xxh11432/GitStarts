package com.githubstars.auth;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.githubstars.security.IdentityKey;
import com.githubstars.security.IdentityProtection;
import org.springframework.stereotype.Component;

import java.security.SecureRandom;
import java.util.Base64;
import java.util.Locale;

@Component
public final class AuthTokens {
    private final SecureRandom random = new SecureRandom();
    private final IdentityProtection protection;
    private final ObjectMapper mapper;

    public AuthTokens(IdentityProtection protection, ObjectMapper mapper) {
        this.protection = protection;
        this.mapper = mapper;
    }

    public String opaque() {
        byte[] bytes = new byte[32];
        random.nextBytes(bytes);
        return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes);
    }

    public String code() {
        return String.format(Locale.ROOT, "%06d", random.nextInt(1_000_000));
    }

    public String handle(String purpose, String token) {
        if (token == null || !token.matches("[A-Za-z0-9_-]{43}")) throw AuthFailure.invalid();
        return tag(purpose, token);
    }

    public String scope(AuthScope scope) {
        return tag("scope", scope.purpose(), String.valueOf(scope.userId()), scope.sessionId());
    }

    public String tag(String domain, String... values) {
        if (!protection.available()) throw AuthFailure.unavailable();
        return protection.tag(domain, values);
    }

    public String serialize(IdentityKey identity) {
        try {
            return mapper.writeValueAsString(identity);
        } catch (JsonProcessingException ignored) {
            throw AuthFailure.unavailable();
        }
    }

    public IdentityKey parse(String json) {
        if (json == null) throw AuthFailure.invalid();
        try {
            return mapper.readValue(json, IdentityKey.class);
        } catch (JsonProcessingException ignored) {
            throw AuthFailure.invalid();
        }
    }
}
