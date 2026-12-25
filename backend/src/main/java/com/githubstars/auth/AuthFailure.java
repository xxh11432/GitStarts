package com.githubstars.auth;

public final class AuthFailure extends RuntimeException {
    private final int status;
    private final String code;
    private final int retryAfter;

    private AuthFailure(int status, String code, String message, int retryAfter) {
        super(message);
        this.status = status;
        this.code = code;
        this.retryAfter = retryAfter;
    }

    public int status() { return status; }
    public String code() { return code; }
    public int retryAfter() { return retryAfter; }

    public static AuthFailure invalid() {
        return new AuthFailure(400, "invalid_input", "验证信息有误或已过期，请重新获取", 0);
    }

    public static AuthFailure limited(int seconds) {
        return new AuthFailure(429, "rate_limited", "操作过于频繁，请稍后重试", Math.max(1, seconds));
    }

    public static AuthFailure unavailable() {
        return new AuthFailure(503, "auth_unavailable", "登录服务暂时不可用", 0);
    }

    public static AuthFailure github() {
        return new AuthFailure(503, "github_unavailable", "GitHub 授权暂时不可用，请稍后再试", 0);
    }

    public static AuthFailure email(int seconds) {
        return new AuthFailure(503, "email_unavailable", "暂时无法发送邮件，请稍后再试", seconds);
    }

    public static AuthFailure authenticate() {
        return new AuthFailure(403, "recent_auth_required", "请先重新验证当前账号", 0);
    }

    public static AuthFailure signedIn() {
        return new AuthFailure(409, "already_authenticated", "已登录，请先核对当前账号", 0);
    }
}
