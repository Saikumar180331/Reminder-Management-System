-- Keep recipient associations optional and use only supported reminder statuses.
-- Existing rows, indexes, and foreign keys are retained.
-- Run after 20261202_reminder_log_optional_employee.sql.
ALTER TABLE reminder_log
    MODIFY COLUMN recipient_id BIGINT UNSIGNED NULL,
    MODIFY COLUMN status ENUM(
        'scheduled',
        'pending',
        'sent',
        'delivered',
        'failed',
        'retrying',
        'skipped'
    ) NOT NULL;
