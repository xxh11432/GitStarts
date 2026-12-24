package com.githubstars.security;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import javax.crypto.Cipher;
import javax.crypto.Mac;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.SecureRandom;
import java.util.Arrays;
import java.util.Base64;
import java.util.HexFormat;

/** Separate stable lookup and encryption keys. An unconfigured installation still supports GitHub. */
@Component
public final class IdentityProtection {
    private final SecureRandom random = new SecureRandom();
    private final byte[] lookup;
    private final byte[] encryption;

    public IdentityProtection(@Value("${app.identity.lookup-key:}") String lookupKey,
                              @Value("${app.identity.data-key:}") String dataKey) {
        lookup = key(lookupKey);
        encryption = key(dataKey);
    }

    private static byte[] key(String text) {
        try {
            byte[] key = Base64.getDecoder().decode(text);
            return key.length == 32 ? key : null;
        } catch (IllegalArgumentException ignored) {
            return null;
        }
    }

    public boolean available() {
        return lookup != null && encryption != null && !Arrays.equals(lookup, encryption);
    }

    public static String normalizePhone(String number) {
        String phone = number == null ? "" : number.strip();
        if (phone.matches("1[3-9][0-9]{9}")) phone = "+86" + phone;
        if (!phone.matches("[+][1-9][0-9]{7,14}") ||
                (phone.startsWith("+86") && !phone.matches("[+]861[3-9][0-9]{9}"))) {
            throw new IllegalArgumentException("请输入有效手机号");
        }
        return phone;
    }

    public IdentityKey phone(String number) {
        return protect("phone", "e164", normalizePhone(number));
    }

    public IdentityKey wechat(String appId, String openId) {
        if (appId == null || !appId.matches("[A-Za-z0-9_-]{1,128}") ||
                openId == null || !openId.matches("[A-Za-z0-9_-]{1,128}")) {
            throw new IllegalArgumentException("无效微信身份");
        }
        return protect("wechat", appId, openId);
    }

    public String tag(String domain, String... fields) {
        if (!available()) throw new IllegalStateException("身份保护密钥不可用");
        try {
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec(lookup, "HmacSHA256"));
            mac.update(domain.getBytes(StandardCharsets.UTF_8));
            mac.update((byte) 0);
            for (String field : fields) {
                byte[] bytes = field.getBytes(StandardCharsets.UTF_8);
                mac.update(ByteBuffer.allocate(4).putInt(bytes.length).array());
                mac.update(bytes);
            }
            return HexFormat.of().formatHex(mac.doFinal());
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException("身份标识生成失败");
        }
    }

    private IdentityKey protect(String provider, String issuer, String value) {
        String uid = tag("identity", provider, issuer, value);
        try {
            byte[] iv = new byte[12];
            random.nextBytes(iv);
            Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
            cipher.init(Cipher.ENCRYPT_MODE, new SecretKeySpec(encryption, "AES"), new GCMParameterSpec(128, iv));
            cipher.updateAAD((provider + ":" + issuer + ":" + uid).getBytes(StandardCharsets.UTF_8));
            byte[] ciphertext = cipher.doFinal(value.getBytes(StandardCharsets.UTF_8));
            byte[] envelope = ByteBuffer.allocate(iv.length + ciphertext.length).put(iv).put(ciphertext).array();
            return new IdentityKey(provider, issuer, uid, Base64.getEncoder().encodeToString(envelope));
        } catch (GeneralSecurityException e) {
            throw new IllegalStateException("身份保护失败");
        }
    }
}
