-- Employee assignment is optional for company-and-item reminder recipients.
-- MODIFY preserves the existing index and foreign-key definition.
-- Run before 20261205_reminder_log_skipped_status.sql.
ALTER TABLE reminder_log
    MODIFY employee_id INT NULL;
