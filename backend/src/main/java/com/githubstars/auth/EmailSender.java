package com.githubstars.auth;

/** Implementations must not log payloads or retry uncertain outcomes. */
public interface EmailSender {
    enum Result { ACCEPTED, REJECTED, UNKNOWN }

    boolean configured();
    Result send(String email, String code, int minutes);
}
