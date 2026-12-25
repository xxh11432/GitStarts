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

    public static String normalizeEmail(String value) {
        String email = value == null ? "" : value.trim();
        int at = email.indexOf('@');
        if (email.length() > 254 || at < 1 || at > 64 || email.contains("..")) {
            throw new IllegalArgumentException("请输入有效邮箱");
        }
        String local = email.substring(0, at);
        String domain = email.substring(at + 1);
        if (local.startsWith(".") || local.endsWith(".")
                || !local.matches("[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+")
                || !domain.matches("([A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?[.])+[A-Za-z]{2,63}")) {
            throw new IllegalArgumentException("请输入有效邮箱");
        }
        return local + "@" + domain.toLowerCase(java.util.Locale.ROOT);
    }

    public IdentityKey email(String address) {
        return protect("email", "email", normalizeEmail(address));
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
