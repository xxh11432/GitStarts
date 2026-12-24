package com.githubstars.auth;

/** Implementations must not log payloads or retry uncertain outcomes. */
public interface SmsSender {
    enum Result { ACCEPTED, REJECTED, UNKNOWN }

    boolean configured();
    Result send(String phone, String code, int minutes);
}
