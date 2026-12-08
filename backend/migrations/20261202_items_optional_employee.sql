-- Preserve current employee assignments while allowing unassigned items.
-- Run after 20261202_company_based_reminders.sql.
ALTER TABLE items
    MODIFY COLUMN employee_id INT NULL;
