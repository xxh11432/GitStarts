-- After expand, before any shadow writes. Never overwrite the snapshot.
CREATE TABLE IF NOT EXISTS repositories_backup_v1 LIKE repositories;
DROP PROCEDURE IF EXISTS gs_backup_v1;
DELIMITER $$
CREATE PROCEDURE gs_backup_v1()
BEGIN
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    START TRANSACTION;
    IF EXISTS (SELECT 1 FROM repositories_backup_v1)
       OR EXISTS (SELECT 1 FROM repositories WHERE catalog_version <> 1)
       OR EXISTS (SELECT 1 FROM catalog_batches WHERE catalog_version = 2) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Snapshot or V2 already exists';
    END IF;
    INSERT INTO repositories_backup_v1 SELECT * FROM repositories;
    INSERT INTO catalog_batches (catalog_version, status, started_at, notes)
        VALUES (2, 'staging', NOW(), CONCAT('V1 rows: ', ROW_COUNT()));
    COMMIT;
END$$
DELIMITER ;
CALL gs_backup_v1();
DROP PROCEDURE gs_backup_v1;
