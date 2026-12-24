-- Add item-specific reminder configuration without changing existing delivery
-- history. Run after the company and recipient association migrations, and
-- after reminder_log_attempts has been created.

INSERT IGNORE INTO reminder_rules
    (rule_code, name, interval_unit, interval_value, enabled)
VALUES
    ('6_MONTHS', '6 Months Before', 'months', 6, 1),
    ('5_MONTHS', '5 Months Before', 'months', 5, 1),
    ('4_MONTHS', '4 Months Before', 'months', 4, 1);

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

-- Preserve the prior global behavior for existing items. Newly added rules
-- are intentionally not selected automatically for existing items.
INSERT IGNORE INTO item_reminder_settings (
    item_record_id,
    reminder_time,
    email_enabled,
    slack_enabled
)
SELECT id, NULL, 1, 1
FROM items;

INSERT IGNORE INTO item_reminder_rules (item_record_id, reminder_rule_id)
SELECT items.id, rules.id
FROM items
CROSS JOIN reminder_rules AS rules
WHERE rules.enabled = 1
    AND rules.rule_code IN (
        '3_MONTHS',
        '2_MONTHS',
        '1_MONTH',
        'DAILY',
        'EXPIRY_DAY'
    );

INSERT IGNORE INTO item_reminder_recipients (item_record_id, recipient_id)
SELECT item_record_id, id
FROM recipients
WHERE item_record_id IS NOT NULL;

-- Review this postcondition result before proceeding. It must return all
-- eight canonical rules with validation_status = 'OK' and no mismatches.
SELECT
    expected.rule_code,
    expected.name AS expected_name,
    expected.interval_unit AS expected_interval_unit,
    expected.interval_value AS expected_interval_value,
    actual.name AS actual_name,
    actual.interval_unit AS actual_interval_unit,
    actual.interval_value AS actual_interval_value,
    CASE
        WHEN actual.id IS NOT NULL
            AND actual.name = expected.name
            AND actual.interval_unit = expected.interval_unit
            AND actual.interval_value = expected.interval_value
        THEN 'OK'
        ELSE 'ERROR'
    END AS validation_status
FROM (
    SELECT '6_MONTHS' AS rule_code, '6 Months Before' AS name,
        'months' AS interval_unit, 6 AS interval_value
    UNION ALL
    SELECT '5_MONTHS', '5 Months Before', 'months', 5
    UNION ALL
    SELECT '4_MONTHS', '4 Months Before', 'months', 4
    UNION ALL
    SELECT '3_MONTHS', '3 Months Before', 'months', 3
    UNION ALL
    SELECT '2_MONTHS', '2 Months Before', 'months', 2
    UNION ALL
    SELECT '1_MONTH', '1 Month Before', 'months', 1
    UNION ALL
    SELECT 'DAILY', 'Daily Reminder', 'days', 1
    UNION ALL
    SELECT 'EXPIRY_DAY', 'On Expiry Date', 'days', 0
) AS expected
LEFT JOIN reminder_rules AS actual
    ON actual.rule_code = expected.rule_code
ORDER BY expected.interval_unit, expected.interval_value DESC;
