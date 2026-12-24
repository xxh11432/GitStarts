package com.githubstars.auth;

import com.fasterxml.jackson.databind.ObjectMapper;
import okhttp3.HttpUrl;
import okhttp3.OkHttpClient;
import okhttp3.Request;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.time.Duration;

@Component
public final class OfficialWechatClient implements WechatClient {
    private static final int MAX_RESPONSE = 16 * 1024;
    private final ObjectMapper json;
    private final String id;
    private final String secret;
    private final OkHttpClient http = new OkHttpClient.Builder()
            .connectTimeout(Duration.ofSeconds(4)).callTimeout(Duration.ofSeconds(10))
            .retryOnConnectionFailure(false).followRedirects(false).followSslRedirects(false).build();

    public OfficialWechatClient(ObjectMapper json, @Value("${app.wechat.app-id:}") String id,
                                @Value("${app.wechat.app-secret:}") String secret) {
        this.json = json;
        this.id = id;
        this.secret = secret;
    }

    @Override public String appId() {
        if (!id.matches("[A-Za-z0-9_-]{1,128}") || secret.isBlank()) throw AuthFailure.wechat();
        return id;
    }

    @Override public String exchange(String code) {
        HttpUrl url = new HttpUrl.Builder().scheme("https").host("api.weixin.qq.com")
                .addPathSegments("sns/oauth2/access_token")
                .addQueryParameter("appid", appId()).addQueryParameter("secret", secret)
                .addQueryParameter("code", code).addQueryParameter("grant_type", "authorization_code")
                .build();
        Request request = new Request.Builder().url(url).header("Cache-Control", "no-store").build();
        try (var response = http.newCall(request).execute()) {
            if (!response.isSuccessful() || response.body() == null) throw AuthFailure.wechat();
            return verifiedOpenId(response.body().byteStream().readNBytes(MAX_RESPONSE + 1));
        } catch (AuthFailure failure) {
            throw failure;
        } catch (IOException | RuntimeException ignored) {
            // Do not retain an exception which may include a credential-bearing URL.
            throw AuthFailure.wechat();
        }
    }

    String verifiedOpenId(byte[] bytes) {
        if (bytes.length == 0 || bytes.length > MAX_RESPONSE) throw AuthFailure.wechat();
        try {
            var data = json.readTree(bytes);
            int error = data.has("errcode") ? data.path("errcode").asInt(-1) : 0;
            if (error == 40029 || error == 40163) throw AuthFailure.invalid();
            if (error != 0 || !data.path("access_token").isTextual() || data.path("access_token").asText().isBlank()
                    || !data.path("openid").isTextual()
                    || !data.path("openid").asText().matches("[A-Za-z0-9_-]{1,128}")) {
                throw AuthFailure.wechat();
            }
            return data.path("openid").asText();
        } catch (IOException ignored) {
            throw AuthFailure.wechat();
        }
    }
}
