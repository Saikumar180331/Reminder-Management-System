CREATE DATABASE reminder_management;
USE reminder_management;

CREATE TABLE admins (
    id INT AUTO_INCREMENT PRIMARY KEY,
    email VARCHAR(150) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

SHOW tables;

DESCRIBE admins;

SELECT * FROM admins;


DESCRIBE employees;

SELECT * FROM employees;
SELECT id, name, email
FROM employees;

USE reminder_management;

CREATE TABLE employees (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    email VARCHAR(150) NOT NULL UNIQUE,
    phone VARCHAR(20) NOT NULL UNIQUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

DESCRIBE employees;

SELECT * FROM employees;



USE reminder_management;





USE reminder_management;

CREATE TABLE IF NOT EXISTS companies (
    id INT NOT NULL AUTO_INCREMENT,
    company_name VARCHAR(255) NOT NULL,
    slack_channel VARCHAR(100) NULL,
    is_active TINYINT(1) NOT NULL DEFAULT 1,

    PRIMARY KEY (id),
    UNIQUE KEY uq_companies_company_name (company_name)

) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;


DESCRIBE companies;

INSERT IGNORE INTO companies
    (company_name, slack_channel, is_active)
VALUES
    ('NextGen Solutions Corporation', NULL, 1),
    ('Advanced American Technologies, Inc.', NULL, 1),
    ('Aspire Technologies', NULL, 1);

select * from companies;


CREATE TABLE IF NOT EXISTS items (
    id INT AUTO_INCREMENT PRIMARY KEY,
    item_id VARCHAR(100) NOT NULL UNIQUE,
    item_name VARCHAR(255) NOT NULL,
    category VARCHAR(100) DEFAULT NULL,

    company_id INT NOT NULL,
    employee_name VARCHAR(255) DEFAULT NULL,
    employee_id INT DEFAULT NULL,

    issue_date DATETIME(3) NOT NULL,
    expiry_date DATETIME(3) NOT NULL,

    renewal_duration_years TINYINT UNSIGNED NOT NULL DEFAULT 1,
    renewal_cycle_id VARCHAR(100) DEFAULT NULL,

    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    CONSTRAINT fk_items_company
        FOREIGN KEY (company_id)
        REFERENCES companies(id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,

    CONSTRAINT fk_items_employee
        FOREIGN KEY (employee_id)
        REFERENCES employees(id)
        ON UPDATE CASCADE
        ON DELETE SET NULL,

    INDEX idx_items_company_id (company_id),
    INDEX idx_items_employee_id (employee_id),
    INDEX idx_items_expiry_date (expiry_date)

) ENGINE=InnoDB
  DEFAULT CHARSET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;

DESCRIBE items;

SELECT * from items;




USE reminder_management;

CREATE TABLE IF NOT EXISTS reminder_rules (
    id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    rule_code VARCHAR(50) NOT NULL,
    name VARCHAR(100) NOT NULL,
    interval_unit ENUM('months', 'days') NOT NULL,
    interval_value SMALLINT UNSIGNED NOT NULL,
    enabled TINYINT(1) NOT NULL DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (id),
    UNIQUE KEY uq_reminder_rules_rule_code (rule_code),
    UNIQUE KEY uq_reminder_rules_interval (interval_unit, interval_value)
) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;

 DESCRIBE reminder_rules;

 INSERT IGNORE INTO reminder_rules
    (rule_code, name, interval_unit, interval_value, enabled)
VALUES
    ('6_MONTHS', '6 Months Before', 'months', 6, 1),
    ('5_MONTHS', '5 Months Before', 'months', 5, 1),
    ('4_MONTHS', '4 Months Before', 'months', 4, 1),
    ('3_MONTHS', '3 Months Before', 'months', 3, 1),
    ('2_MONTHS', '2 Months Before', 'months', 2, 1),
    ('1_MONTH', '1 Month Before', 'months', 1, 1),
    ('DAILY', 'Daily Reminder', 'days', 1, 1),
    ('EXPIRY_DAY', 'On Expiry Date', 'days', 0, 1);

SELECT * FROM reminder_rules;



USE reminder_management;

CREATE TABLE IF NOT EXISTS recipients (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    employee_id INT NULL,
    company_id INT NULL,
    item_record_id INT NULL,
    email VARCHAR(254) NULL,
    email_enabled TINYINT(1) NOT NULL DEFAULT 1,
    sms_enabled TINYINT(1) NOT NULL DEFAULT 1,
    slack_enabled TINYINT(1) NOT NULL DEFAULT 1,
    slack_user_id VARCHAR(100) NULL,
    slack_channel VARCHAR(100) NULL,
    status ENUM('active', 'inactive') NOT NULL DEFAULT 'active',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (id),
    UNIQUE KEY uq_recipients_employee (employee_id),

    CONSTRAINT fk_recipients_employee
        FOREIGN KEY (employee_id)
        REFERENCES employees(id)
        ON DELETE RESTRICT,

    CONSTRAINT fk_recipients_company
        FOREIGN KEY (company_id)
        REFERENCES companies(id),

    CONSTRAINT fk_recipients_item
        FOREIGN KEY (item_record_id)
        REFERENCES items(id)

) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;

DESCRIBE recipients;

SELECT * from recipients;

CREATE TABLE IF NOT EXISTS item_reminder_settings (
    item_record_id INT NOT NULL,
    reminder_time TIME NULL,
    email_enabled TINYINT(1) NOT NULL DEFAULT 0,
    slack_enabled TINYINT(1) NOT NULL DEFAULT 0,
    PRIMARY KEY (item_record_id),
    CONSTRAINT fk_item_reminder_settings_item
        FOREIGN KEY (item_record_id)
        REFERENCES items(id)
        ON DELETE CASCADE
) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS item_reminder_rules (
    item_record_id INT NOT NULL,
    reminder_rule_id INT UNSIGNED NOT NULL,
    PRIMARY KEY (item_record_id, reminder_rule_id),
    KEY idx_item_reminder_rules_rule (reminder_rule_id, item_record_id),
    CONSTRAINT fk_item_reminder_rules_item
        FOREIGN KEY (item_record_id)
        REFERENCES items(id)
        ON DELETE CASCADE,
    CONSTRAINT fk_item_reminder_rules_rule
        FOREIGN KEY (reminder_rule_id)
        REFERENCES reminder_rules(id)
        ON DELETE RESTRICT
) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS item_reminder_recipients (
    item_record_id INT NOT NULL,
    recipient_id BIGINT UNSIGNED NOT NULL,
    PRIMARY KEY (item_record_id, recipient_id),
    KEY idx_item_reminder_recipients_recipient (recipient_id, item_record_id),
    CONSTRAINT fk_item_reminder_recipients_item
        FOREIGN KEY (item_record_id)
        REFERENCES items(id)
        ON DELETE CASCADE,
    CONSTRAINT fk_item_reminder_recipients_recipient
        FOREIGN KEY (recipient_id)
        REFERENCES recipients(id)
        ON DELETE RESTRICT
) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;



USE reminder_management;

CREATE TABLE IF NOT EXISTS scheduler_runs (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    run_type ENUM('manual', 'automatic') NOT NULL,
    started_at DATETIME(3) NOT NULL,
    completed_at DATETIME(3) NULL,
    timezone_snapshot VARCHAR(64) NOT NULL,

    status ENUM(
        'running',
        'completed',
        'completed_with_failures',
        'failed',
        'paused'
    ) NOT NULL DEFAULT 'running',

    items_checked INT UNSIGNED NOT NULL DEFAULT 0,
    reminders_found INT UNSIGNED NOT NULL DEFAULT 0,
    notifications_processed INT UNSIGNED NOT NULL DEFAULT 0,
    succeeded INT UNSIGNED NOT NULL DEFAULT 0,
    failed INT UNSIGNED NOT NULL DEFAULT 0,
    duplicate_skips INT UNSIGNED NOT NULL DEFAULT 0,

    error_message TEXT NULL,
    triggered_by_admin_id INT NULL,

    PRIMARY KEY (id),

    CONSTRAINT fk_scheduler_runs_admin
        FOREIGN KEY (triggered_by_admin_id)
        REFERENCES admins(id)
        ON DELETE SET NULL,

    INDEX idx_run_started (started_at),
    INDEX idx_run_status_date (status, started_at)

) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;


DESCRIBE scheduler_runs;



USE reminder_management;

CREATE TABLE IF NOT EXISTS scheduler_settings (
    id TINYINT UNSIGNED NOT NULL,
    enabled TINYINT(1) NOT NULL DEFAULT 1,
    execution_time TIME NOT NULL DEFAULT '09:00:00',
    stop_all_messages TINYINT(1) NOT NULL DEFAULT 0,
    last_execution_at DATETIME(3) NULL,
    next_execution_at DATETIME(3) NULL,
    updated_by INT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (id),

    CONSTRAINT fk_scheduler_settings_admin
        FOREIGN KEY (updated_by)
        REFERENCES admins(id)
        ON DELETE SET NULL

) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;

INSERT IGNORE INTO scheduler_settings (
    id,
    enabled,
    execution_time,
    stop_all_messages,
    updated_by
)
VALUES (1, 1, '09:00:00', 0, NULL);


SELECT * FROM scheduler_settings;



CREATE TABLE IF NOT EXISTS notification_templates (
    id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    channel ENUM('email', 'sms', 'slack') NOT NULL,
    name VARCHAR(100) NOT NULL,
    subject VARCHAR(255) NULL,
    body LONGTEXT NOT NULL,
    enabled TINYINT(1) NOT NULL DEFAULT 1,
    updated_by INT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (id),
    UNIQUE KEY uq_notification_templates_channel (channel),

    CONSTRAINT fk_notification_templates_admin
        FOREIGN KEY (updated_by)
        REFERENCES admins(id)
        ON DELETE SET NULL

) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;


USE reminder_management;

INSERT INTO notification_templates
    (channel, name, subject, body, enabled)
VALUES

-- 1. EMAIL TEMPLATE
(
    'email',
    'Email Reminder',
    'Certificate Expiry Reminder',
    'Dear Team,

Company Name: {{company_name}}

Subject: {{subject}}

Item: {{item_name}}

Expiry Date: {{expiry_date}}

Reminder: {{reminder_name}}

Please take the necessary action before it''s expiry date.',
    1
),

-- 2. SMS TEMPLATE
(
    'sms',
    'SMS Reminder',
    NULL,
    'Reminder: {{item_name}} expires on {{expiry_date}}. Company: {{company_name}}. Please take the necessary action before it''s expiry date.',
    1
),

-- 3. SLACK TEMPLATE
(
    'slack',
    'Slack Reminder',
    NULL,
    'Hello team,

🏢 *Company Name:* {{company_name}}

📢 *Subject:* {{subject}}

📦 *Item:* {{item_name}}

⏳ *Expiry Date:* {{expiry_date}}

⏰ *Reminder:* {{reminder_name}}

Please take the necessary action before it''s expiry date.',
    1
);


USE reminder_management;

USE reminder_management;

UPDATE notification_templates
SET
    subject = NULL,
    body = CASE

        -- EMAIL
        WHEN channel = 'email' THEN
            'Hello team,

This is a reminder that your {{item_name}} is approaching its expiry date.

Company Name: {{company_name}}

Item: {{item_name}}

Expiry Date: {{expiry_date}}

Reminder: {{reminder_name}}

Please take the necessary action before it''s expiry date.'

        -- SMS
        WHEN channel = 'sms' THEN
            'This is a reminder that your {{item_name}} is approaching its expiry date. Company Name: {{company_name}}. Expiry Date: {{expiry_date}}. Reminder: {{reminder_name}}. Please take the necessary action before it''s expiry date.'

        -- SLACK
        WHEN channel = 'slack' THEN
            'Hello team,

This is a reminder that your {{item_name}} is approaching its expiry date.

🏢 *Company Name:* {{company_name}}

📦 *Item:* {{item_name}}

⏳ *Expiry Date:* {{expiry_date}}

⏰ *Reminder:* {{reminder_name}}

Please take the necessary action before it''s expiry date.'

    END
WHERE channel IN ('email', 'sms', 'slack');


USE reminder_management;

UPDATE notification_templates
SET body =
'Hello team,

🏢 *Company Name:* {{company_name}}

📢 *Subject:* This is a reminder that your {{item_name}} is approaching its expiry date.

📦 *Item:* {{item_name}}

⏳ *Expiry Date:* {{expiry_date}}

⏰ *Reminder:* {{reminder_name}}

Please take the necessary action before it''s expiry date.'
WHERE channel = 'slack';

SELECT * FROM notification_templates;



USE reminder_management;

CREATE TABLE IF NOT EXISTS certificate_renewals (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    item_record_id INT NOT NULL,
    employee_id INT NULL,
    previous_issue_date DATETIME(3) NOT NULL,
    previous_expiry_date DATETIME(3) NOT NULL,
    new_issue_date DATETIME(3) NOT NULL,
    new_expiry_date DATETIME(3) NOT NULL,
    renewal_method ENUM(
        'extend_existing_expiry',
        'renewal_date',
        'manual'
    ) NOT NULL,
    renewal_duration_years TINYINT UNSIGNED NOT NULL,
    previous_cycle_id VARCHAR(36) NULL,
    new_cycle_id VARCHAR(36) NULL,
    confirmed_by_admin_id INT NULL,
    confirmed_via ENUM('web', 'slack') NOT NULL DEFAULT 'web',
    confirmed_at DATETIME(3) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (id),

    CONSTRAINT fk_certificate_renewals_item
        FOREIGN KEY (item_record_id)
        REFERENCES items(id),

    CONSTRAINT fk_certificate_renewals_employee
        FOREIGN KEY (employee_id)
        REFERENCES employees(id),

    CONSTRAINT fk_certificate_renewals_admin
        FOREIGN KEY (confirmed_by_admin_id)
        REFERENCES admins(id)
        ON DELETE SET NULL

) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;








CREATE TABLE reminder_log (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    scheduler_run_id BIGINT UNSIGNED NULL,
    item_record_id INT NOT NULL,
    employee_id INT NULL,
    recipient_id BIGINT UNSIGNED NULL,
    reminder_rule_id INT UNSIGNED NOT NULL,
    channel ENUM('email', 'sms', 'slack') NOT NULL,
    renewal_cycle_id VARCHAR(36) NULL,
    scheduled_date DATE NOT NULL,
    scheduled_time TIME NOT NULL,
    timezone_snapshot VARCHAR(64) NOT NULL,
    status ENUM(
        'scheduled',
        'pending',
        'sent',
        'delivered',
        'failed',
        'retrying',
        'skipped'
    ) NOT NULL,
    sent_at DATETIME(3) NULL,
    delivered_at DATETIME(3) NULL,
    retry_count INT UNSIGNED DEFAULT 0,
    error_message TEXT NULL,
    recipient_snapshot VARCHAR(255) NULL,
    message_snapshot LONGTEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    FOREIGN KEY (scheduler_run_id)
        REFERENCES scheduler_runs(id)
        ON DELETE SET NULL,

    FOREIGN KEY (item_record_id)
        REFERENCES items(id)
        ON DELETE RESTRICT,

    FOREIGN KEY (employee_id)
        REFERENCES employees(id)
        ON DELETE RESTRICT,

    FOREIGN KEY (recipient_id)
        REFERENCES recipients(id)
        ON DELETE RESTRICT,

    FOREIGN KEY (reminder_rule_id)
        REFERENCES reminder_rules(id)
        ON DELETE RESTRICT,

    UNIQUE KEY uq_reminder_cycle_notification (
        item_record_id,
        reminder_rule_id,
        channel,
        (COALESCE(renewal_cycle_id, '')),
        scheduled_date
    ),
    INDEX idx_reminder_status_date (scheduled_date, status),
    INDEX idx_reminder_employee (employee_id, scheduled_date),
    INDEX idx_reminder_scheduler (scheduler_run_id)
);


SHOW TABLES LIKE 'certificate_renewals';
DESCRIBE reminder_log;

DESCRIBE certificate_renewals;




SELECT COUNT(*) AS certificate_renewals_count
FROM certificate_renewals;

SELECT COUNT(*) AS reminder_log_count
FROM reminder_log;

SHOW TABLES LIKE 'reminder_log';

USE reminder_management;

CREATE TABLE IF NOT EXISTS reminder_log_attempts (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    reminder_log_id BIGINT UNSIGNED NOT NULL,
    attempt_number INT UNSIGNED NOT NULL,
    attempted_at DATETIME(3) NOT NULL,
    status ENUM(
        'pending',
        'sent',
        'delivered',
        'failed',
        'skipped'
    ) NOT NULL,
    error_message TEXT NULL,
    provider_message_id VARCHAR(255) NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (id),
    UNIQUE KEY uq_reminder_attempt (reminder_log_id, attempt_number),

    CONSTRAINT fk_reminder_attempts_log
        FOREIGN KEY (reminder_log_id)
        REFERENCES reminder_log(id)
        ON DELETE CASCADE

) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;



DESCRIBE reminder_log_attempts;

USE reminder_management;

USE reminder_management;

CREATE TABLE IF NOT EXISTS activity_logs (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    admin_id INT NULL,
    category VARCHAR(50) NOT NULL,
    action VARCHAR(100) NOT NULL,
    description TEXT NOT NULL,
    entity_type VARCHAR(50) NULL,
    entity_id VARCHAR(100) NULL,
    employee_id INT NULL,
    item_record_id INT NULL,
    scheduler_run_id BIGINT UNSIGNED NULL,
    details JSON NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (id),

    KEY idx_activity_admin (admin_id),
    KEY idx_activity_category (category),
    KEY idx_activity_created (created_at),
    KEY idx_activity_employee (employee_id),
    KEY idx_activity_item (item_record_id),
    KEY idx_activity_scheduler_run (scheduler_run_id),

    CONSTRAINT fk_activity_logs_admin
        FOREIGN KEY (admin_id)
        REFERENCES admins(id)
        ON DELETE SET NULL,

    CONSTRAINT fk_activity_logs_employee
        FOREIGN KEY (employee_id)
        REFERENCES employees(id)
        ON DELETE SET NULL,

    CONSTRAINT fk_activity_logs_item
        FOREIGN KEY (item_record_id)
        REFERENCES items(id)
        ON DELETE SET NULL,

    CONSTRAINT fk_activity_logs_scheduler_run
        FOREIGN KEY (scheduler_run_id)
        REFERENCES scheduler_runs(id)
        ON DELETE SET NULL

) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;


SHOW TABLES LIKE 'activity_logs';
DESCRIBE activity_logs;






USE reminder_management;

CREATE TABLE IF NOT EXISTS application_settings (
    id TINYINT UNSIGNED NOT NULL,
    organization_name VARCHAR(150) NOT NULL,
    timezone VARCHAR(100) NOT NULL DEFAULT 'America/New_York',
    date_format VARCHAR(20) NOT NULL DEFAULT 'MM/DD/YYYY',
    language VARCHAR(50) NOT NULL DEFAULT 'English',
    week_starts_on ENUM('Sunday', 'Monday') NOT NULL DEFAULT 'Monday',
    email_enabled TINYINT(1) NOT NULL DEFAULT 1,
    in_app_enabled TINYINT(1) NOT NULL DEFAULT 1,
    browser_notifications_enabled TINYINT(1) NOT NULL DEFAULT 0,
    daily_digest_enabled TINYINT(1) NOT NULL DEFAULT 0,
    reminders_enabled TINYINT(1) NOT NULL DEFAULT 1,
    include_expired TINYINT(1) NOT NULL DEFAULT 1,
    default_reminder_days JSON NULL,
    updated_by INT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (id),

    CONSTRAINT fk_application_settings_admin
        FOREIGN KEY (updated_by)
        REFERENCES admins(id)
        ON DELETE SET NULL

) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;

DESCRIBE application_settings;


INSERT IGNORE INTO application_settings (
    id,
    organization_name,
    timezone,
    date_format,
    language,
    week_starts_on,
    email_enabled,
    in_app_enabled,
    browser_notifications_enabled,
    daily_digest_enabled,
    reminders_enabled,
    include_expired,
    default_reminder_days,
    updated_by
)
VALUES (
    1,
    'Reminder Management System',
    'America/New_York',
    'MM/DD/YYYY',
    'English',
    'Monday',
    1,
    1,
    0,
    0,
    1,
    1,
    '[180,150,120,90,60,30,14,1,0]',
    NULL
);

SELECT * FROM application_settings;



USE reminder_management;

CREATE TABLE IF NOT EXISTS admin_preferences (
    admin_id INT NOT NULL,
    display_name VARCHAR(100) NULL,
    theme ENUM('light', 'dark', 'system') NOT NULL DEFAULT 'system',
    compact_mode TINYINT(1) NOT NULL DEFAULT 0,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (admin_id),

    CONSTRAINT fk_admin_preferences_admin
        FOREIGN KEY (admin_id)
        REFERENCES admins(id)
        ON DELETE CASCADE

) ENGINE=InnoDB
  DEFAULT CHARACTER SET=utf8mb4
  COLLATE=utf8mb4_0900_ai_ci;

DESCRIBE admin_preferences;

USE reminder_management;

SHOW TABLES;


SELECT * FROM companies;

SELECT * FROM reminder_rules;

SELECT * FROM scheduler_settings;

SELECT * FROM notification_templates;

SELECT * FROM application_settings;




SELECT 'admins' AS table_name, COUNT(*) AS total_records FROM admins
UNION ALL
SELECT 'employees', COUNT(*) FROM employees
UNION ALL
SELECT 'companies', COUNT(*) FROM companies
UNION ALL
SELECT 'reminder_rules', COUNT(*) FROM reminder_rules
UNION ALL
SELECT 'items', COUNT(*) FROM items
UNION ALL
SELECT 'recipients', COUNT(*) FROM recipients
UNION ALL
SELECT 'scheduler_runs', COUNT(*) FROM scheduler_runs
UNION ALL
SELECT 'scheduler_settings', COUNT(*) FROM scheduler_settings
UNION ALL
SELECT 'notification_templates', COUNT(*) FROM notification_templates
UNION ALL
SELECT 'certificate_renewals', COUNT(*) FROM certificate_renewals
UNION ALL
SELECT 'reminder_log', COUNT(*) FROM reminder_log
UNION ALL
SELECT 'reminder_log_attempts', COUNT(*) FROM reminder_log_attempts
UNION ALL
SELECT 'activity_logs', COUNT(*) FROM activity_logs
UNION ALL
SELECT 'application_settings', COUNT(*) FROM application_settings
UNION ALL
SELECT 'admin_preferences', COUNT(*) FROM admin_preferences;







