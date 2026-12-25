package com.githubstars.security;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.githubstars.mapper.UserMapper;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.http.MediaType;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.authentication.logout.SecurityContextLogoutHandler;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.Map;

/** 覆盖旧版无索引会话、并发写回和撤销失败的会话，包括网关的内部会话校验。 */
final class AccountSessionFilter extends OncePerRequestFilter {
    private final UserMapper users;
    private final ObjectMapper json;
    private final SecurityContextLogoutHandler logout = new SecurityContextLogoutHandler();

    AccountSessionFilter(UserMapper users, ObjectMapper json) {
        this.users = users;
        this.json = json;
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response,
                                    FilterChain chain) throws ServletException, IOException {
        var auth = SecurityContextHolder.getContext().getAuthentication();
        if (auth != null && auth.isAuthenticated() && auth.getPrincipal() instanceof BusinessPrincipal principal
                && (principal.getUserId() == null || !users.existsById(principal.getUserId()))) {
            logout.logout(request, response, auth);
            response.setStatus(HttpServletResponse.SC_UNAUTHORIZED);
            response.setContentType(MediaType.APPLICATION_JSON_VALUE);
            json.writeValue(response.getOutputStream(), Map.of("code", "unauthorized", "message", "请先登录"));
            return;
        }
        chain.doFilter(request, response);
    }
}
