-- Phase 6 only. Retain base rows for direct links. DDL commits implicitly, so run it last.
DROP PROCEDURE IF EXISTS gs_cleanup_v1;
DELIMITER $$
CREATE PROCEDURE gs_cleanup_v1()
BEGIN
    DECLARE eligible INT DEFAULT 0;
    DECLARE old_idx VARCHAR(64);
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    START TRANSACTION;
    SELECT 1 INTO eligible FROM catalog_batches WHERE catalog_version=2
       AND status='active' AND rolled_back_at IS NULL
       AND cutover_at <= NOW() - INTERVAL 7 DAY FOR UPDATE;
    IF eligible <> 1 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Requires active V2 for seven days';
    END IF;
    IF (SELECT COUNT(*) FROM tags WHERE type='language' AND
       ((name='C' AND slug='c') OR (name='C++' AND slug='cpp') OR (name='C#' AND slug='csharp')))<>3
       OR NOT EXISTS (
          SELECT 1 FROM information_schema.statistics
          WHERE table_schema=DATABASE() AND table_name='tags' AND index_name='uk_type_slug'
          AND non_unique=0 AND sub_part IS NULL GROUP BY index_name
          HAVING GROUP_CONCAT(column_name ORDER BY seq_in_index)='type,slug'
       ) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Verify language backfill and uk_type_slug';
    END IF;
    SELECT index_name INTO old_idx FROM information_schema.statistics
    WHERE table_schema=DATABASE() AND table_name='tags' AND non_unique=0 AND index_name<>'PRIMARY'
    GROUP BY index_name HAVING COUNT(*)=1 AND MAX(column_name)='slug' AND MAX(sub_part) IS NULL;

    DELETE t, d FROM repositories r
      LEFT JOIN repo_tags t ON t.repo_id=r.id
      LEFT JOIN repo_documents d ON d.repo_id=r.id
    WHERE r.in_catalog=0 AND r.catalog_version=1
      AND NOT EXISTS (SELECT 1 FROM favorites f WHERE f.repo_id = r.id);
    COMMIT;

    IF old_idx IS NOT NULL THEN
        SET @ddl=CONCAT('ALTER TABLE tags DROP INDEX `', REPLACE(old_idx,'`','``'), '`, ALGORITHM=INPLACE, LOCK=NONE');
        PREPARE stmt FROM @ddl;
        EXECUTE stmt;
        DEALLOCATE PREPARE stmt;
    END IF;
END$$
DELIMITER ;
CALL gs_cleanup_v1();
DROP PROCEDURE gs_cleanup_v1;
