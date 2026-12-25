package com.githubstars.controller;

import com.githubstars.auth.AuthFailure;
import com.githubstars.exception.IdentityConflictException;
import org.springframework.core.Ordered;
import org.springframework.core.annotation.Order;
import org.springframework.http.CacheControl;
import org.springframework.http.HttpHeaders;
import org.springframework.http.ResponseEntity;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.Map;

/** Do not serialize or log request bodies, provider errors, raw SQL or token parsing failures. */
@Order(Ordered.HIGHEST_PRECEDENCE)
@RestControllerAdvice(assignableTypes = {EmailController.class, GithubMobileController.class, BindingController.class})
public class MobileAuthErrors {
    @ExceptionHandler(Exception.class)
    public ResponseEntity<Map<String, Object>> handle(Exception error) {
        if (error instanceof IdentityConflictException conflict) {
            return reply(409, "identity_conflict", conflict.getMessage(), 0);
        }
        AuthFailure failure = error instanceof AuthFailure f ? f :
                error instanceof IllegalArgumentException || error instanceof HttpMessageNotReadableException
                        ? AuthFailure.invalid() : AuthFailure.unavailable();
        return reply(failure.status(), failure.code(), failure.getMessage(), failure.retryAfter());
    }

    private ResponseEntity<Map<String, Object>> reply(int status, String code, String message, int seconds) {
        var response = ResponseEntity.status(status).cacheControl(CacheControl.noStore());
        Map<String, Object> data = new LinkedHashMap<>();
        data.put("timestamp", Instant.now().toString());
        data.put("status", status);
        data.put("code", code);
        data.put("message", message);
        if (seconds > 0) {
            data.put("retryAfter", seconds);
            response.header(HttpHeaders.RETRY_AFTER, Integer.toString(seconds));
        }
        return response.body(data);
    }
}
