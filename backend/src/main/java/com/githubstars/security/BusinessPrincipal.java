package com.githubstars.security;

import java.io.Serializable;

/** Only the database user ID owns application data. Provider claims stay out of controllers. */
public interface BusinessPrincipal extends Serializable {
    Long getUserId();
    String getNickname();
    String getAvatarUrl();
}
