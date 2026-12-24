package com.githubstars.security;

import org.junit.jupiter.api.Test;

import javax.crypto.Cipher;
import javax.crypto.spec.GCMParameterSpec;
import javax.crypto.spec.SecretKeySpec;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.Base64;
import java.util.UUID;

import static org.junit.jupiter.api.Assertions.*;

class IdentityProtectionTest {
    private final String lookup = key();
    private final String data = key();
    private final IdentityProtection protection = new IdentityProtection(lookup, data);

    private static String key() {
        byte[] bytes = new byte[32];
        new SecureRandom().nextBytes(bytes);
        return Base64.getEncoder().encodeToString(bytes);
    }

    @Test void phoneUsesCanonicalLookupAndRandomAuthenticatedEncryption() throws Exception {
        String local = "13" + "0".repeat(9);
        IdentityKey a = protection.phone(local);
        IdentityKey b = protection.phone("+86" + local);
        assertEquals(a.uid(), b.uid());
        assertNotEquals(a.encryptedUid(), b.encryptedUid());
        assertFalse(a.toString().contains(local));
        assertFalse(a.uid().contains(local));
        byte[] envelope = Base64.getDecoder().decode(a.encryptedUid());
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE, new SecretKeySpec(Base64.getDecoder().decode(data), "AES"),
                new GCMParameterSpec(128, envelope, 0, 12));
        cipher.updateAAD(("phone:e164:" + a.uid()).getBytes(StandardCharsets.UTF_8));
        assertTrue(new String(cipher.doFinal(envelope, 12, envelope.length - 12),
                StandardCharsets.UTF_8).equals("+86" + local));
    }

    @Test void appIdAndOpenIdAreBothCaseSensitiveAndScoped() {
        String opaque = UUID.randomUUID().toString();
        IdentityKey original = protection.wechat("appA", opaque);
        assertNotEquals(original.uid(), protection.wechat("appB", opaque).uid());
        assertNotEquals(original.uid(), protection.wechat("appA", opaque + "Z").uid());
        assertNotEquals(original.uid(), protection.wechat("appa", opaque).uid());
        assertFalse(original.toString().contains(opaque));
    }

    @Test void invalidConfigurationFailsClosedWithoutAffectingGitHub() {
        for (String bad : new String[]{"", "malformed", lookup}) {
            var invalid = new IdentityProtection(lookup, bad);
            assertFalse(invalid.available());
            assertThrows(IllegalStateException.class, () -> invalid.wechat("app", "opaque"));
        }
        assertEquals("github.com", IdentityKey.github("101").issuer());
        assertThrows(IllegalArgumentException.class, () -> IdentityKey.github("name"));
        for (String bad : new String[]{"", "+01", "+861", "+86arbitrary", "11" + "0".repeat(9)}) {
            assertThrows(IllegalArgumentException.class, () -> IdentityProtection.normalizePhone(bad));
        }
    }
}
