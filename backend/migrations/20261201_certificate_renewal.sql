-- Certificate renewal support. This migration is additive and preserves existing records.

ALTER TABLE items
    ADD COLUMN renewal_duration_years TINYINT UNSIGNED NOT NULL DEFAULT 1 AFTER expiry_date,
    ADD COLUMN renewal_cycle_id VARCHAR(36) NULL AFTER renewal_duration_years;

ALTER TABLE reminder_log
    ADD COLUMN renewal_cycle_id VARCHAR(36) NULL AFTER channel,
    ADD INDEX idx_reminder_cycle (renewal_cycle_id);

UPDATE items
SET renewal_cycle_id = UUID()
WHERE renewal_cycle_id IS NULL;

UPDATE reminder_log AS rl
JOIN items AS i ON i.id = rl.item_record_id
SET rl.renewal_cycle_id = i.renewal_cycle_id
WHERE rl.renewal_cycle_id IS NULL;

CREATE TABLE certificate_renewals (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    item_record_id INT NOT NULL,
    employee_id INT NOT NULL,
    previous_issue_date DATETIME(3) NOT NULL,
    previous_expiry_date DATETIME(3) NOT NULL,
    renewal_date DATETIME(3) NOT NULL,
    new_expiry_date DATETIME(3) NOT NULL,
    renewal_method ENUM(
        'extend_existing_expiry',
        'renewal_date',
        'manual'
    ) NOT NULL,
    renewal_duration_years TINYINT UNSIGNED NOT NULL,
    previous_cycle_id VARCHAR(36) NOT NULL,
    new_cycle_id VARCHAR(36) NOT NULL,
    confirmed_by_admin_id INT NULL,
    confirmed_via ENUM('web', 'slack') NOT NULL,
    confirmed_at DATETIME(3) NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT fk_renewal_item
        FOREIGN KEY (item_record_id) REFERENCES items(id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_renewal_employee
        FOREIGN KEY (employee_id) REFERENCES employees(id)
        ON DELETE RESTRICT,
    CONSTRAINT fk_renewal_admin
        FOREIGN KEY (confirmed_by_admin_id) REFERENCES admins(id)
        ON DELETE SET NULL,

    UNIQUE KEY uq_renewal_previous_cycle (
        item_record_id,
        previous_cycle_id
    ),
    INDEX idx_renewal_item_date (
        item_record_id,
        confirmed_at
    )
) ENGINE=InnoDB DEFAULT CHARACTER SET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
