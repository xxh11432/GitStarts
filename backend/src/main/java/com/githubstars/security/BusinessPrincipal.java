package com.githubstars.security;

import java.io.Serializable;

/** Only the database user ID owns application data. Provider claims stay out of controllers. */
public interface BusinessPrincipal extends Serializable {
    /** Spring Session 的 principal 索引必须跨登录渠道稳定，且不包含第三方标识。 */
    static String sessionName(Long userId) { return "user:" + userId; }

    Long getUserId();
    String getNickname();
    String getAvatarUrl();
}
