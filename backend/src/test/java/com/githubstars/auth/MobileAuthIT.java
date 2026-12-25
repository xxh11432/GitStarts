package com.githubstars.auth;

import com.fasterxml.jackson.databind.JsonNode;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.util.UUID;
import org.junit.jupiter.api.AfterAll;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.githubstars.security.BusinessPrincipal;
import com.githubstars.security.IdentityProtection;
import com.githubstars.service.AccountService;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.context.ApplicationContextInitializer;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.session.FindByIndexNameSessionRepository;
import org.springframework.test.context.ContextConfiguration;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.transaction.support.TransactionTemplate;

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

    private static HttpServer oauth;
    private static final AtomicReference<String> GITHUB_ID = new AtomicReference<>("7001");

    @DynamicPropertySource
    static void localOAuth(DynamicPropertyRegistry registry) throws Exception {
        oauth = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        oauth.createContext("/", exchange -> {
            var mapper = new ObjectMapper();
            byte[] body = exchange.getRequestURI().getPath().equals("/token")
                    ? mapper.writeValueAsBytes(Map.of("access_token", UUID.randomUUID().toString(),
                            "token_type", "bearer", "scope", "read:user"))
                    : mapper.writeValueAsBytes(Map.of("id", GITHUB_ID.get(), "login", "test-user",
                            "name", "test", "email", "shared@example.invalid"));
            exchange.getResponseHeaders().add("Content-Type", "application/json");
            exchange.sendResponseHeaders(200, body.length);
            try (var stream = exchange.getResponseBody()) { stream.write(body); }
        });
        oauth.start();
        String host = "http://127.0.0.1:" + oauth.getAddress().getPort();
        String prefix = "spring.security.oauth2.client.provider.github.";
        registry.add(prefix + "authorization-uri", () -> host + "/authorize");
        registry.add(prefix + "token-uri", () -> host + "/token");
        registry.add(prefix + "user-info-uri", () -> host + "/user");
    }

    @AfterAll static void release() { if (oauth != null) oauth.stop(0); }

    @Autowired ObjectMapper json;
    @Autowired JdbcTemplate db;
    @Autowired StringRedisTemplate redis;
    @Autowired FindByIndexNameSessionRepository<?> sessions;
    @Autowired AccountService accounts;
    @Autowired TransactionTemplate transactions;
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

        String redirect(String path) throws Exception {
            var target = URI.create("http://127.0.0.1:" + port + "/api" + path);
            var res = http.send(HttpRequest.newBuilder(target).GET().build(), HttpResponse.BodyHandlers.discarding());
            assertEquals(302, res.statusCode());
            return res.headers().firstValue("Location").orElseThrow();
        }

        long github(String id) throws Exception {
            GITHUB_ID.set(id);
            String authorize = redirect("/oauth2/authorization/github");
            String state = java.util.Arrays.stream(URI.create(authorize).getRawQuery().split("&"))
                    .filter(s -> s.startsWith("state=")).findFirst().orElseThrow();
            String next = redirect("/auth/github/callback?" + state + "&code=" + tokens.opaque());
            assertFalse(next.contains("error"));
            csrf();
            return request("/auth/me", null, 200).get("id").asLong();
        }

        void csrf() throws Exception { csrf = request("/auth/csrf", null, 200).get("token").asText(); }

        void deleteAccount() throws Exception {
            csrf();
            var target = URI.create("http://127.0.0.1:" + port + "/api/account");
            var request = HttpRequest.newBuilder(target).DELETE().header("X-XSRF-TOKEN", csrf)
                    .timeout(Duration.ofSeconds(10)).build();
            assertEquals(200, http.send(request, HttpResponse.BodyHandlers.discarding()).statusCode());
        }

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

    @Test void githubWebBindingsPreserveOwnerAndDataOnBothMobileChannels() throws Exception {
        Browser web = new Browser(), other = new Browser(), app = new Browser();
        long owner = web.github("7001");
        assertNotEquals(owner, other.github("7002"));
        assertTrue(web.request("/account/identities", null, 200).get("recent").asBoolean());
        db.update("INSERT INTO repositories(id,full_name,name,owner) VALUES (71,'demo/notes','notes','demo')");
        db.update("INSERT INTO favorites(user_id,repo_id,full_name) VALUES (?,71,'demo/notes')", owner);
        db.update("INSERT INTO conversations(user_id,mode,title) VALUES (?,'chat','demo')", owner);
        db.update("INSERT INTO usage_daily(user_id,day,chat_count) VALUES (?,CURRENT_DATE,3)", owner);
        String phone = number(70);
        var sent = web.request("/account/phone/send", Map.of("phoneE164", phone), 202);
        web.request("/account/phone/bind", Map.of("challengeId", sent.get("challengeId").asText(),
                "code", last.get()), 204);
        resetCooldown(phone);
        app.csrf();
        app.request("/auth/phone/verify", app.challenge(phone), 200);
        assertEquals(owner, app.request("/auth/me", null, 200).get("id").asLong());
        assertTrue(app.request("/favorites/status?fullName=demo%2Fnotes", null, 200).get("favorited").asBoolean());
        assertEquals(1, app.request("/conversations", null, 200).get("total").asInt());
        assertEquals(web.request("/quota", null, 200), app.request("/quota", null, 200));
        resetCooldown(phone);
        sent = other.request("/account/phone/send", Map.of("phoneE164", phone), 202);
        other.request("/account/phone/bind", Map.of("challengeId", sent.get("challengeId").asText(),
                "code", last.get()), 409);

        Browser mobile = new Browser();
        mobile.csrf();
        when(wechat.exchange(anyString())).thenReturn(tokens.opaque());
        var transfer = web.request("/account/wechat/pair/start", Map.of(), 200);
        var input = Map.of("pairingCode", transfer.get("pairingCode").asText());
        var start = mobile.request("/auth/wechat/pair/start", input, 200);
        mobile.request("/auth/wechat/pair/start", input, 400);
        var grant = Map.of("code", tokens.opaque(), "state", start.get("state").asText());
        mobile.request("/auth/wechat/exchange", grant, 400);
        var proof = mobile.request("/auth/wechat/pair/exchange", grant, 200);
        mobile.request("/auth/me", null, 401);
        var confirm = Map.of("pairingCode", proof.get("pairingCode").asText());
        other.request("/account/wechat/pair/confirm", confirm, 400);
        web.request("/account/wechat/pair/confirm", confirm, 204);
        web.request("/account/wechat/pair/confirm", confirm, 400);
        mobile.request("/auth/wechat/exchange",
                Map.of("code", tokens.opaque(), "state", startWechat(mobile, false)), 200);
        assertEquals(owner, mobile.request("/auth/me", null, 200).get("id").asLong());
        assertEquals(3, web.request("/account/identities", null, 200).get("providers").size());
        assertEquals(1, other.request("/account/identities", null, 200).get("providers").size());
    }

    private long seedAccountData(long owner, long survivor) {
        db.update("INSERT INTO repositories(id,full_name,name,owner) VALUES (81,'demo/delete','delete','demo')");
        db.update("INSERT INTO favorites(user_id,repo_id,full_name) VALUES (?,81,'demo/delete'),(?,81,'demo/delete')",
                owner, survivor);
        db.update("INSERT INTO ideas(user_id,raw_text,structured) VALUES (?,'sample','{}')", owner);
        db.update("INSERT INTO conversations(user_id,mode) VALUES (?,'chat')", owner);
        long conversation = db.queryForObject("SELECT id FROM conversations WHERE user_id=?", Long.class, owner);
        db.update("INSERT INTO messages(conversation_id,role,content) VALUES (?,'user','sample')", conversation);
        db.update("INSERT INTO comparisons(user_id,repo_keys,schema_version,result,cache_key,share_token) "
                + "VALUES (?,'demo/delete','v1','{}','sample','sample-share')", owner);
        db.update("INSERT INTO user_profiles(user_id) VALUES (?)", owner);
        db.update("INSERT INTO usage_daily(user_id,day,chat_count) VALUES (?,CURRENT_DATE,2)", owner);
        db.update("INSERT INTO quota_ledger(idem_key,user_id,kind,day,state,created_at,updated_at) "
                + "VALUES ('sample',?,'chat',CURRENT_DATE,'committed',NOW(),NOW())", owner);
        return conversation;
    }

    private void assertOldSessionsRejected(List<String> originalCookies) throws Exception {
        var client = HttpClient.newHttpClient();
        for (String cookie : originalCookies) {
            for (String path : List.of("/auth/me", "/favorites", "/conversations", "/comparisons",
                    "/quota", "/internal/auth/session")) {
                var target = URI.create("http://127.0.0.1:" + port + "/api" + path);
                var request = HttpRequest.newBuilder(target).header("Cookie", "GS_SESSION=" + cookie)
                        .timeout(Duration.ofSeconds(10)).build();
                var response = client.send(request, HttpResponse.BodyHandlers.ofString());
                assertEquals(401, response.statusCode(), path);
                assertTrue(response.headers().firstValue("X-User-Id").isEmpty());
                var body = json.readTree(response.body());
                assertEquals("unauthorized", body.path("code").asText());
                assertFalse(body.has("nickname") || body.has("userId") || body.has("quota"));
            }
        }
    }

    @Test void deletingOnMobileRevokesBothChannelsAndCleansOnlyThatAccount() throws Exception {
        Browser app = new Browser(), web = new Browser(), other = new Browser();
        long owner = web.github("8001");
        long survivor = other.github("8002"); // Same synthetic GitHub login, different business user.
        assertNotEquals(owner, survivor);
        when(wechat.exchange(anyString())).thenReturn(tokens.opaque());
        web.request("/account/wechat/bind", Map.of("state", startWechat(web, true), "code", tokens.opaque()), 204);
        app.csrf();
        app.request("/auth/wechat/exchange", Map.of("state", startWechat(app, false), "code", tokens.opaque()), 200);
        assertEquals(owner, app.request("/auth/me", null, 200).get("id").asLong());
        assertEquals(owner, web.request("/internal/auth/session", null, 200).get("userId").asLong());
        assertEquals(2, db.queryForObject("SELECT COUNT(*) FROM user_identities WHERE user_id=?", Integer.class, owner));
        long conversation = seedAccountData(owner, survivor);
        var publicClient = new Browser();
        publicClient.request("/comparisons/share/sample-share", null, 200);

        String index = BusinessPrincipal.sessionName(owner);
        var existing = sessions.findByPrincipalName(index);
        assertEquals(2, existing.size());
        var originalCookies = List.of(app.session(), web.session());
        app.deleteAccount();
        // Check proactive server-side revocation before either device can trigger the fallback.
        assertTrue(sessions.findByPrincipalName(index).isEmpty());
        for (String id : existing.keySet()) assertTrue(sessions.findById(id) == null);
        assertOldSessionsRejected(originalCookies);
        for (String table : List.of("user_identities", "favorites", "ideas", "conversations",
                "comparisons", "user_profiles", "usage_daily", "quota_ledger")) {
            assertEquals(0, db.queryForObject("SELECT COUNT(*) FROM " + table + " WHERE user_id=?",
                    Integer.class, owner), table);
        }
        assertEquals(0, db.queryForObject("SELECT COUNT(*) FROM users WHERE id=?", Integer.class, owner));
        assertEquals(0, db.queryForObject("SELECT COUNT(*) FROM messages WHERE conversation_id=?", Integer.class, conversation));
        publicClient.request("/comparisons/share/sample-share", null, 404);
        assertEquals(survivor, other.request("/auth/me", null, 200).get("id").asLong());
        assertEquals(survivor, other.request("/internal/auth/session", null, 200).get("userId").asLong());
        assertEquals(1, other.request("/favorites", null, 200).get("total").asInt());
        other.request("/quota", null, 200);
    }

    @Test void rolledBackDeletionPreservesIdentityAndSession() throws Exception {
        var web = new Browser();
        long owner = web.github("8004");
        transactions.executeWithoutResult(status -> {
            accounts.delete(owner);
            assertEquals(0, db.queryForObject("SELECT COUNT(*) FROM users WHERE id=?", Integer.class, owner));
            status.setRollbackOnly();
        });
        assertEquals(1, sessions.findByPrincipalName(BusinessPrincipal.sessionName(owner)).size());
        assertEquals(owner, web.request("/auth/me", null, 200).get("id").asLong());
        assertEquals(1, web.request("/account/identities", null, 200).get("providers").size());
    }

    @Test void missingUserInvalidatesSurvivingSessionsEvenWithoutDeletionEvent() throws Exception {
        Browser first = new Browser(), second = new Browser();
        long owner = first.github("8003");
        assertEquals(owner, second.github("8003"));
        db.update("DELETE FROM users WHERE id=?", owner);
        String index = BusinessPrincipal.sessionName(owner);
        assertEquals(2, sessions.findByPrincipalName(index).size());
        first.request("/internal/auth/session", null, 401);
        assertEquals(1, sessions.findByPrincipalName(index).size());
        second.request("/auth/me", null, 401);
        assertTrue(sessions.findByPrincipalName(index).isEmpty());
    }

    @Test void tiedRepositoriesAcrossPagesKeepExactOrderOnMysql() throws Exception {
        for (int id : List.of(107, 103, 105, 102, 101, 106, 104)) {
            db.update("INSERT INTO repositories(id,full_name,name,owner,category,stars,forks,heat_score,pushed_at,created_at) "
                    + "VALUES (?,?,?,'page','tie',5,3,7,NULL,'2025-01-01')", id, "page/r" + id, "r" + id);
        }
        var guest = new Browser();
        for (String sort : List.of("stars", "forks", "pushedAt", "pushed", "created", "active", "heat")) {
            for (String order : List.of("asc", "desc")) {
                var ids = new ArrayList<Integer>();
                for (int page = 1; page <= 3; page++) {
                    var response = guest.request("/repos?category=tie&size=3&page=" + page
                            + "&sort=" + sort + "&order=" + order, null, 200);
                    assertEquals(7, response.path("total").asInt());
                    response.path("items").forEach(repo -> ids.add(repo.path("id").asInt()));
                }
                assertEquals(order.equals("asc") ? List.of(101, 102, 103, 104, 105, 106, 107)
                        : List.of(107, 106, 105, 104, 103, 102, 101), ids, sort + " " + order);
            }
        }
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
