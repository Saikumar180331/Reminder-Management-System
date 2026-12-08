-- MySQL 8.0.13+ is required for this functional unique index.
-- Run after 20261201_certificate_renewal.sql. Fresh installs already create
-- this index in backend/SQL.sql and must not run this migration afterwards.
--
-- Preflight: stop if this query returns rows. The migration will fail while
-- preserving all reminder rows if pre-existing data violates the new key.
SELECT
    item_record_id,
    reminder_rule_id,
    channel,
    COALESCE(renewal_cycle_id, '') AS cycle_key,
    COUNT(*) AS duplicate_count
FROM reminder_log
GROUP BY
    item_record_id,
    reminder_rule_id,
    channel,
    COALESCE(renewal_cycle_id, '')
HAVING COUNT(*) > 1;

-- Support either historical index state without creating duplicate keys.
DROP PROCEDURE IF EXISTS migrate_reminder_cycle_unique_index;
DELIMITER //
CREATE PROCEDURE migrate_reminder_cycle_unique_index()
BEGIN
    DECLARE target_index_count INT DEFAULT 0;
    DECLARE legacy_index_count INT DEFAULT 0;

    SELECT COUNT(*)
    INTO target_index_count
    FROM information_schema.statistics
    WHERE table_schema = DATABASE()
      AND table_name = 'reminder_log'
      AND index_name = 'uq_reminder_cycle_notification';

    IF target_index_count = 0 THEN
        SET @create_cycle_index = CONCAT(
            'CREATE UNIQUE INDEX uq_reminder_cycle_notification ',
            'ON reminder_log (item_record_id, reminder_rule_id, channel, ',
            '(COALESCE(renewal_cycle_id, ',
            CHAR(39), CHAR(39), ')))'
        );
        PREPARE cycle_index_statement FROM @create_cycle_index;
        EXECUTE cycle_index_statement;
        DEALLOCATE PREPARE cycle_index_statement;
    END IF;

    SELECT COUNT(*)
    INTO legacy_index_count
    FROM information_schema.statistics
    WHERE table_schema = DATABASE()
      AND table_name = 'reminder_log'
      AND index_name = 'uq_reminder_notification';

    IF legacy_index_count > 0 THEN
        SET @drop_legacy_index =
            'DROP INDEX uq_reminder_notification ON reminder_log';
        PREPARE legacy_index_statement FROM @drop_legacy_index;
        EXECUTE legacy_index_statement;
        DEALLOCATE PREPARE legacy_index_statement;
    END IF;
END//
DELIMITER ;

CALL migrate_reminder_cycle_unique_index();
DROP PROCEDURE migrate_reminder_cycle_unique_index;
