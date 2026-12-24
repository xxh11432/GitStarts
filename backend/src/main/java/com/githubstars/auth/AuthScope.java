package com.githubstars.auth;

import com.githubstars.security.BusinessPrincipal;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpSession;

/** Proofs are scoped to both the operation and the session in which it started. */
public record AuthScope(Long userId, String sessionId) {
    public static final String VERIFIED_AT = "auth.verifiedAt";
    static final long RECENT_MILLIS = 10 * 60_000L;

    public static AuthScope login(BusinessPrincipal principal, HttpServletRequest request) {
        if (principal != null) throw AuthFailure.signedIn();
        return new AuthScope(null, request.getSession(true).getId());
    }

    public static AuthScope bind(BusinessPrincipal principal, HttpServletRequest request) {
        HttpSession session = request.getSession(false);
        if (principal == null || session == null
                || !(session.getAttribute(VERIFIED_AT) instanceof Long verified)) {
            throw AuthFailure.authenticate();
        }
        long age = System.currentTimeMillis() - verified;
        if (age < 0 || age > RECENT_MILLIS) throw AuthFailure.authenticate();
        return new AuthScope(principal.getUserId(), session.getId());
    }

    public String purpose() { return userId == null ? "login" : "bind"; }
    @Override public String toString() { return "AuthScope[" + purpose() + "]"; }
}
