package com.githubstars.auth;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.githubstars.security.IdentityKey;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.io.IOException;
import java.net.URI;
import java.net.URLEncoder;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.Duration;
import java.util.Base64;
import java.util.Set;

@Service
public final class GithubMobileAuth {
    public record Start(String clientId, String redirectUri, String state, String codeChallenge, int expiresIn) {
        @Override public String toString() { return "Start"; }
    }

    private static final String DEBUG_REDIRECT = "cn.gitstars.app.debug://oauth/github";
    private static final Set<String> REDIRECTS = Set.of("cn.gitstars.app://oauth/github",
            DEBUG_REDIRECT, "cn.gitstars.app.staging://oauth/github");
    private final AuthStore store;
    private final AuthTokens tokens;
    private final String clientId;
    private final String secret;
    private final String defaultRedirect;
    private final boolean allowDebug;
    private final URI tokenUri;
    private final URI userUri;
    private final ObjectMapper mapper;
    private final HttpClient http = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(4))
            .followRedirects(HttpClient.Redirect.NEVER).build();

    public GithubMobileAuth(AuthStore store, AuthTokens tokens, ObjectMapper mapper,
                            @Value("${app.mobile-github.client-id:}") String clientId,
                            @Value("${app.mobile-github.client-secret:}") String secret,
                            @Value("${app.mobile-github.redirect-uri:}") String defaultRedirect,
                            @Value("${app.mobile-github.allow-debug:false}") boolean allowDebug,
                            @Value("${spring.security.oauth2.client.provider.github.token-uri}") URI tokenUri,
                            @Value("${spring.security.oauth2.client.provider.github.user-info-uri}") URI userUri) {
        this.store = store;
        this.tokens = tokens;
        this.mapper = mapper;
        this.clientId = clientId;
        this.secret = secret;
        this.defaultRedirect = defaultRedirect;
        this.allowDebug = allowDebug;
        this.tokenUri = tokenUri;
        this.userUri = userUri;
    }

    private String selectRedirect(String requested) {
        if (!clientId.matches("[A-Za-z0-9_-]{1,128}") || secret.isBlank() || !REDIRECTS.contains(defaultRedirect)) {
            throw AuthFailure.github();
        }
        if (requested == null || defaultRedirect.equals(requested)) return defaultRedirect;
        if (allowDebug && DEBUG_REDIRECT.equals(requested)) return DEBUG_REDIRECT;
        throw AuthFailure.invalid();
    }

    public Start start(AuthScope scope, String requestedRedirect) {
        String redirect = selectRedirect(requestedRedirect);
        String state = tokens.opaque();
        String verifier = tokens.opaque();
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(verifier.getBytes(StandardCharsets.US_ASCII));
            String challenge = Base64.getUrlEncoder().withoutPadding().encodeToString(digest);
            store.issue("github:state", tokens.handle("state", state), tokens.scope(scope), verifier + "|" + redirect, 300);
            return new Start(clientId, redirect, state, challenge, 300);
        } catch (NoSuchAlgorithmException impossible) {
            throw AuthFailure.unavailable();
        }
    }

    public IdentityKey verified(AuthScope scope, String state, String code) {
        if (code == null || !code.matches("[A-Za-z0-9_-]{1,256}")) throw AuthFailure.invalid();
        String grant = store.consume("github:state", tokens.handle("state", state), tokens.scope(scope));
        // Legacy states stored only a base64url verifier and used the default callback.
        int separator = grant.indexOf('|');
        String verifier = separator < 0 ? grant : grant.substring(0, separator);
        String redirect = selectRedirect(separator < 0 ? null : grant.substring(separator + 1));
        store.issue("github:code", tokens.tag("github-code", code), tokens.scope(scope), "used", 600);
        String form = "client_id=" + clientId + "&client_secret=" + URLEncoder.encode(secret, StandardCharsets.UTF_8)
                + "&redirect_uri=" + URLEncoder.encode(redirect, StandardCharsets.UTF_8)
                + "&code=" + code + "&code_verifier=" + verifier;
        JsonNode token = request(HttpRequest.newBuilder(tokenUri)
                .header("Content-Type", "application/x-www-form-urlencoded")
                .POST(HttpRequest.BodyPublishers.ofString(form)));
        if ("bad_verification_code".equals(token.path("error").asText())) throw AuthFailure.invalid();
        String bearer = token.path("access_token").asText("");
        if (bearer.isBlank() || !"bearer".equalsIgnoreCase(token.path("token_type").asText())) {
            throw AuthFailure.github();
        }
        JsonNode user = request(HttpRequest.newBuilder(userUri).header("Authorization", "Bearer " + bearer).GET());
        String id = user.path("id").asText("");
        if (!id.matches("[1-9][0-9]{0,63}")) throw AuthFailure.github();
        return IdentityKey.github(id);
    }

    private JsonNode request(HttpRequest.Builder builder) {
        var request = builder.timeout(Duration.ofSeconds(8)).header("Accept", "application/json")
                .header("User-Agent", "GitStars-Android").build();
        try {
            var response = http.send(request, HttpResponse.BodyHandlers.ofByteArray());
            if (response.statusCode() != 200) throw AuthFailure.github();
            return mapper.readTree(response.body());
        } catch (InterruptedException interrupted) {
            Thread.currentThread().interrupt();
            throw AuthFailure.github();
        } catch (IOException ignored) {
            throw AuthFailure.github();
        }
    }
}
