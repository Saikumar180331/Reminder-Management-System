-- Company-based reminders, preserving all existing records and assignments.
-- Do not populate NULL company_id values automatically; assign them only after
-- confirming each item's company with an administrator.

ALTER TABLE companies
    ADD COLUMN slack_channel VARCHAR(100) NULL,
    ADD COLUMN is_active TINYINT(1) NOT NULL DEFAULT 1;

-- Existing employee and recipient relationships remain intact; NULL is allowed
-- only for new company-owned items and reminders that have no employee recipient.
ALTER TABLE items
    MODIFY employee_id INT NULL,
    MODIFY company_id INT NULL;

ALTER TABLE reminder_log
    MODIFY employee_id INT NULL,
    MODIFY recipient_id BIGINT UNSIGNED NULL;

ALTER TABLE certificate_renewals
    MODIFY employee_id INT NULL;

-- Preserve saved template content and only append the dynamic company placeholder
-- when the existing Slack template does not already contain it.
UPDATE notification_templates
SET body = CONCAT(COALESCE(body, ''), '\n\nCompany: {company_name}')
WHERE channel = 'slack'
    AND LOCATE('{company_name}', COALESCE(body, '')) = 0;

-- After every legacy item has been explicitly assigned, this can be run to make
-- company_id non-null at the schema level. Do not run while the preflight returns
-- any rows.
-- SELECT id, item_id FROM items WHERE company_id IS NULL;
-- ALTER TABLE items MODIFY company_id INT NOT NULL;
