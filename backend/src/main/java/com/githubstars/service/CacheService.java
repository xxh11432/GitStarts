package com.githubstars.service;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.data.redis.core.StringRedisTemplate;
import com.githubstars.config.CatalogProperties;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.util.Optional;

@Service
public class CacheService {

    private final StringRedisTemplate redis;
    private final ObjectMapper objectMapper;

    private final String prefix;

    public CacheService(StringRedisTemplate redis, ObjectMapper objectMapper, CatalogProperties catalog) {
        this.prefix = catalog.cachePrefix() + ":" + catalog.activeVersion()
                + (catalog.filterInCatalog() ? ":active:" : ":all:");
        this.redis = redis;
        this.objectMapper = objectMapper;
    }

    /** Pin a read and its eventual write to the same generation, including during a refresh. */
    public String catalogKey(String key) {
        String generation = redis.opsForValue().get(prefix + "generation");
        return (generation == null ? "0" : generation) + ":" + key;
    }

    public void invalidateCatalog() {
        redis.opsForValue().increment(prefix + "generation");
    }

    public <T> Optional<T> get(String key, Class<T> type) {
        String json = redis.opsForValue().get(prefix + key);
        if (json == null) {
            return Optional.empty();
        }
        try {
            return Optional.of(objectMapper.readValue(json, type));
        } catch (Exception e) {
            return Optional.empty();
        }
    }

    public <T> Optional<T> get(String key, TypeReference<T> type) {
        String json = redis.opsForValue().get(prefix + key);
        if (json == null) {
            return Optional.empty();
        }
        try {
            return Optional.of(objectMapper.readValue(json, type));
        } catch (Exception e) {
            return Optional.empty();
        }
    }

    public void set(String key, Object value, Duration ttl) {
        try {
            redis.opsForValue().set(prefix + key, objectMapper.writeValueAsString(value), ttl);
        } catch (Exception ignored) {
        }
    }
}
