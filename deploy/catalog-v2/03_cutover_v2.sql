-- All new IDs must already exist as hidden rows from the throttled shadow load.
-- Keep existing IDs, documents and any daily snapshots accumulated since import.
DROP PROCEDURE IF EXISTS gs_cutover_v2;
DELIMITER $$
CREATE PROCEDURE gs_cutover_v2()
BEGIN
    DECLARE phase VARCHAR(24);
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    START TRANSACTION;
    SELECT status INTO phase FROM catalog_batches WHERE catalog_version = 2 FOR UPDATE;
    IF phase IS NULL OR phase <> 'shadow_loaded' OR
       NOT EXISTS (SELECT 1 FROM repositories_backup_v1)
       OR EXISTS (SELECT 1 FROM repositories r LEFT JOIN repositories_backup_v1 b ON b.id=r.id
                  WHERE r.in_catalog=1 AND b.id IS NULL)
       OR EXISTS (SELECT 1 FROM repositories_backup_v1 b LEFT JOIN repositories r ON r.id=b.id
                  WHERE r.id IS NULL OR r.full_name<>b.full_name) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Verify backup and shadow load first';
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM repo_catalog_stage s
        JOIN repositories r ON r.full_name=s.full_name
        WHERE s.catalog_version=2 AND s.audit_status='approved'
        HAVING COUNT(*)=3000
           AND SUM(s.pool_type='learnable' AND s.track='agent')=850
           AND SUM(s.pool_type='learnable' AND s.track='backend')=750
           AND SUM(s.pool_type='learnable' AND s.track='fullstack')=800
           AND SUM(s.pool_type='skill' AND s.skill_kind IN
                   ('skill_pack','single_skill','mcp_server','coding_harness'))=400
           AND SUM(s.pool_type='trending')=200
    ) OR (SELECT COUNT(*) FROM repo_catalog_stage
          WHERE catalog_version=2 AND audit_status='approved')<>3000 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Approved IDs or pool quotas incomplete';
    END IF;

    UPDATE repositories r
    LEFT JOIN repo_catalog_stage s ON s.full_name=r.full_name
        AND s.catalog_version=2 AND s.audit_status='approved'
    SET r.in_catalog=0, r.exclude_reason='not_selected_v2'
    WHERE r.in_catalog=1 AND s.full_name IS NULL;

    UPDATE repositories r JOIN repo_catalog_stage s ON s.full_name=r.full_name
    SET r.in_catalog=1, r.catalog_version=2, r.exclude_reason=NULL,
        r.pool_type=s.pool_type, r.track=s.track, r.tracks=s.tracks, r.skill_kind=s.skill_kind,
        r.difficulty=s.difficulty, r.deploy_mode=s.deploy_mode, r.learn_score=s.learn_score,
        r.is_hot_featured=s.is_hot_featured,
        r.local_signals=JSON_EXTRACT(s.raw_json,'$.local_signals'),
        r.topics=JSON_EXTRACT(s.raw_json,'$.topics'),
        r.category=JSON_VALUE(s.raw_json,'$.category' RETURNING CHAR(64)),
        r.language=JSON_VALUE(s.raw_json,'$.language' RETURNING CHAR(64)),
        r.license=JSON_VALUE(s.raw_json,'$.license' RETURNING CHAR(64)),
        r.description=JSON_VALUE(s.raw_json,'$.description' RETURNING CHAR(4096)),
        r.homepage=JSON_VALUE(s.raw_json,'$.homepage' RETURNING CHAR(512)),
        r.default_branch=JSON_VALUE(s.raw_json,'$.default_branch' RETURNING CHAR(64)),
        r.latest_release_tag=JSON_VALUE(s.raw_json,'$.latest_release_tag' RETURNING CHAR(64)),
        r.pushed_at=CAST(REPLACE(LEFT(JSON_VALUE(s.raw_json,'$.pushed_at'),19),'T',' ') AS DATETIME),
        r.created_at=CAST(REPLACE(LEFT(JSON_VALUE(s.raw_json,'$.created_at'),19),'T',' ') AS DATETIME),
        r.latest_release_at=CAST(REPLACE(LEFT(JSON_VALUE(s.raw_json,'$.latest_release_at'),19),'T',' ') AS DATETIME),
        r.size_kb=JSON_VALUE(s.raw_json,'$.size_kb' RETURNING SIGNED ERROR ON EMPTY ERROR ON ERROR),
        r.is_fork=JSON_VALUE(s.raw_json,'$.is_fork' RETURNING SIGNED ERROR ON EMPTY ERROR ON ERROR),
        r.is_template=JSON_VALUE(s.raw_json,'$.is_template' RETURNING SIGNED ERROR ON EMPTY ERROR ON ERROR),
        r.has_docker_compose=JSON_VALUE(s.raw_json,'$.has_docker_compose' RETURNING SIGNED ERROR ON EMPTY ERROR ON ERROR),
        r.has_dockerfile=JSON_VALUE(s.raw_json,'$.has_dockerfile' RETURNING SIGNED ERROR ON EMPTY ERROR ON ERROR),
        r.has_env_example=JSON_VALUE(s.raw_json,'$.has_env_example' RETURNING SIGNED ERROR ON EMPTY ERROR ON ERROR),
        r.has_manifest=JSON_VALUE(s.raw_json,'$.has_manifest' RETURNING SIGNED ERROR ON EMPTY ERROR ON ERROR),
        r.has_tests=JSON_VALUE(s.raw_json,'$.has_tests' RETURNING SIGNED ERROR ON EMPTY ERROR ON ERROR),
        r.has_readme_setup=JSON_VALUE(s.raw_json,'$.has_readme_setup' RETURNING SIGNED ERROR ON EMPTY ERROR ON ERROR),
        r.stars=JSON_VALUE(s.raw_json,'$.stars' RETURNING SIGNED ERROR ON EMPTY ERROR ON ERROR),
        r.forks=JSON_VALUE(s.raw_json,'$.forks' RETURNING SIGNED ERROR ON EMPTY ERROR ON ERROR),
        r.watchers=JSON_VALUE(s.raw_json,'$.watchers' RETURNING SIGNED ERROR ON EMPTY ERROR ON ERROR),
        r.open_issues=JSON_VALUE(s.raw_json,'$.open_issues' RETURNING SIGNED ERROR ON EMPTY ERROR ON ERROR),
        r.archived=JSON_VALUE(s.raw_json,'$.archived' RETURNING SIGNED ERROR ON EMPTY ERROR ON ERROR),
        r.disabled=JSON_VALUE(s.raw_json,'$.disabled' RETURNING SIGNED ERROR ON EMPTY ERROR ON ERROR),
        r.star_delta_7d=IF(r.last_snapshot_date IS NULL,JSON_VALUE(s.raw_json,'$.star_delta_7d' RETURNING SIGNED),r.star_delta_7d),
        r.star_delta_30d=IF(r.last_snapshot_date IS NULL,NULL,r.star_delta_30d),
        r.delta_source=IF(r.last_snapshot_date IS NULL,JSON_VALUE(s.raw_json,'$.delta_source'),r.delta_source),
        r.velocity_score=IF(r.last_snapshot_date IS NULL,JSON_VALUE(s.raw_json,'$.velocity_score' RETURNING SIGNED),r.velocity_score),
        r.synced_at=NOW()
    WHERE s.catalog_version=2 AND s.audit_status='approved';

    -- Check the final source after the preceding UPDATE. A staged translation wins
    -- only for that source. Otherwise retain a valid worker backfill or fall back.
    UPDATE repositories r JOIN repo_catalog_stage s ON s.full_name=r.full_name
    SET r.description_zh=s.description_zh, r.description_zh_hash=s.description_zh_hash,
        r.description_zh_at=UTC_TIMESTAMP()
    WHERE s.catalog_version=2 AND s.audit_status='approved'
      AND NULLIF(TRIM(s.description_zh),'') IS NOT NULL
      AND s.description_zh_hash=SHA2(REGEXP_REPLACE(r.description,'^[[:space:]]+|[[:space:]]+$',''),256);

    UPDATE repositories
    SET description_zh=NULL, description_zh_hash=NULL, description_zh_at=NULL
    WHERE catalog_version=2 AND in_catalog=1
      AND (NULLIF(TRIM(description_zh),'') IS NULL OR description IS NULL OR description_zh_hash IS NULL
           OR description_zh_hash<>SHA2(REGEXP_REPLACE(description,'^[[:space:]]+|[[:space:]]+$',''),256));

    IF (SELECT COUNT(*) FROM repositories WHERE in_catalog=1)<>3000 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Unexpected active count';
    END IF;
    UPDATE catalog_batches SET status='active', qdrant_coll='repo_chunks_v2',
           total_repos=3000, learnable_count=2400, skill_count=400, trending_count=200,
           cutover_at=NOW(), rolled_back_at=NULL WHERE catalog_version=2;
    COMMIT;
END$$
DELIMITER ;
CALL gs_cutover_v2();
DROP PROCEDURE gs_cutover_v2;
