-- DATE values are converted to midnight; all other records and constraints remain intact.
-- Run after 20261201_certificate_renewal.sql.
ALTER TABLE items
    MODIFY COLUMN issue_date DATETIME(3) NOT NULL,
    MODIFY COLUMN expiry_date DATETIME(3) NOT NULL;

ALTER TABLE certificate_renewals
    MODIFY COLUMN previous_issue_date DATETIME(3) NOT NULL,
    MODIFY COLUMN previous_expiry_date DATETIME(3) NOT NULL,
    MODIFY COLUMN renewal_date DATETIME(3) NOT NULL,
    MODIFY COLUMN new_expiry_date DATETIME(3) NOT NULL;
