package com.githubstars.auth;

import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

import java.nio.charset.StandardCharsets;
import java.util.Map;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.*;

class OfficialWechatClientTest {
    private final ObjectMapper json = new ObjectMapper();
    private final OfficialWechatClient client = new OfficialWechatClient(json, "", "");

    @Test void missingCredentialsFailBeforeNetwork() {
        assertEquals(503, assertThrows(AuthFailure.class, client::appId).status());
    }

    @Test void extractsOnlyTheVerifiedIdentifier() throws Exception {
        String id = UUID.randomUUID().toString();
        byte[] response = json.writeValueAsBytes(Map.of("access_token", UUID.randomUUID().toString(),
                "openid", id, "scope", "snsapi_userinfo", "unionid", UUID.randomUUID().toString()));
        assertTrue(id.equals(client.verifiedOpenId(response)));
    }

    @Test void providerAndMalformedResponsesAreSanitized() throws Exception {
        for (int code : new int[]{40029, 40163, 40013, -1}) {
            byte[] body = json.writeValueAsBytes(Map.of("errcode", code, "errmsg", "private provider error"));
            var failure = assertThrows(AuthFailure.class, () -> client.verifiedOpenId(body));
            assertEquals(code == 40029 || code == 40163 ? 400 : 503, failure.status());
            assertFalse(failure.getMessage().contains("private"));
        }
        for (String data : new String[]{"", "{}", "null", "<html>", "x".repeat(17_000)}) {
            assertThrows(AuthFailure.class, () -> client.verifiedOpenId(data.getBytes(StandardCharsets.UTF_8)));
        }
        assertThrows(AuthFailure.class, () -> client.verifiedOpenId(
                json.writeValueAsBytes(Map.of("openid", UUID.randomUUID().toString()))));
    }
}
