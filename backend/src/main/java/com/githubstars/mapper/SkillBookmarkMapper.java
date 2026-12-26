package com.githubstars.mapper;

import com.githubstars.dto.SkillBookmark;
import org.apache.ibatis.annotations.Delete;
import org.apache.ibatis.annotations.Insert;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

import java.util.List;

@Mapper
public interface SkillBookmarkMapper {
    @Select("""
            SELECT full_name, repo_id, saved_at FROM user_skill_bookmarks
            WHERE user_id=#{userId} ORDER BY saved_at DESC, full_name
            """)
    List<SkillBookmark> list(@Param("userId") long userId);

    @Select("""
            SELECT full_name, repo_id, saved_at FROM user_skill_bookmarks
            WHERE user_id=#{userId} AND full_name=#{fullName}
            """)
    SkillBookmark find(@Param("userId") long userId, @Param("fullName") String fullName);

    // 目录可以晚于收藏建立。重复保存时补齐关联，保留首次收藏时间。
    @Insert("""
            INSERT INTO user_skill_bookmarks (user_id, full_name, repo_id)
            VALUES (#{userId}, #{fullName}, (SELECT id FROM repositories WHERE full_name=#{fullName}))
            AS incoming ON DUPLICATE KEY UPDATE repo_id=incoming.repo_id
            """)
    void save(@Param("userId") long userId, @Param("fullName") String fullName);

    @Delete("DELETE FROM user_skill_bookmarks WHERE user_id=#{userId} AND full_name=#{fullName}")
    void delete(@Param("userId") long userId, @Param("fullName") String fullName);

    @Delete("DELETE FROM user_skill_bookmarks WHERE user_id=#{userId}")
    void deleteByUser(@Param("userId") long userId);
}
