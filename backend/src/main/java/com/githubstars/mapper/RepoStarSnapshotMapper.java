package com.githubstars.mapper;

import com.githubstars.entity.RepoStarSnapshot;
import org.apache.ibatis.annotations.Delete;
import org.apache.ibatis.annotations.Insert;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import org.apache.ibatis.annotations.Select;

import java.time.LocalDate;
import java.util.List;

@Mapper
public interface RepoStarSnapshotMapper {
    @Insert("""
            INSERT INTO repo_star_snapshots (repo_id,snapshot_date,stars,forks,open_issues)
            VALUES (#{repoId},#{snapshotDate},#{stars},#{forks},#{openIssues})
            ON DUPLICATE KEY UPDATE stars=#{stars}, forks=#{forks}, open_issues=#{openIssues}
            """)
    void upsert(RepoStarSnapshot snapshot);

    @Select("""
            <script>
            SELECT repo_id,snapshot_date,stars,forks,open_issues FROM repo_star_snapshots
            WHERE snapshot_date IN (#{week},#{month}) AND repo_id IN
            <foreach collection="ids" item="id" open="(" separator="," close=")">#{id}</foreach>
            </script>
            """)
    List<RepoStarSnapshot> history(@Param("ids") List<Long> ids, @Param("week") LocalDate week,
                                   @Param("month") LocalDate month);

    @Select("""
            SELECT repo_id, snapshot_date, stars, forks, open_issues FROM repo_star_snapshots
            WHERE repo_id = #{repoId} AND snapshot_date >= #{since}
            ORDER BY snapshot_date ASC
            """)
    List<RepoStarSnapshot> series(@Param("repoId") long repoId, @Param("since") LocalDate since);

    @Delete("DELETE FROM repo_star_snapshots WHERE snapshot_date < #{cutoff} LIMIT 500")
    int prune(@Param("cutoff") LocalDate cutoff);
}
