package com.githubstars.auth;

import com.githubstars.security.IdentityKey;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.data.redis.core.script.DefaultRedisScript;
import org.springframework.stereotype.Component;

import java.util.List;

@Component
public final class RedisAuthStore implements AuthStore {
    private static final String BASE = "gs:{mobile-auth}:";
    // Check all quotas before touching any of them. A failed or uncertain send still costs one attempt.
    private static final DefaultRedisScript<Long> RESERVE = new DefaultRedisScript<>("""
            if redis.call('exists',KEYS[1]) == 1 then return -1 end
            local limits = {1,5,20,10,100,3000}
            local windows = {60,3600,3600,3600,60,86400}
            local delay = 0
            for i = 2,7 do
              if tonumber(redis.call('get', KEYS[i]) or '0') >= limits[i-1] then
                delay = math.max(delay,redis.call('ttl',KEYS[i]),1)
              end
            end
            if delay > 0 then return delay end
            for i = 2,7 do
              if redis.call('incr',KEYS[i]) == 1 then redis.call('expire',KEYS[i],windows[i-1]) end
            end
            redis.call('hset',KEYS[1],'scope',ARGV[1],'proof',ARGV[2],'identity',ARGV[3],
                       'remaining',5,'activeKey',ARGV[4],'ready',0)
            redis.call('expire',KEYS[1],60)
            return 0
            """, Long.class);

    private static final DefaultRedisScript<Long> ACTIVATE = new DefaultRedisScript<>("""
            if redis.call('hget',KEYS[1],'ready') ~= '0' then return 0 end
            local old = redis.call('get',KEYS[2])
            if old then redis.call('del',old) end
            redis.call('set',KEYS[2],KEYS[1],'EX',300)
            redis.call('hset',KEYS[1],'ready',1)
            redis.call('expire',KEYS[1],300)
            return 1
            """, Long.class);

    private static final DefaultRedisScript<String> VERIFY = new DefaultRedisScript<>("""
            local data = redis.call('hmget',KEYS[1],'scope','proof','ready','activeKey','identity')
            if data[1] ~= ARGV[1] or data[3] ~= '1' or redis.call('get',data[4]) ~= KEYS[1] then
              return nil
            end
            if data[2] ~= ARGV[2] then
              if redis.call('hincrby',KEYS[1],'remaining',-1) <= 0 then
                redis.call('del',KEYS[1],data[4])
              end
              return nil
            end
            redis.call('del',KEYS[1],data[4])
            return data[5]
            """, String.class);

    private static final DefaultRedisScript<String> CONSUME = new DefaultRedisScript<>("""
            local value = redis.call('get', KEYS[1])
            if not value or string.sub(value,1,#ARGV[1]) ~= ARGV[1] then return nil end
            redis.call('del',KEYS[1])
            return string.sub(value,#ARGV[1]+1)
            """, String.class);

    private final StringRedisTemplate redis;
    private final AuthTokens tokens;

    public RedisAuthStore(StringRedisTemplate redis, AuthTokens tokens) {
        this.redis = redis;
        this.tokens = tokens;
    }

    private static String challenge(String id) { return BASE + "email:" + id; }
    private static String active(Challenge c) { return BASE + "active:" + c.purpose() + ":" + c.address(); }

    @Override public void reserve(Challenge c) {
        Long delay = redis.execute(RESERVE, List.of(challenge(c.id()), BASE + "cool:" + c.address(),
                BASE + "address:" + c.address(), BASE + "source:" + c.source(), BASE + "device:" + c.device(),
                BASE + "minute", BASE + "day"), c.scope(), c.proof(), tokens.serialize(c.identity()), active(c));
        if (delay == null || delay < 0) throw AuthFailure.unavailable();
        if (delay > 0) throw AuthFailure.limited(delay.intValue());
    }

    @Override public void abandon(String id) { redis.delete(challenge(id)); }

    @Override public void activate(Challenge c) {
        Long result = redis.execute(ACTIVATE, List.of(challenge(c.id()), active(c)));
        if (!Long.valueOf(1L).equals(result)) throw AuthFailure.email(60);
    }

    @Override public IdentityKey verify(String id, String scope, String proof) {
        return tokens.parse(redis.execute(VERIFY, List.of(challenge(id)), scope, proof));
    }

    @Override public void issue(String purpose, String token, String scope, String payload, int ttl) {
        Boolean ok = redis.opsForValue().setIfAbsent(BASE + purpose + ":" + token,
                scope + ":" + payload, java.time.Duration.ofSeconds(ttl));
        if (!Boolean.TRUE.equals(ok)) throw AuthFailure.invalid();
    }

    @Override public String consume(String purpose, String token, String scope) {
        String result = redis.execute(CONSUME, List.of(BASE + purpose + ":" + token), scope + ":");
        if (result == null) throw AuthFailure.invalid();
        return result;
    }
}
