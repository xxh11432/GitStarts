package com.githubstars.mapper;

import com.baomidou.mybatisplus.core.mapper.BaseMapper;
import com.githubstars.entity.Repository;
import org.apache.ibatis.annotations.Mapper;
import org.apache.ibatis.annotations.Param;
import java.time.LocalDate;
import org.apache.ibatis.annotations.Select;
import org.apache.ibatis.annotations.Update;

import java.util.List;
import java.util.Map;

@Mapper
public interface RepositoryMapper extends BaseMapper<Repository> {

    @Select("SELECT id FROM repositories WHERE full_name = #{fullName}")
    Long idByFullName(@Param("fullName") String fullName);

    @Select("SELECT category AS name, COUNT(*) AS cnt FROM repositories " +
            "WHERE category IS NOT NULL AND category != '' AND (#{active} = 0 OR in_catalog = 1) " +
            "GROUP BY category ORDER BY cnt DESC, name")
    List<Map<String, Object>> countByCategory(@Param("active") boolean active);

    @Select("SELECT language AS name, COUNT(*) AS cnt FROM repositories " +
            "WHERE language IS NOT NULL AND language != '' AND (#{active} = 0 OR in_catalog = 1) " +
            "GROUP BY language ORDER BY cnt DESC, name")
    List<Map<String, Object>> countByLanguage(@Param("active") boolean active);

    @Select("SELECT platform AS name, COUNT(*) AS cnt FROM repositories " +
            "WHERE platform IS NOT NULL AND platform != '' AND (#{active} = 0 OR in_catalog = 1) " +
            "GROUP BY platform ORDER BY cnt DESC, name")
    List<Map<String, Object>> countByPlatform(@Param("active") boolean active);

    @Select("SELECT pool_type AS name, COUNT(*) AS cnt FROM repositories " +
            "WHERE pool_type IS NOT NULL AND pool_type != '' AND (#{active} = 0 OR in_catalog = 1) " +
            "GROUP BY pool_type ORDER BY cnt DESC, name")
    List<Map<String, Object>> countByPoolType(@Param("active") boolean active);

    @Select("SELECT track AS name, COUNT(*) AS cnt FROM repositories " +
            "WHERE track IS NOT NULL AND track != '' AND (#{active} = 0 OR in_catalog = 1) " +
            "GROUP BY track ORDER BY cnt DESC, name")
    List<Map<String, Object>> countByTrack(@Param("active") boolean active);

    @Select("SELECT difficulty AS name, COUNT(*) AS cnt FROM repositories " +
            "WHERE difficulty IS NOT NULL AND difficulty != '' AND (#{active} = 0 OR in_catalog = 1) " +
            "GROUP BY difficulty ORDER BY cnt DESC, name")
    List<Map<String, Object>> countByDifficulty(@Param("active") boolean active);

    @Select("SELECT deploy_mode AS name, COUNT(*) AS cnt FROM repositories " +
            "WHERE deploy_mode IS NOT NULL AND deploy_mode != '' AND (#{active} = 0 OR in_catalog = 1) " +
            "GROUP BY deploy_mode ORDER BY cnt DESC, name")
    List<Map<String, Object>> countByDeployMode(@Param("active") boolean active);

    @Select("SELECT skill_kind AS name, COUNT(*) AS cnt FROM repositories " +
            "WHERE skill_kind IS NOT NULL AND skill_kind != '' AND (#{active} = 0 OR in_catalog = 1) " +
            "GROUP BY skill_kind ORDER BY cnt DESC, name")
    List<Map<String, Object>> countBySkillKind(@Param("active") boolean active);

    @Select("""
            SELECT r.id FROM repositories r JOIN repo_star_snapshots s ON s.repo_id=r.id
              AND s.snapshot_date=DATE_SUB(r.last_snapshot_date, INTERVAL #{days} DAY)
            WHERE r.in_catalog=1 AND r.pool_type='frontier' AND r.delta_source='estimated'
            """)
    List<Long> measuredFrontierIds(@Param("days") int days);

    @Select("SELECT MAX(last_snapshot_date) FROM repositories WHERE #{active} = 0 OR in_catalog = 1")
    LocalDate snapshotDate(@Param("active") boolean active);

    @Select("""
            SELECT CASE WHEN MAX(delta_source='snapshot') THEN 'snapshot'
                        WHEN MAX(delta_source='estimated') THEN 'estimated' ELSE 'pending' END
            FROM repositories WHERE #{active} = 0 OR in_catalog = 1
            """)
    String deltaMode(@Param("active") boolean active);

    @Select("SELECT COALESCE(ROUND(AVG(delta_source = 'snapshot') * 100, 2), 0) FROM repositories WHERE in_catalog = 1")
    double deltaCoveragePct();

    @Select("SELECT COUNT(DISTINCT f.repo_id) FROM favorites f JOIN repositories r ON r.id=f.repo_id WHERE r.in_catalog=0")
    long legacyFavoritedCount();

    /**
     * 回填活跃度评分：公式与 ActivityScore 一致，按 30 / 90 / 180 天分档衰减。
     */
    @Update("UPDATE repositories SET heat_score = ROUND(LOG10(COALESCE(stars, 0) + 1) * 100 * " +
            "CASE " +
            "WHEN pushed_at IS NULL THEN 0.3 " +
            "WHEN pushed_at >= NOW() - INTERVAL 30 DAY THEN 1.0 " +
            "WHEN pushed_at >= NOW() - INTERVAL 90 DAY THEN 0.8 " +
            "WHEN pushed_at >= NOW() - INTERVAL 180 DAY THEN 0.6 " +
            "ELSE 0.4 END) WHERE id > #{after} AND id <= #{end}")
    int backfillHeatScores(@Param("after") long after, @Param("end") long end);
}
