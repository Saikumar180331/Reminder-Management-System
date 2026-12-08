-- Preserve every existing recipient and channel setting.
-- Legacy records remain unassigned until an administrator selects a company and item.
-- Run after 20261202_company_based_reminders.sql.
ALTER TABLE recipients
    MODIFY COLUMN employee_id INT NULL,
    ADD COLUMN company_id INT NULL,
    ADD COLUMN item_record_id INT NULL,
    ADD KEY idx_recipient_company (company_id),
    ADD KEY idx_recipient_item (item_record_id),
    ADD CONSTRAINT fk_recipients_company
        FOREIGN KEY (company_id)
        REFERENCES companies(id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT,
    ADD CONSTRAINT fk_recipients_item
        FOREIGN KEY (item_record_id)
        REFERENCES items(id)
        ON UPDATE CASCADE
        ON DELETE RESTRICT;
