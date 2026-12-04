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

ALTER TABLE items
ADD COLUMN employee_id INT NULL AFTER employee_name;

CREATE TABLE items (
    id INT AUTO_INCREMENT PRIMARY KEY,
    item_id VARCHAR(50) UNIQUE NOT NULL,
    item_name VARCHAR(150) NOT NULL,
    category VARCHAR(100) NOT NULL,
    employee_name VARCHAR(150),
    issue_date DATETIME(3) NOT NULL,
    expiry_date DATETIME(3) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP
);
DESCRIBE items;

SELECT * from items;
SELECT id, item_id, item_name, employee_name
FROM items;

ALTER TABLE items
ADD COLUMN employee_id INT NULL AFTER employee_name;

ALTER TABLE items
ADD CONSTRAINT fk_items_employee
FOREIGN KEY (employee_id)
REFERENCES employees(id)
ON DELETE RESTRICT
ON UPDATE CASCADE;

ALTER TABLE items
MODIFY employee_id INT NULL;


SHOW CREATE TABLE items;


UPDATE items i
JOIN employees e
    ON LOWER(TRIM(i.employee_name)) = LOWER(TRIM(e.name))
SET i.employee_id = e.id
WHERE i.employee_id IS NULL
AND (
    SELECT COUNT(*)
    FROM employees e2
    WHERE LOWER(TRIM(e2.name)) = LOWER(TRIM(i.employee_name))
) = 1;


SELECT *
FROM items
WHERE employee_id IS NULL;


CREATE TABLE recipients (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    employee_id INT NOT NULL UNIQUE,
    email_enabled TINYINT(1) DEFAULT 1,
    sms_enabled TINYINT(1) DEFAULT 1,
    slack_enabled TINYINT(1) DEFAULT 0,
    slack_user_id VARCHAR(100) NULL,
    slack_channel VARCHAR(100) NULL,
    status ENUM('active', 'inactive') DEFAULT 'active',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    FOREIGN KEY (employee_id)
        REFERENCES employees(id)
        ON DELETE RESTRICT,

    INDEX idx_recipient_status (status)
);

ALTER TABLE recipients
MODIFY slack_enabled TINYINT(1) DEFAULT 1;

DESCRIBE recipients;

select * from recipients;

SELECT
    r.*,
    e.name,
    e.email,
    e.phone
FROM recipients r
JOIN employees e
ON r.employee_id = e.id;




CREATE TABLE reminder_rules (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    rule_code VARCHAR(50) NOT NULL UNIQUE,
    name VARCHAR(100) NOT NULL,
    interval_unit ENUM('months', 'days') NOT NULL,
    interval_value SMALLINT UNSIGNED NOT NULL,
    enabled TINYINT(1) DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    UNIQUE KEY uq_reminder_interval (interval_unit, interval_value),
    INDEX idx_rule_enabled (enabled)
);

DESCRIBE reminder_rules;

INSERT INTO reminder_rules
(rule_code, name, interval_unit, interval_value, enabled)
VALUES
('6_MONTHS', '6 Months Before', 'months', 6, 1),
('5_MONTHS', '5 Months Before', 'months', 5, 1),
('4_MONTHS', '4 Months Before', 'months', 4, 1),
('3_MONTHS', '3 Months Before', 'months', 3, 1),
('2_MONTHS', '2 Months Before', 'months', 2, 1),
('1_MONTH', '1 Month Before', 'months', 1, 1),
('14_DAYS', '14 Days Before', 'days', 14, 1),
('1_DAY', '1 Day Before', 'days', 1, 1),
('EXPIRY_DAY', 'On Expiry Date', 'days', 0, 1);

SELECT * FROM reminder_rules;



CREATE TABLE scheduler_settings (
    id TINYINT UNSIGNED PRIMARY KEY,
    enabled TINYINT(1) DEFAULT 1,
    execution_time TIME NOT NULL DEFAULT '09:00:00',
    stop_all_messages TINYINT(1) DEFAULT 0,
    last_execution_at DATETIME(3) NULL,
    next_execution_at DATETIME(3) NULL,
    updated_by INT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    FOREIGN KEY (updated_by)
        REFERENCES admins(id)
        ON DELETE SET NULL
);
DESCRIBE scheduler_settings;




CREATE TABLE scheduler_runs (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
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
    ) DEFAULT 'running',
    items_checked INT UNSIGNED DEFAULT 0,
    reminders_found INT UNSIGNED DEFAULT 0,
    notifications_processed INT UNSIGNED DEFAULT 0,
    succeeded INT UNSIGNED DEFAULT 0,
    failed INT UNSIGNED DEFAULT 0,
    duplicate_skips INT UNSIGNED DEFAULT 0,
    error_message TEXT NULL,
    triggered_by_admin_id INT NULL,

    FOREIGN KEY (triggered_by_admin_id)
        REFERENCES admins(id)
        ON DELETE SET NULL,

    INDEX idx_run_started (started_at),
    INDEX idx_run_status_date (status, started_at)
);

DESCRIBE scheduler_runs;



CREATE TABLE notification_templates (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    channel ENUM('email', 'sms', 'slack') NOT NULL UNIQUE,
    name VARCHAR(100) NOT NULL,
    subject VARCHAR(500) NULL,
    body LONGTEXT NOT NULL,
    enabled TINYINT(1) DEFAULT 1,
    updated_by INT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    FOREIGN KEY (updated_by)
        REFERENCES admins(id)
        ON DELETE SET NULL
);

DESCRIBE notification_templates;

UPDATE notification_templates
SET body = REPLACE(
    body,
    '\\*{item_name}\\*',
    '*{item_name}*'
)
WHERE channel = 'slack';

SELECT channel, body
FROM notification_templates
WHERE channel = 'slack';

SELECT * FROM notification_templates;


INSERT INTO notification_templates
(channel, name, subject, body, enabled)
VALUES
(
    'email',
    'Expiry Reminder Email',
    'Reminder: Your {item_name} is expiring soon',
    'Dear {employee_name},

This is a reminder that your {item_name} is approaching its expiry date.

Item: {item_name}
Expiry Date: {expiry_date}
Reminder: {reminder_interval}

Please take the necessary action before the expiry date.

Regards,
{company_name}
Reminder Management System',
    1
),
(
    'sms',
    'Expiry Reminder SMS',
    NULL,
    'Hello {employee_name}, your {item_name} will expire on {expiry_date}. Please renew it before the expiry date. - Reminder Management System',
    1
),
(
    'slack',
    'Expiry Reminder Slack',
    NULL,
    'Hello {employee_name},

Your item *{item_name}* is approaching its expiry date.

Expiry Date: {expiry_date}
Reminder: {reminder_interval}

Please take the necessary action before the expiry date.

Regards,
{company_name}',
    1
);


SELECT channel, name, body, enabled
FROM notification_templates;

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
        (COALESCE(renewal_cycle_id, ''))
    ),
    INDEX idx_reminder_status_date (scheduled_date, status),
    INDEX idx_reminder_employee (employee_id, scheduled_date),
    INDEX idx_reminder_scheduler (scheduler_run_id)
);
DESCRIBE reminder_log;



CREATE TABLE reminder_log_attempts (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    reminder_log_id BIGINT UNSIGNED NOT NULL,
    attempt_number INT UNSIGNED NOT NULL,
    attempted_at DATETIME(3) NOT NULL,
    status ENUM(
        'pending',
        'sent',
        'delivered',
        'failed'
    ) NOT NULL,
    error_message TEXT NULL,
    provider_message_id VARCHAR(200) NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    FOREIGN KEY (reminder_log_id)
        REFERENCES reminder_log(id)
        ON DELETE RESTRICT,

    UNIQUE KEY uq_reminder_attempt (
        reminder_log_id,
        attempt_number
    ),

    INDEX idx_attempted_at (attempted_at)
);

DESCRIBE reminder_log_attempts;

CREATE TABLE activity_logs (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    admin_id INT NULL,
    category VARCHAR(40) NOT NULL,
    action VARCHAR(100) NOT NULL,
    description TEXT NOT NULL,
    entity_type VARCHAR(40) NULL,
    entity_id VARCHAR(100) NULL,
    employee_id INT NULL,
    item_record_id INT NULL,
    scheduler_run_id BIGINT UNSIGNED NULL,
    details JSON NULL,
    created_at DATETIME(3) DEFAULT CURRENT_TIMESTAMP(3),

    FOREIGN KEY (admin_id)
        REFERENCES admins(id)
        ON DELETE SET NULL,

    FOREIGN KEY (employee_id)
        REFERENCES employees(id)
        ON DELETE SET NULL,

    FOREIGN KEY (item_record_id)
        REFERENCES items(id)
        ON DELETE SET NULL,

    FOREIGN KEY (scheduler_run_id)
        REFERENCES scheduler_runs(id)
        ON DELETE SET NULL,

    INDEX idx_activity_created (created_at),
    INDEX idx_activity_category (category, created_at),
    INDEX idx_activity_employee (employee_id, created_at),
    INDEX idx_activity_item (item_record_id, created_at)
);

DESCRIBE activity_logs;





CREATE TABLE application_settings (
    id TINYINT UNSIGNED PRIMARY KEY,
    organization_name VARCHAR(100) NULL,
    timezone VARCHAR(64) NOT NULL DEFAULT 'America/New_York',
    date_format VARCHAR(20) DEFAULT 'MM/DD/YYYY',
    language VARCHAR(30) DEFAULT 'English',
    week_starts_on ENUM('Sunday', 'Monday') DEFAULT 'Sunday',
    email_enabled TINYINT(1) DEFAULT 1,
    in_app_enabled TINYINT(1) DEFAULT 1,
    browser_enabled TINYINT(1) DEFAULT 0,
    daily_digest TINYINT(1) DEFAULT 0,
    reminders_enabled TINYINT(1) DEFAULT 1,
    include_expired TINYINT(1) DEFAULT 0,
    default_reminder_days JSON NULL,
    updated_by INT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    FOREIGN KEY (updated_by)
        REFERENCES admins(id)
        ON DELETE SET NULL
);

DESCRIBE application_settings;

SELECT * FROM application_settings;



CREATE TABLE admin_preferences (
    admin_id INT PRIMARY KEY,
    display_name VARCHAR(100) NULL,
    theme ENUM('light', 'dark', 'system') DEFAULT 'system',
    compact_mode TINYINT(1) DEFAULT 0,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    FOREIGN KEY (admin_id)
        REFERENCES admins(id)
        ON DELETE CASCADE
);

DESCRIBE admin_preferences;

SELECT * FROM admin_preferences;


INSERT INTO scheduler_settings
(id, enabled, execution_time, stop_all_messages,
 last_execution_at, next_execution_at, updated_by)
VALUES
(1, 1, '09:00:00', 0, NULL, NULL, NULL);

SELECT * FROM scheduler_settings;




INSERT INTO application_settings
(
    id,
    organization_name,
    timezone,
    date_format,
    language,
    week_starts_on,
    email_enabled,
    in_app_enabled,
    browser_enabled,
    daily_digest,
    reminders_enabled,
    include_expired,
    default_reminder_days
)
VALUES
(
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
    JSON_ARRAY(180, 150, 120, 90, 60, 30, 14, 1, 0)
);
SELECT * FROM application_settings;



SELECT COUNT(*) FROM reminder_rules;
SELECT COUNT(*) FROM scheduler_settings;
SELECT COUNT(*) FROM application_settings;


SELECT *
FROM admin_preferences;

SELECT
    id,
    action,
    description,
    created_at
FROM activity_logs
ORDER BY created_at DESC
LIMIT 10;


SELECT *
FROM reminder_log
ORDER BY id DESC;

SELECT
    i.id,
    i.item_id,
    i.item_name,
    e.name AS employee_name,
    i.expiry_date,
    TIMESTAMPDIFF(DAY, CURRENT_TIMESTAMP, i.expiry_date) AS days_remaining
FROM items i
LEFT JOIN employees e ON i.employee_id = e.id
ORDER BY i.expiry_date ASC;

SELECT *
FROM reminder_rules
ORDER BY interval_value DESC;

SELECT
    enabled,
    execution_time,
    last_execution_at,
    next_execution_at,
    stop_all_messages
FROM scheduler_settings;



SELECT *
FROM scheduler_runs
ORDER BY id DESC;


SELECT *
FROM reminder_log
ORDER BY id DESC;


SELECT *
FROM reminder_log_attempts
ORDER BY id DESC;



SELECT *
FROM scheduler_runs
ORDER BY id DESC
LIMIT 3;


SELECT
    e.id AS employee_id,
    e.name AS employee_name,
    r.id AS recipient_id,
    r.email_enabled,
    r.sms_enabled,
    r.slack_enabled,
    r.status
FROM employees e
LEFT JOIN recipients r
    ON e.id = r.employee_id;



SELECT
    i.item_id,
    i.item_name,
    i.expiry_date,
    TIMESTAMPDIFF(DAY, CURRENT_TIMESTAMP, i.expiry_date) AS days_remaining,
    e.id AS employee_id,
    e.name AS employee_name,
    r.id AS recipient_id,
    r.status AS recipient_status
FROM items i
LEFT JOIN employees e
    ON i.employee_id = e.id
LEFT JOIN recipients r
    ON e.id = r.employee_id
ORDER BY i.expiry_date ASC;


SELECT
    e.name,
    r.id AS recipient_id,
    r.email_enabled,
    r.status
FROM employees e
LEFT JOIN recipients r ON e.id = r.employee_id
WHERE e.name = 'shekar';



SELECT
    r.id AS recipient_id,
    e.id AS employee_id,
    e.name AS employee_name,
    r.status,
    r.email_enabled,
    r.sms_enabled,
    r.slack_enabled
FROM recipients r
JOIN employees e ON r.employee_id = e.id
WHERE e.name = 'Shekar';


SELECT
    i.item_name,
    i.employee_id,
    e.name AS employee_name,
    r.id AS recipient_id,
    r.status,
    r.email_enabled
FROM items i
JOIN employees e ON i.employee_id = e.id
LEFT JOIN recipients r ON e.id = r.employee_id
WHERE i.item_name = 'meeting';

SELECT
    enabled,
    execution_time,
    stop_all_messages
FROM scheduler_settings;

SELECT *
FROM scheduler_settings;

SELECT * FROM scheduler_runs
ORDER BY id DESC LIMIT 1;


SELECT * FROM reminder_log
ORDER BY id DESC LIMIT 5;




SELECT
    id,
    item_record_id,
    recipient_id,
    reminder_rule_id,
    status,
    created_at
FROM reminder_log
ORDER BY id DESC
LIMIT 5;

DESCRIBE reminder_log;


SELECT *
FROM reminder_log_attempts
ORDER BY id DESC
LIMIT 5;


DESCRIBE recipients;

DESCRIBE notification_templates;
select * from notification_templates;


DESCRIBE reminder_log_attempts;
select * from reminder_log_attempts;

DESCRIBE scheduler_settings;
select * from scheduler_settings;



SELECT
    i.id,
    i.item_name,
    i.expiry_date,
    e.name AS employee_name,
    r.status AS recipient_status,
    r.email_enabled,
    r.sms_enabled,
    r.slack_enabled,
    r.slack_channel
FROM items i
JOIN employees e ON e.id = i.employee_id
LEFT JOIN recipients r ON r.employee_id = e.id
ORDER BY i.expiry_date;


SELECT
    rule_code,
    name,
    interval_unit,
    interval_value,
    enabled
FROM reminder_rules
ORDER BY interval_value;