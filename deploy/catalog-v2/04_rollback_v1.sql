DROP PROCEDURE IF EXISTS gs_rollback_v1;
DELIMITER $$
CREATE PROCEDURE gs_rollback_v1()
BEGIN
    DECLARE phase VARCHAR(24);
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    START TRANSACTION;
    SELECT status INTO phase FROM catalog_batches WHERE catalog_version=2 FOR UPDATE;
    IF phase IS NULL OR phase <> 'active'
       OR NOT EXISTS (SELECT 1 FROM repositories_backup_v1)
       OR EXISTS (SELECT 1 FROM repositories_backup_v1 b LEFT JOIN repositories r ON r.id=b.id
                  WHERE r.id IS NULL OR r.full_name<>b.full_name) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Active V2 and intact backup required';
    END IF;

    UPDATE repositories r LEFT JOIN repositories_backup_v1 b ON b.id=r.id
    SET r.in_catalog=0, r.exclude_reason='rolled_back_v2'
    WHERE b.id IS NULL AND r.catalog_version=2;

    UPDATE repositories r JOIN repositories_backup_v1 b ON b.id=r.id
    SET r.full_name=b.full_name,
        r.name=b.name,
        r.owner=b.owner,
        r.description=b.description,
        r.homepage=b.homepage,
        r.language=b.language,
        r.license=b.license,
        r.stars=b.stars,
        r.forks=b.forks,
        r.watchers=b.watchers,
        r.open_issues=b.open_issues,
        r.heat_score=b.heat_score,
        r.topics=b.topics,
        r.category=b.category,
        r.platform=b.platform,
        r.platforms=b.platforms,
        r.latest_release_tag=b.latest_release_tag,
        r.latest_release_at=b.latest_release_at,
        r.release_checked_at=b.release_checked_at,
        r.default_branch=b.default_branch,
        r.pushed_at=b.pushed_at,
        r.created_at=b.created_at,
        r.archived=b.archived,
        r.disabled=b.disabled,
        r.synced_at=b.synced_at,
        r.readme_sha=b.readme_sha,
        r.docs_indexed_at=b.docs_indexed_at,
        r.repo_summary=b.repo_summary,
        r.summary_generated_at=b.summary_generated_at,
        r.pool_type=b.pool_type,
        r.track=b.track,
        r.tracks=b.tracks,
        r.skill_kind=b.skill_kind,
        r.difficulty=b.difficulty,
        r.deploy_mode=b.deploy_mode,
        r.learn_score=b.learn_score,
        r.is_hot_featured=b.is_hot_featured,
        r.size_kb=b.size_kb,
        r.is_fork=b.is_fork,
        r.is_template=b.is_template,
        r.has_docker_compose=b.has_docker_compose,
        r.has_dockerfile=b.has_dockerfile,
        r.has_env_example=b.has_env_example,
        r.has_manifest=b.has_manifest,
        r.has_tests=b.has_tests,
        r.has_readme_setup=b.has_readme_setup,
        r.local_signals=b.local_signals,
        r.star_delta_7d=b.star_delta_7d,
        r.star_delta_30d=b.star_delta_30d,
        r.delta_source=b.delta_source,
        r.velocity_score=b.velocity_score,
        r.last_snapshot_date=b.last_snapshot_date,
        r.in_catalog=b.in_catalog,
        r.catalog_version=b.catalog_version,
        r.exclude_reason=b.exclude_reason;

    -- A snapshot created before this additive migration has no translation columns.
    IF (SELECT COUNT(*) FROM information_schema.COLUMNS
        WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='repositories_backup_v1'
          AND COLUMN_NAME IN ('description_zh','description_zh_hash','description_zh_at'))=3 THEN
        UPDATE repositories r JOIN repositories_backup_v1 b ON b.id=r.id
        SET r.description_zh=b.description_zh,
            r.description_zh_hash=b.description_zh_hash,
            r.description_zh_at=b.description_zh_at;
    ELSE
        UPDATE repositories r JOIN repositories_backup_v1 b ON b.id=r.id
        SET r.description_zh=NULL, r.description_zh_hash=NULL, r.description_zh_at=NULL;
    END IF;
    UPDATE catalog_batches SET status='rolled_back', rolled_back_at=NOW() WHERE catalog_version=2;
    COMMIT;
END$$
DELIMITER ;
CALL gs_rollback_v1();
DROP PROCEDURE gs_rollback_v1;
