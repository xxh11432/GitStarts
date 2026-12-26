package com.githubstars.mapper;

import com.githubstars.dto.Interview.Last;
import com.githubstars.entity.UserQuestionProgress;
import org.apache.ibatis.annotations.Delete;
import org.apache.ibatis.annotations.Insert;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

import java.util.List;

@Mapper
public interface UserInterviewMapper {
    String PROGRESS = """
            SELECT question_id, bank_id, favorite, flagged, mastery, checked_points, updated_at
            FROM user_question_progress WHERE user_id=#{userId}
            """;

    @Select(PROGRESS + " ORDER BY bank_id, question_id")
    List<UserQuestionProgress> progress(@Param("userId") long userId);

    @Select(PROGRESS + " AND question_id=#{questionId}")
    UserQuestionProgress find(@Param("userId") long userId, @Param("questionId") String questionId);

    @Insert("""
            INSERT INTO user_question_progress
                (user_id, question_id, bank_id, favorite, flagged, mastery, checked_points)
            VALUES (#{userId}, #{row.questionId}, #{row.bankId}, #{row.favorite}, #{row.flagged},
                    #{row.mastery}, #{row.checkedPoints})
            ON DUPLICATE KEY UPDATE bank_id=#{row.bankId}, favorite=#{row.favorite}, flagged=#{row.flagged},
                                    mastery=#{row.mastery}, checked_points=#{row.checkedPoints}
            """)
    void save(@Param("userId") long userId, @Param("row") UserQuestionProgress row);

    @Select("SELECT last_bank_id, last_question_id, resume_dismissed FROM user_interview_state WHERE user_id=#{userId}")
    Last last(@Param("userId") long userId);

    @Insert("""
            INSERT INTO user_interview_state (user_id, last_bank_id, last_question_id, resume_dismissed)
            VALUES (#{userId}, #{last.lastBankId}, #{last.lastQuestionId}, #{last.resumeDismissed})
            ON DUPLICATE KEY UPDATE last_bank_id=#{last.lastBankId}, last_question_id=#{last.lastQuestionId},
                                    resume_dismissed=#{last.resumeDismissed}
            """)
    void saveLast(@Param("userId") long userId, @Param("last") Last last);

    @Delete("DELETE FROM user_question_progress WHERE user_id=#{userId}")
    void deleteProgress(@Param("userId") long userId);

    @Delete("DELETE FROM user_interview_state WHERE user_id=#{userId}")
    void deleteState(@Param("userId") long userId);
}
