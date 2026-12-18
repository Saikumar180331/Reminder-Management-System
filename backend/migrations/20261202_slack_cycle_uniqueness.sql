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
    scheduled_date,
    COUNT(*) AS duplicate_count
FROM reminder_log
GROUP BY
    item_record_id,
    reminder_rule_id,
    channel,
    COALESCE(renewal_cycle_id, ''),
    scheduled_date
HAVING COUNT(*) > 1;

-- Support either historical index state without creating duplicate keys.
DROP PROCEDURE IF EXISTS migrate_reminder_cycle_unique_index;
DELIMITER //
CREATE PROCEDURE migrate_reminder_cycle_unique_index()
BEGIN
    DECLARE target_index_count INT DEFAULT 0;
    DECLARE target_column_count INT DEFAULT 0;
    DECLARE valid_column_shape INT DEFAULT 0;
    DECLARE legacy_index_count INT DEFAULT 0;
    DECLARE duplicate_group_count INT DEFAULT 0;

    SELECT COUNT(*)
    INTO target_index_count
    FROM information_schema.statistics
    WHERE table_schema = DATABASE()
      AND table_name = 'reminder_log'
      AND index_name = 'uq_reminder_cycle_notification';

    SELECT COUNT(*)
    INTO duplicate_group_count
    FROM (
        SELECT 1
        FROM reminder_log
        GROUP BY
            item_record_id,
            reminder_rule_id,
            channel,
            COALESCE(renewal_cycle_id, ''),
            scheduled_date
        HAVING COUNT(*) > 1
    ) AS duplicate_groups;

    IF duplicate_group_count > 0 THEN
        SIGNAL SQLSTATE '45000'
            SET MESSAGE_TEXT =
                'Duplicate reminder_log rows prevent the five-column unique index.';
    END IF;

    SELECT COUNT(*)
    INTO target_column_count
    FROM information_schema.statistics
    WHERE table_schema = DATABASE()
      AND table_name = 'reminder_log'
      AND index_name = 'uq_reminder_cycle_notification';

    IF target_column_count = 5 THEN
        SELECT COUNT(*)
        INTO valid_column_shape
        FROM information_schema.statistics
        WHERE table_schema = DATABASE()
          AND table_name = 'reminder_log'
          AND index_name = 'uq_reminder_cycle_notification'
          AND (
              (seq_in_index = 1 AND column_name = 'item_record_id')
              OR (seq_in_index = 2 AND column_name = 'reminder_rule_id')
              OR (seq_in_index = 3 AND column_name = 'channel')
              OR (
                  seq_in_index = 4
                  AND (
                      column_name IS NULL
                      OR NULLIF(TRIM(COALESCE(column_name, '')), '') = ''
                      OR EXISTS (
                          SELECT 1
                          FROM information_schema.statistics AS expression_stats
                          WHERE expression_stats.table_schema = DATABASE()
                            AND expression_stats.table_name = 'reminder_log'
                            AND expression_stats.index_name =
                                'uq_reminder_cycle_notification'
                            AND expression_stats.seq_in_index = 4
                            AND UPPER(COALESCE(expression_stats.expression, ''))
                                LIKE '%COALESCE%RENEWAL_CYCLE_ID%'
                      )
                  )
              )
              OR (seq_in_index = 5 AND column_name = 'scheduled_date')
          );
    END IF;

    IF target_index_count > 0
       AND (
           target_column_count != 5
           OR valid_column_shape != 5
       )
    THEN
        SET @drop_target_index =
            'DROP INDEX uq_reminder_cycle_notification ON reminder_log';
        PREPARE drop_target_statement FROM @drop_target_index;
        EXECUTE drop_target_statement;
        DEALLOCATE PREPARE drop_target_statement;
        SET target_index_count = 0;
    END IF;

    IF target_index_count = 0 THEN
        SET @create_cycle_index = CONCAT(
            'CREATE UNIQUE INDEX uq_reminder_cycle_notification ',
            'ON reminder_log (item_record_id, reminder_rule_id, channel, ',
            '(COALESCE(renewal_cycle_id, ',
            CHAR(39), CHAR(39), ')), scheduled_date)'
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
