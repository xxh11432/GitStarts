package com.githubstars.service;

import com.baomidou.mybatisplus.core.conditions.update.LambdaUpdateWrapper;
import com.githubstars.entity.Repository;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.LocalDateTime;
import java.util.HexFormat;
import java.util.regex.Pattern;

final class Descriptions {
    private static final Pattern SPACE = Pattern.compile("(?U)^\\s+|\\s+$");
    private static final Pattern HAN = Pattern.compile("[\\u3400-\\u4dbf\\u4e00-\\u9fff\\uf900-\\ufaff]");
    private static final Pattern OTHER = Pattern.compile("[\\u3040-\\u30ff\\u31f0-\\u31ff\\uac00-\\ud7af\\u1100-\\u11ff]");

    private Descriptions() {}

    private static String source(String value) {
        return value == null ? "" : SPACE.matcher(value).replaceAll("");
    }

    static String hash(String value) {
        try {
            byte[] bytes = source(value).getBytes(StandardCharsets.UTF_8);
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    // Same short-text rule as worker/lang_detect.py. Ignore punctuation, digits and spaces.
    static void copyChinese(Repository repo) {
        String text = source(repo.getDescription());
        long han = HAN.matcher(text).results().count();
        if (han == 0 || han * 2 < text.codePoints().filter(Character::isLetter).count()
                || OTHER.matcher(text).find()) return;
        int count = Math.min(1000, text.codePointCount(0, text.length()));
        repo.setDescriptionZh(text.substring(0, text.offsetByCodePoints(0, count)));
        repo.setDescriptionZhHash(hash(text));
        repo.setDescriptionZhAt(LocalDateTime.now());
    }

    static LambdaUpdateWrapper<Repository> syncUpdate(Repository previous, Repository incoming) {
        var update = new LambdaUpdateWrapper<Repository>().eq(Repository::getId, previous.getId());
        if (incoming.getDescriptionZhHash() == null) {
            String hash = hash(incoming.getDescription());
            if (!hash.equals(hash(previous.getDescription())) || (previous.getDescriptionZhHash() != null
                    && !hash.equals(previous.getDescriptionZhHash()))) {
                // Explicit SET NULL is required for MyBatis' default non-null update strategy.
                update.set(Repository::getDescriptionZh, null).set(Repository::getDescriptionZhHash, null)
                        .set(Repository::getDescriptionZhAt, null);
            }
        }
        if (incoming.getDescription() == null) update.set(Repository::getDescription, null);
        return update;
    }
}
