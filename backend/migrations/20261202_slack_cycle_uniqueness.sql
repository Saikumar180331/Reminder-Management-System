-- MySQL 8.0.13+ is required for this functional unique index.
-- This index-only migration preserves every existing reminder record.
--
-- Preflight: do not continue if this query returns any rows.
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
    cycle_key
HAVING COUNT(*) > 1;

-- A null cycle is normalized to an empty key to prevent duplicate legacy cycles.
CREATE UNIQUE INDEX uq_reminder_cycle_notification
    ON reminder_log (
        item_record_id,
        reminder_rule_id,
        channel,
        (COALESCE(renewal_cycle_id, ''))
    );

ALTER TABLE reminder_log
    DROP INDEX uq_reminder_notification;
