-- Preserve current employee assignments while allowing unassigned items.
ALTER TABLE items
    MODIFY COLUMN employee_id INT NULL;
