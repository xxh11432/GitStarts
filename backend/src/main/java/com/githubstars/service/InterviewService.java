package com.githubstars.service;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.githubstars.dto.Interview.*;
import com.githubstars.entity.UserQuestionProgress;
import com.githubstars.mapper.InterviewMapper;
import com.githubstars.mapper.UserInterviewMapper;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.util.HashSet;
import java.util.List;
import java.util.Set;

@Service
public class InterviewService {
    private static final Set<String> MASTERY = Set.of("NONE", "FORGOT", "FUZZY", "MASTERED");
    private final InterviewMapper catalog;
    private final UserInterviewMapper users;
    private final ObjectMapper json;

    public InterviewService(InterviewMapper catalog, UserInterviewMapper users, ObjectMapper json) {
        this.catalog = catalog;
        this.users = users;
        this.json = json;
    }

    public List<Bank> banks() {
        return catalog.banks().stream().map(b -> new Bank(b.id(), b.name(), b.category(),
                array(b.tags(), String.class), b.tabGroup(), b.iconKey(), b.colorKey(), b.description(),
                b.sortOrder(), b.questionCount(), b.easyCount(), b.mediumCount(), b.hardCount())).toList();
    }

    public List<Question> questions(String q, String bankId, String category, String sourceKind) {
        String kind = filter(sourceKind, 16);
        if (kind != null && !kind.equals("bagu") && !kind.equals("scenario")) {
            throw new IllegalArgumentException("无效的题目来源");
        }
        return catalog.questions(filter(q, 100), filter(bankId, 64), filter(category, 64), kind).stream()
                .map(r -> new Question(r.id(), r.bankId(), r.seq(), r.title(), r.difficulty(), r.isFeatured(),
                        r.sourceKind(), array(r.tags(), String.class), r.quickAnswer(), array(r.bullets(), String.class),
                        r.codeSnippet(), r.followUp(), array(r.oralChecklist(), String.class), r.repoFullName()))
                .toList();
    }

    private static String filter(String value, int max) {
        if (value == null) return null;
        if (value.length() > max) throw new IllegalArgumentException("查询参数过长");
        return value.isBlank() ? null : value.strip();
    }

    @Transactional(readOnly = true)
    public State state(long userId) {
        Last last = users.last(userId);
        if (last == null) last = new Last(null, null, false);
        return new State(users.progress(userId).stream().map(this::progress).toList(),
                last.lastBankId(), last.lastQuestionId(), last.resumeDismissed());
    }

    @Transactional
    public Progress save(long userId, String questionId, ProgressRequest request) {
        if (request.mastery() == null || !MASTERY.contains(request.mastery())) {
            throw new IllegalArgumentException("无效的掌握程度");
        }
        var question = requireQuestion(questionId);
        List<?> points = request.checkedPoints() == null ? List.of() : request.checkedPoints();
        // Android 使用 int 位图同步检查项，索引还必须落在本题真实清单内。
        int limit = Math.min(Integer.SIZE, question.checkCount());
        Set<Integer> seen = new HashSet<>();
        for (Object point : points) {
            if (!(point instanceof Integer i) || i < 0 || i >= limit || !seen.add(i)) {
                throw new IllegalArgumentException("口述检查项索引无效或重复");
            }
        }
        try {
            users.save(userId, new UserQuestionProgress(question.id(), question.bankId(), request.favorite(),
                    request.flagged(), request.mastery(), json.writeValueAsString(points), null));
        } catch (JsonProcessingException e) {
            throw new IllegalStateException("无法序列化口述检查项", e);
        }
        return progress(users.find(userId, question.id()));
    }

    @Transactional
    public Last saveLast(long userId, Last last) {
        if (last.lastQuestionId() != null || last.lastBankId() != null) {
            var question = requireQuestion(last.lastQuestionId());
            if (!question.bankId().equals(last.lastBankId())) {
                throw new IllegalArgumentException("题目与专题不匹配");
            }
            last = new Last(question.bankId(), question.id(), last.resumeDismissed());
        }
        users.saveLast(userId, last);
        return last;
    }

    private InterviewMapper.QuestionRef requireQuestion(String id) {
        if (id == null || id.isBlank() || id.length() > 64) throw new IllegalArgumentException("题目 ID 无效");
        var question = catalog.findQuestion(id);
        if (question == null) throw new IllegalArgumentException("题目不存在");
        return question;
    }

    private Progress progress(UserQuestionProgress row) {
        return new Progress(row.questionId(), row.bankId(), row.favorite(), row.flagged(), row.mastery(),
                array(row.checkedPoints(), Integer.class), row.updatedAt());
    }

    private <T> List<T> array(String value, Class<T> type) {
        try {
            return json.readValue(value, json.getTypeFactory().constructCollectionType(List.class, type));
        } catch (JsonProcessingException e) {
            throw new IllegalStateException("题库数据格式错误", e);
        }
    }
}
