package com.githubstars.auth;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.githubstars.security.IdentityProtection;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.context.ApplicationContextInitializer;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.test.context.ContextConfiguration;
import org.springframework.test.context.bean.override.mockito.MockitoBean;

import java.net.CookieManager;
import java.net.CookiePolicy;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.atomic.AtomicReference;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

/** Executed by deploy/test_mobile_auth.py. All data and service instances are disposable. */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT,
        properties = {"server.address=127.0.0.1", "github.sync-enabled=false",
                "server.servlet.session.cookie.secure=false", "app.environment=test"})
@ContextConfiguration(initializers = MobileAuthIT.Isolated.class)
class MobileAuthIT {
    static class Isolated implements ApplicationContextInitializer<ConfigurableApplicationContext> {
        @Override public void initialize(ConfigurableApplicationContext ctx) {
            String db = System.getenv("SPRING_DATASOURCE_URL");
            if (!"1".equals(System.getenv("GS_ISOLATED_AUTH_TEST")) || db == null
                    || !db.startsWith("jdbc:mysql://127.0.0.1:") || !db.contains("/gs_mobile_test?")
                    || !"127.0.0.1".equals(System.getenv("SPRING_DATA_REDIS_HOST"))) {
                throw new IllegalStateException("Run with deploy/test_mobile_auth.py");
            }
        }
    }

    @Autowired ObjectMapper json;
    @Autowired JdbcTemplate db;
    @Autowired StringRedisTemplate redis;
    @Autowired PhoneChallenges phone;
    @Autowired IdentityProtection protection;
    @Autowired AuthTokens tokens;
    @LocalServerPort int port;
    @MockitoBean SmsSender sms;
    @MockitoBean WechatClient wechat;
    private final AtomicReference<String> last = new AtomicReference<>();
    private static final String PREFIX = "gs:{mobile-auth}:";

    @BeforeEach void setup() {
        when(wechat.appId()).thenReturn("mobile");
        when(sms.configured()).thenReturn(true);
        when(sms.send(anyString(), anyString(), eq(5))).thenAnswer(call -> {
            last.set(call.getArgument(1));
            return SmsSender.Result.ACCEPTED;
        });
    }

    private String number(int suffix) { return "+86" + "13" + String.format(java.util.Locale.ROOT, "%09d", suffix); }

    private void resetCooldown(String value) {
        redis.delete(PREFIX + "cool:" + protection.phone(value).uid());
    }

    private final class Browser {
        final CookieManager cookies = new CookieManager(null, CookiePolicy.ACCEPT_ALL);
        final HttpClient http = HttpClient.newBuilder().cookieHandler(cookies).build();
        String csrf;

        JsonNode request(String path, Object body, int expected) throws Exception {
            var builder = HttpRequest.newBuilder(URI.create("http://127.0.0.1:" + port + "/api" + path))
                    .timeout(Duration.ofSeconds(10)).header("Accept", "application/json");
            if (body != null) {
                builder.header("Content-Type", "application/json")
                        .POST(HttpRequest.BodyPublishers.ofString(json.writeValueAsString(body)));
                if (csrf != null) builder.header("X-XSRF-TOKEN", csrf);
            }
            var response = http.send(builder.build(), HttpResponse.BodyHandlers.ofString());
            assertEquals(expected, response.statusCode(), path);
            if (path.startsWith("/auth/phone/")) {
                assertTrue(response.headers().firstValue("cache-control").orElse("").contains("no-store"));
            }
            return response.body().isBlank() ? json.createObjectNode() : json.readTree(response.body());
        }

        void csrf() throws Exception { csrf = request("/auth/csrf", null, 200).get("token").asText(); }

        String session() {
            return cookies.getCookieStore().getCookies().stream()
                    .filter(c -> c.getName().equals("GS_SESSION")).findFirst().orElseThrow().getValue();
        }

        JsonNode send(String number) throws Exception {
            return request("/auth/phone/send", Map.of("phoneE164", number), 202);
        }

        Map<String, String> challenge(String number) throws Exception {
            JsonNode sent = send(number);
            assertEquals(300, sent.path("expiresIn").asInt());
            assertTrue(sent.path("retryAfter").asInt() > 0);
            assertEquals(3, sent.size());
            return Map.of("challengeId", sent.path("challengeId").asText(), "code", last.get());
        }

        String ticket(String value) throws Exception {
            csrf();
            JsonNode unbound = request("/auth/phone/verify", challenge(value), 200);
            assertEquals("registration_required", unbound.get("status").asText());
            return unbound.path("registrationTicket").asText();
        }
    }

    @Test void csrfCooldownConfirmationSessionRotationAndBoundLogin() throws Exception {
        String value = number(1);
        Browser a = new Browser();
        a.request("/auth/phone/send", Map.of("phoneE164", value), 403);
        verifyNoInteractions(sms);
        String ticket = a.ticket(value);
        String anonymous = a.session();
        assertEquals(0, db.queryForObject("SELECT COUNT(*) FROM user_identities WHERE provider_uid=?",
                Integer.class, protection.phone(value).uid()));
        a.request("/auth/me", null, 401);
        var limited = a.request("/auth/phone/send", Map.of("phoneE164", value), 429);
        assertTrue(limited.get("retryAfter").asInt() > 0);
        var registration = Map.of("registrationTicket", ticket);
        Browser b = new Browser();
        b.csrf();
        b.request("/auth/phone/register", registration, 400);
        a.request("/auth/phone/register", registration, 201);
        assertFalse(anonymous.equals(a.session()));
        a.csrf();
        long owner = a.request("/auth/me", null, 200).path("id").asLong();
        assertTrue(owner > 0);
        a.request("/account/phone/send", Map.of("phoneE164", value), 429);
        a.request("/auth/logout", Map.of(), 200);
        a.csrf();
        a.request("/auth/phone/register", registration, 400);
        a.request("/auth/me", null, 401);
        resetCooldown(value);
        var body = b.challenge(value);
        assertEquals("authenticated", b.request("/auth/phone/verify", body, 200).get("status").asText());
        assertEquals(owner, b.request("/auth/me", null, 200).path("id").asLong());
    }

    @Test void onlyOneConcurrentVerificationCanWin() throws Exception {
        var scope = new AuthScope(null, tokens.opaque());
        String id = phone.send(number(2), scope, "local").challengeId();
        String code = last.get();
        var pool = Executors.newFixedThreadPool(8);
        try {
            var start = new CountDownLatch(1);
            List<Future<Boolean>> attempts = new ArrayList<>();
            for (int i = 0; i < 8; i++) attempts.add(pool.submit(() -> {
                start.await();
                try { return phone.verify(id, code, scope) != null; }
                catch (AuthFailure expected) { assertEquals(400, expected.status()); return false; }
            }));
            start.countDown();
            int successes = 0;
            for (var result : attempts) if (result.get()) successes++;
            assertEquals(1, successes);
        } finally {
            pool.shutdownNow();
        }
    }

    @Test void purposeAccountSessionExpiryAttemptsAndSupersession() {
        String value = number(3);
        String session = tokens.opaque();
        var binding = new AuthScope(41L, session);
        String first = phone.send(value, binding, "local").challengeId();
        for (var wrong : List.of(new AuthScope(42L, session), new AuthScope(41L, tokens.opaque()),
                new AuthScope(null, session))) {
            assertThrows(AuthFailure.class, () -> phone.verify(first, last.get(), wrong));
        }
        String original = last.get();
        resetCooldown(value);
        String second = phone.send(value, binding, "local").challengeId();
        assertThrows(AuthFailure.class, () -> phone.verify(first, original, binding));
        String bad = last.get().startsWith("0") ? "1" + last.get().substring(1) : "0" + last.get().substring(1);
        for (int i = 0; i < 5; i++) assertThrows(AuthFailure.class, () -> phone.verify(second, bad, binding));
        assertThrows(AuthFailure.class, () -> phone.verify(second, last.get(), binding));
        resetCooldown(value);
        String expired = phone.send(value, binding, "local").challengeId();
        redis.expire(PREFIX + "sms:" + tokens.handle("challenge", expired), Duration.ZERO);
        assertThrows(AuthFailure.class, () -> phone.verify(expired, last.get(), binding));
        resetCooldown(value);
        String valid = phone.send(value, binding, "local").challengeId();
        assertEquals("phone", phone.verify(valid, last.get(), binding).provider());
        assertThrows(AuthFailure.class, () -> phone.verify(valid, last.get(), binding));
    }

    @Test void registrationConflictAndTicketReplayNeverCreateAnotherUser() throws Exception {
        String number = number(4);
        Browser first = new Browser();
        Browser second = new Browser();
        String t1 = first.ticket(number);
        resetCooldown(number);
        String t2 = second.ticket(number);
        first.request("/auth/phone/register", Map.of("registrationTicket", t1), 201);
        var input = Map.of("registrationTicket", t2);
        second.request("/auth/phone/register", input, 409);
        second.request("/auth/phone/register", input, 400);
        second.request("/auth/me", null, 401);
        assertEquals(1, db.queryForObject("SELECT COUNT(*) FROM user_identities WHERE provider_uid=?",
                Integer.class, protection.phone(number).uid()));
    }

    @Test void throttlesEachAxisAndMaintainsTheOldChallengeWhenResendFails() {
        var scope = new AuthScope(null, tokens.opaque());
        var value = number(29);
        String source = "isolated-source";
        var first = phone.send(value, scope, source);
        String oldCode = last.get();
        resetCooldown(value);
        when(sms.send(eq(value), anyString(), eq(5))).thenReturn(SmsSender.Result.UNKNOWN);
        assertThrows(AuthFailure.class, () -> phone.send(value, scope, source));
        assertEquals("phone", phone.verify(first.challengeId(), oldCode, scope).provider());
        resetCooldown(value);
        var limits = Map.of("number:" + protection.phone(value).uid(), "5",
                "source:" + tokens.tag("source", source), "20",
                "device:" + tokens.tag("device-session", scope.sessionId()), "10",
                "minute", "100", "day", "3000");
        limits.forEach((axis, limit) -> {
            String key = PREFIX + axis;
            String previous = redis.opsForValue().get(key);
            try {
                redis.opsForValue().set(key, limit, Duration.ofSeconds(90));
                var failure = assertThrows(AuthFailure.class, () -> phone.send(value, scope, source));
                assertEquals(429, failure.status());
                assertTrue(failure.retryAfter() > 60);
            } finally {
                if (previous == null) redis.delete(key);
                else redis.opsForValue().set(key, previous, Duration.ofSeconds(90));
            }
        });
        verify(sms, times(2)).send(eq(value), anyString(), eq(5));
    }

    @Test void signedInBindingDoesNotReplaceAnExistingPhone() throws Exception {
        Browser browser = new Browser();
        var registration = Map.of("registrationTicket", browser.ticket(number(30)));
        browser.request("/auth/phone/register", registration, 201);
        browser.csrf();
        var owner = browser.request("/auth/me", null, 200).path("id").asLong();
        var sent = browser.request("/account/phone/send", Map.of("phoneE164", number(31)), 202);
        var body = Map.of("challengeId", sent.path("challengeId").asText(), "code", last.get());
        browser.request("/account/phone/bind", body, 409);
        browser.request("/account/phone/bind", body, 400);
        assertTrue(protection.phone(number(30)).uid().equals(db.queryForObject(
                "SELECT provider_uid FROM user_identities WHERE user_id=? AND provider='phone'", String.class, owner)));
    }

    private String startWechat(Browser browser, boolean binding) throws Exception {
        return browser.request((binding ? "/account" : "/auth") + "/wechat/start", Map.of(), 200)
                .get("state").asText();
    }

    @Test void wechatWrongSessionStateReplayAndExplicitRegistration() throws Exception {
        var guest = new Browser();
        var other = new Browser();
        guest.csrf();
        other.csrf();
        String open = tokens.opaque();
        when(wechat.exchange(anyString())).thenReturn(open);
        String state = startWechat(guest, false);
        String code = tokens.opaque();
        var body = Map.of("code", code, "state", state);
        other.request("/auth/wechat/exchange", body, 400);
        guest.request("/auth/wechat/exchange", Map.of("code", code, "state", tokens.opaque()), 400);
        verify(wechat, never()).exchange(anyString());
        var response = guest.request("/auth/wechat/exchange", body, 200);
        assertEquals("registration_required", response.get("status").asText());
        assertFalse(response.toString().contains(open));
        assertEquals(2, response.size());
        guest.request("/auth/me", null, 401);
        guest.request("/auth/wechat/exchange", body, 400);
        guest.request("/auth/wechat/exchange", Map.of("code", code, "state", startWechat(guest, false)), 400);
        verify(wechat, times(1)).exchange(anyString());
        var ticket = Map.of("registrationTicket", response.get("registrationTicket").asText());
        guest.request("/auth/phone/register", ticket, 400);
        other.request("/auth/wechat/register", ticket, 400);
        guest.request("/auth/wechat/register", ticket, 201);
        var user = guest.request("/auth/me", null, 200).path("id").asLong();
        var login = other.request("/auth/wechat/exchange",
                Map.of("state", startWechat(other, false), "code", tokens.opaque()), 200);
        assertEquals("authenticated", login.get("status").asText());
        assertEquals(1, login.size());
        assertEquals(user, other.request("/auth/me", null, 200).path("id").asLong());
    }

    @Test void wechatBindingRequiresOriginalAccountAndRejectsConflicts() throws Exception {
        var first = new Browser();
        var second = new Browser();
        var guest = new Browser();
        guest.csrf();
        first.request("/auth/phone/register", Map.of("registrationTicket", first.ticket(number(51))), 201);
        second.request("/auth/phone/register", Map.of("registrationTicket", second.ticket(number(52))), 201);
        first.csrf();
        second.csrf();
        var user = first.request("/auth/me", null, 200).path("id").asLong();
        when(wechat.exchange(anyString())).thenReturn(tokens.opaque());
        var input = Map.of("state", startWechat(first, true), "code", tokens.opaque());
        guest.request("/auth/wechat/exchange", input, 400);
        second.request("/account/wechat/bind", input, 400);
        first.request("/account/wechat/bind", input, 204);
        second.request("/account/wechat/bind",
                Map.of("state", startWechat(second, true), "code", tokens.opaque()), 409);
        guest.request("/auth/wechat/exchange",
                Map.of("state", startWechat(guest, false), "code", tokens.opaque()), 200);
        assertEquals(user, guest.request("/auth/me", null, 200).path("id").asLong());
    }

    @Test void providerTimeoutOrExpiryCannotBeReplayed() throws Exception {
        Browser browser = new Browser();
        browser.csrf();
        String stale = startWechat(browser, false);
        redis.expire(PREFIX + "wechat-state:" + tokens.handle("state", stale), Duration.ZERO);
        browser.request("/auth/wechat/exchange", Map.of("code", tokens.opaque(), "state", stale), 400);
        when(wechat.exchange(anyString())).thenThrow(AuthFailure.wechat());
        var input = Map.of("state", startWechat(browser, false), "code", tokens.opaque());
        browser.request("/auth/wechat/exchange", input, 503);
        browser.request("/auth/wechat/exchange", input, 400);
        verify(wechat, times(1)).exchange(anyString());
        browser.request("/auth/me", null, 401);
    }

    @Test void failuresKeepCooldownAndLeaveNoUsableChallenge() {
        var scope = new AuthScope(null, tokens.opaque());
        for (var outcome : List.of(SmsSender.Result.REJECTED, SmsSender.Result.UNKNOWN)) {
            String value = number(10 + outcome.ordinal());
            when(sms.send(eq(value), anyString(), eq(5))).thenReturn(outcome);
            assertEquals(503, assertThrows(AuthFailure.class, () -> phone.send(value, scope, "local")).status());
            assertEquals(429, assertThrows(AuthFailure.class, () -> phone.send(value, scope, "local")).status());
            verify(sms, times(1)).send(eq(value), anyString(), eq(5));
        }
    }
}
