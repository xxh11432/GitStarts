package com.githubstars.mapper;

import com.githubstars.entity.InterviewBank;
import com.githubstars.entity.InterviewQuestion;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

import java.util.List;

@Mapper
public interface InterviewMapper {
    @Select("""
            SELECT b.id, b.name, b.category, b.tags, b.tab_group, b.icon_key, b.color_key, b.description,
                   b.sort_order, COUNT(q.id) AS question_count,
                   COUNT(CASE WHEN q.difficulty='EASY' THEN 1 END) AS easy_count,
                   COUNT(CASE WHEN q.difficulty='MEDIUM' THEN 1 END) AS medium_count,
                   COUNT(CASE WHEN q.difficulty='HARD' THEN 1 END) AS hard_count
            FROM interview_banks b LEFT JOIN interview_questions q ON q.bank_id=b.id
            GROUP BY b.id ORDER BY b.sort_order, b.id
            """)
    List<InterviewBank> banks();

    @Select("""
            <script>
            SELECT q.id, q.bank_id, q.seq, q.title, q.difficulty, q.is_featured, q.source_kind, q.tags,
                   q.quick_answer, q.bullets, q.code_snippet, q.follow_up, q.oral_checklist, q.repo_full_name
            FROM interview_questions q JOIN interview_banks b ON b.id=q.bank_id
            <where>
              <if test="bankId != null">AND q.bank_id=#{bankId}</if>
              <if test="category != null">
                AND (b.category=#{category} OR JSON_CONTAINS(b.tags, JSON_QUOTE(#{category})))
              </if>
              <if test="sourceKind != null">AND q.source_kind=#{sourceKind}</if>
              <if test="keyword != null">
                AND (LOCATE(#{keyword}, q.title) > 0 OR LOCATE(#{keyword}, q.quick_answer) > 0
                  OR LOCATE(#{keyword}, b.name) > 0 OR LOCATE(#{keyword}, CAST(q.tags AS CHAR)) > 0)
              </if>
            </where>
            ORDER BY b.sort_order, b.id, q.seq ASC, q.id
            </script>
            """)
    List<InterviewQuestion> questions(@Param("keyword") String keyword, @Param("bankId") String bankId,
                                      @Param("category") String category, @Param("sourceKind") String sourceKind);

    record QuestionRef(String id, String bankId, int checkCount) {}

    @Select("SELECT id, bank_id, JSON_LENGTH(oral_checklist) AS check_count FROM interview_questions WHERE id=#{id}")
    QuestionRef findQuestion(@Param("id") String id);
}
