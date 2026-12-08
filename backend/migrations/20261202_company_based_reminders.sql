-- Company-based reminders, preserving all existing records and assignments.
-- Do not populate NULL company_id values automatically; assign them only after
-- confirming each item's company with an administrator.

-- Run after 20261201_certificate_renewal.sql and before the recipient
-- association migration. The old schema had no companies table or item
-- company_id column.
CREATE TABLE IF NOT EXISTS companies (
    id INT NOT NULL AUTO_INCREMENT,
    company_name VARCHAR(255) NOT NULL,
    slack_channel VARCHAR(100) NULL,
    is_active TINYINT(1) NOT NULL DEFAULT 1,
    PRIMARY KEY (id),
    UNIQUE KEY uq_companies_company_name (company_name)
) ENGINE=InnoDB DEFAULT CHARACTER SET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

ALTER TABLE items
    ADD COLUMN company_id INT NULL AFTER category,
    ADD KEY idx_items_company (company_id),
    ADD CONSTRAINT fk_items_company
        FOREIGN KEY (company_id)
        REFERENCES companies(id)
        ON DELETE RESTRICT;

-- A renewed certificate may have no employee assigned.
ALTER TABLE certificate_renewals
    MODIFY employee_id INT NULL;

-- Preserve saved template content and append the company placeholder only
-- when the saved Slack template does not already contain it.
UPDATE notification_templates
SET body = CONCAT(COALESCE(body, ''), '\n\nCompany: {company_name}')
WHERE channel = 'slack'
    AND LOCATE('{company_name}', COALESCE(body, '')) = 0;

-- Seed the required companies without changing any existing records.
INSERT IGNORE INTO companies (company_name, slack_channel, is_active)
VALUES
    ('NextGen Solutions Corporation', NULL, 1),
    ('Advanced American Technologies, Inc.', NULL, 1),
    ('Aspire Technologies', NULL, 1);
