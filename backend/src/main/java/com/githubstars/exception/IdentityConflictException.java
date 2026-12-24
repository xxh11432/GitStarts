package com.githubstars.exception;

/** Deliberately does not say which account owns an identifier. */
public final class IdentityConflictException extends RuntimeException {
    public IdentityConflictException() {
        super("登录方式已绑定，请使用原账号或联系支持");
    }
}
