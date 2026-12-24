package com.githubstars.auth;

import com.githubstars.security.IdentityKey;

/** Opaque handles only. No provider inputs, login cookies or user content in keys. */
public interface AuthStore {
    record Challenge(String id, String scope, String proof, String address, String source, String device,
                     String purpose, IdentityKey identity) {
        @Override public String toString() { return "Challenge"; }
    }

    void reserve(Challenge challenge);
    void abandon(String id);
    void activate(Challenge challenge);
    IdentityKey verify(String id, String scope, String proof);
    void issue(String purpose, String token, String scope, String payload, int ttl);
    String consume(String purpose, String token, String scope);
}
