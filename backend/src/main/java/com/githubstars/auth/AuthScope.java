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
        if (principal == null || !recent(request)) throw AuthFailure.authenticate();
        return new AuthScope(principal.getUserId(), request.getSession(false).getId());
    }

    public static boolean recent(HttpServletRequest request) {
        HttpSession session = request.getSession(false);
        if (session == null || !(session.getAttribute(VERIFIED_AT) instanceof Long verified)) return false;
        long age = System.currentTimeMillis() - verified;
        return age >= 0 && age <= RECENT_MILLIS;
    }

    public String purpose() { return userId == null ? "login" : "bind"; }
    @Override public String toString() { return "AuthScope[" + purpose() + "]"; }
}
