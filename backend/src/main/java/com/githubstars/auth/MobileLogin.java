package com.githubstars.auth;

import com.githubstars.entity.User;
import com.githubstars.security.IdentityKey;
import com.githubstars.service.IdentityService;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.stereotype.Service;

@Service
public class MobileLogin {
    public record Reply(String status, String registrationTicket) {
        @Override public String toString() { return "Reply[" + status + "]"; }
    }

    private final AuthStore store;
    private final AuthTokens tokens;
    private final IdentityService identities;
    private final MobileSession session;

    public MobileLogin(AuthStore store, AuthTokens tokens, IdentityService identities, MobileSession session) {
        this.store = store;
        this.tokens = tokens;
        this.identities = identities;
        this.session = session;
    }

    public Reply verified(IdentityKey key, AuthScope scope,
                          HttpServletRequest request, HttpServletResponse response) {
        if (scope.userId() != null) throw AuthFailure.signedIn();
        User existing = identities.loginIfBound(key);
        if (existing != null) return authenticated(existing, request, response);
        String raw = tokens.opaque();
        store.issue("register:" + key.provider(), tokens.handle("ticket", raw),
                tokens.scope(scope), tokens.serialize(key), 300);
        return new Reply("registration_required", raw);
    }

    public Reply register(String provider, String ticket, AuthScope scope,
                          HttpServletRequest request, HttpServletResponse response) {
        if (scope.userId() != null) throw AuthFailure.signedIn();
        IdentityKey key = tokens.parse(store.consume("register:" + provider, tokens.handle("ticket", ticket),
                tokens.scope(scope)));
        if (!provider.equals(key.provider())) throw AuthFailure.invalid();
        return authenticated(identities.register(key), request, response);
    }

    private Reply authenticated(User user, HttpServletRequest request, HttpServletResponse response) {
        session.establish(user, request, response);
        return new Reply("authenticated", null);
    }
}
