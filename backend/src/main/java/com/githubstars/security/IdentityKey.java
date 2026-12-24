package com.githubstars.security;

/** Only produced from a trusted provider response or a verified challenge, never an API input. */
public record IdentityKey(String provider, String issuer, String uid, String encryptedUid) {
    public IdentityKey {
        if (provider == null || issuer == null || uid == null || uid.isBlank()
                || issuer.isBlank() || issuer.length() > 128 || uid.length() > 128) {
            throw new IllegalArgumentException("无效身份");
        }
        boolean valid = switch (provider) {
            case "github" -> "github.com".equals(issuer) && uid.matches("[0-9]{1,64}") && encryptedUid == null;
            case "phone" -> "e164".equals(issuer) && protectedUid(uid, encryptedUid);
            case "wechat" -> issuer.matches("[A-Za-z0-9_-]{1,128}") && protectedUid(uid, encryptedUid);
            default -> false;
        };
        if (!valid) throw new IllegalArgumentException("无效身份");
    }

    public static IdentityKey github(String providerId) {
        return new IdentityKey("github", "github.com", providerId, null);
    }

    private static boolean protectedUid(String uid, String encrypted) {
        return uid.matches("[a-f0-9]{64}") && encrypted != null
                && !encrypted.isBlank() && encrypted.length() <= 512;
    }

    @Override public String toString() { return "IdentityKey[" + provider + "]"; }
}
