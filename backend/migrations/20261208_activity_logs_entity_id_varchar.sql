-- Preserve existing activity-log identifiers while allowing string entity IDs.
ALTER TABLE activity_logs
    MODIFY COLUMN entity_id VARCHAR(100) NULL;
