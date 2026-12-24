package com.githubstars.auth;

import com.tencentcloudapi.common.Credential;
import com.tencentcloudapi.common.profile.ClientProfile;
import com.tencentcloudapi.common.profile.HttpProfile;
import com.tencentcloudapi.sms.v20210111.SmsClient;
import com.tencentcloudapi.sms.v20210111.models.SendSmsRequest;
import com.tencentcloudapi.sms.v20210111.models.SendSmsResponse;
import com.tencentcloudapi.sms.v20210111.models.SendStatus;
import okhttp3.OkHttpClient;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.util.stream.Stream;

@Component
public final class TencentSmsSender implements SmsSender {
    private final String appId;
    private final String sign;
    private final String template;
    private final SmsClient client;

    @Autowired
    public TencentSmsSender(@Value("${app.sms.secret-id:}") String id,
                            @Value("${app.sms.secret-key:}") String secret,
                            @Value("${app.sms.app-id:}") String appId,
                            @Value("${app.sms.sign-name:}") String sign,
                            @Value("${app.sms.template-id:}") String template,
                            @Value("${app.sms.region:}") String region) {
        this(Stream.of(id, secret, appId, sign, template, region).anyMatch(String::isBlank)
                ? null : client(id, secret, region), appId, sign, template);
    }

    TencentSmsSender(SmsClient client, String appId, String sign, String template) {
        this.client = client;
        this.appId = appId;
        this.sign = sign;
        this.template = template;
    }

    private static SmsClient client(String id, String secret, String region) {
        HttpProfile http = new HttpProfile();
        http.setHttpClient(new OkHttpClient.Builder()
                .retryOnConnectionFailure(false).followRedirects(false).followSslRedirects(false)
                .connectTimeout(Duration.ofSeconds(4)).callTimeout(Duration.ofSeconds(10)).build());
        ClientProfile profile = new ClientProfile();
        profile.setDebug(false);
        profile.setHttpProfile(http);
        return new SmsClient(new Credential(id, secret), region, profile);
    }

    @Override public boolean configured() { return client != null; }

    @Override public Result send(String phone, String code, int minutes) {
        if (!configured()) return Result.REJECTED;
        SendSmsRequest request = new SendSmsRequest();
        request.setSmsSdkAppId(appId);
        request.setPhoneNumberSet(new String[]{phone});
        request.setSignName(sign);
        request.setTemplateId(template);
        request.setTemplateParamSet(new String[]{code, Integer.toString(minutes)});
        try {
            SendSmsResponse response = client.SendSms(request);
            SendStatus[] rows = response == null ? null : response.getSendStatusSet();
            if (rows == null || rows.length != 1 || rows[0] == null
                    || !phone.equals(rows[0].getPhoneNumber())) return Result.UNKNOWN;
            return "Ok".equals(rows[0].getCode()) ? Result.ACCEPTED : Result.REJECTED;
        } catch (Exception ignored) {
            return Result.UNKNOWN;
        }
    }
}
