package com.githubstars.auth;

/** Provider exchange. The only usable result is a verified OpenID for this mobile AppID. */
public interface WechatClient {
    String appId();
    String exchange(String code);
}
