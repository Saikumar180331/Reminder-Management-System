import json
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from mysql.connector import Error as MySQLDatabaseError

from database import get_db_connection


class ActivityLogDatabaseUnavailableError(Exception):
    pass


class ActivityLogQueryError(Exception):
    def __init__(self, operation, database_error):
        super().__init__(operation)
        self.operation = operation
        self.database_error = database_error


class ActivityLogConfigurationError(Exception):
    pass


class ActivityLogExportTooLargeError(Exception):
    pass


EXPORT_LIMIT = 10000

_ACTIVITY_EVENTS_SQL = """
    SELECT
        CONCAT('A-', al.id) AS id,
        'activity' AS record_kind,
        al.category,
        al.action,
        al.description,
        COALESCE(a.email, 'System') AS performed_by,
        COALESCE(al.employee_id, i.employee_id) AS employee_id,
        e.name AS employee_name,
        e.email AS employee_email,
        al.item_record_id,
        i.item_id,
        i.item_name,
        NULL AS recipient_name,
        NULL AS recipient_email,
        NULL AS channel,
        NULL AS notification_status,
        NULL AS failure_reason,
        al.entity_type,
        al.entity_id,
        al.scheduler_run_id,
        CAST(ROUND(UNIX_TIMESTAMP(al.created_at) * 1000) AS UNSIGNED)
            AS created_at_ms,
        al.details
    FROM activity_logs AS al
    LEFT JOIN admins AS a ON a.id = al.admin_id
    LEFT JOIN items AS i ON i.id = al.item_record_id
    LEFT JOIN employees AS e
        ON e.id = COALESCE(al.employee_id, i.employee_id)
    WHERE NOT (
        al.category = 'Notifications'
        AND al.action IN (
            'Email Reminder Attempt',
            'Slack Reminder Attempt'
        )
    )
    UNION ALL
    SELECT
        CONCAT('R-', rl.id) AS id,
        'reminder' AS record_kind,
        'Notifications' AS category,
        CONCAT(UPPER(rl.channel), ' Reminder') AS action,
        CONCAT(
            UPPER(LEFT(rl.status, 1)),
            SUBSTRING(rl.status, 2),
            ' ',
            UPPER(rl.channel),
            ' reminder for ',
            rr.name,
            '.',
            CASE
                WHEN NULLIF(rl.error_message, '') IS NULL THEN ''
                ELSE CONCAT(' ', rl.error_message)
            END
        ) AS description,
        'System' AS performed_by,
        rl.employee_id,
        e.name AS employee_name,
        e.email AS employee_email,
        rl.item_record_id,
        i.item_id,
        i.item_name,
        e.name AS recipient_name,
        NULL AS recipient_email,
        rl.channel,
        rl.status AS notification_status,
        rl.error_message AS failure_reason,
        'reminder' AS entity_type,
        CAST(rl.id AS CHAR) AS entity_id,
        rl.scheduler_run_id,
        CAST(ROUND(UNIX_TIMESTAMP(rl.updated_at) * 1000) AS UNSIGNED)
            AS created_at_ms,
        JSON_OBJECT(
            'channel', rl.channel,
            'delivery_result', rl.status,
            'failure_reason', rl.error_message,
            'reminder_rule', rr.name,
            'scheduled_date', DATE_FORMAT(rl.scheduled_date, '%Y-%m-%d'),
            'scheduled_time', CAST(rl.scheduled_time AS CHAR),
            'timezone_snapshot', rl.timezone_snapshot,
            'retry_count', rl.retry_count
        ) AS details
    FROM reminder_log AS rl
    JOIN reminder_rules AS rr ON rr.id = rl.reminder_rule_id
    LEFT JOIN items AS i ON i.id = rl.item_record_id
    LEFT JOIN employees AS e ON e.id = rl.employee_id
"""

_SAFE_DETAIL_KEYS = {
    "fields",
    "changed_fields",
    "delivery_channel",
    "eligible_reminders",
    "sent",
    "failed",
    "skipped",
    "recovered_pending",
    "retry_scheduled",
    "channel",
    "date_format",
    "attempt_number",
    "enabled",
    "delivery_result",
    "error_code",
    "failure_reason",
    "provider_message_id",
    "employee_name",
    "item_name",
    "execution_time",
    "interval_unit",
    "interval_value",
    "items_checked",
    "reminders_found",
    "processing_records",
    "duplicate_skips",
    "no_active_recipient",
    "no_enabled_channel",
    "delivery_disabled",
    "rule_code",
    "retry_count",
    "retry_scheduled",
    "reminder_rule",
    "renewal_cycle_id",
    "scheduled_date",
    "scheduled_time",
    "status",
    "theme",
    "timezone",
    "timezone_snapshot",
    "application_email_enabled",
    "catch_up_window_minutes",
    "skipped_reasons",
    "skipped_reminders",
    "skipped_categories",
}


def _get_connection():
    connection = get_db_connection()
    if connection is None:
        raise ActivityLogDatabaseUnavailableError(
            "Unable to connect to MySQL database."
        )
    return connection


def _execute_activity_query(cursor, operation, query, params=None):
    try:
        if params is None:
            cursor.execute(query)
        else:
            cursor.execute(query, params)
    except MySQLDatabaseError as error:
        raise ActivityLogQueryError(operation, error) from error


def record_activity(
    cursor,
    admin_id,
    category,
    action,
    description,
    *,
    entity_type=None,
    entity_id=None,
    employee_id=None,
    item_record_id=None,
    scheduler_run_id=None,
    details=None,
):
    serialized_details = (
        json.dumps(details, separators=(",", ":"), ensure_ascii=False)
        if details is not None
        else None
    )
    cursor.execute(
        """
        INSERT INTO activity_logs (
            admin_id,
            category,
            action,
            description,
            entity_type,
            entity_id,
            employee_id,
            item_record_id,
            scheduler_run_id,
            details
        )
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            admin_id,
            category,
            action,
            description,
            entity_type,
            str(entity_id) if entity_id is not None else None,
            employee_id,
            item_record_id,
            scheduler_run_id,
            serialized_details,
        ),
    )


def reset_activity_logs():
    connection = _get_connection()
    cursor = connection.cursor()
    try:
        cursor.execute("DELETE FROM activity_logs")
        deleted_count = cursor.rowcount
        connection.commit()
        return deleted_count
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def _get_settings(cursor):
    _execute_activity_query(
        cursor,
        "read_settings",
        "SELECT timezone, date_format FROM application_settings WHERE id = 1"
    )
    settings = cursor.fetchone()
    if not settings or not settings.get("timezone"):
        raise ActivityLogConfigurationError(
            "Activity Log timezone settings are unavailable."
        )

    try:
        timezone = ZoneInfo(settings["timezone"])
    except (ZoneInfoNotFoundError, TypeError) as error:
        raise ActivityLogConfigurationError(
            "Activity Log timezone settings are invalid."
        ) from error

    return timezone, settings.get("date_format")


def _date_range_bounds(filters, timezone):
    start_date = filters.get("start_date")
    end_date = filters.get("end_date")
    start_timestamp = None
    end_timestamp = None

    if start_date is not None:
        start_timestamp = int(
            datetime.combine(start_date, time.min, tzinfo=timezone).timestamp()
            * 1000
        )
    if end_date is not None:
        end_timestamp = int(
            datetime.combine(
                end_date + timedelta(days=1),
                time.min,
                tzinfo=timezone,
            ).timestamp()
            * 1000
        )

    return start_timestamp, end_timestamp


def _where_clause(filters, timezone):
    conditions = []
    values = []

    search = filters.get("search")
    if search:
        search_value = f"%{search.lower()}%"
        conditions.append(
            """
            (
                LOWER(COALESCE(events.employee_name, '')) LIKE %s
                OR LOWER(COALESCE(events.employee_email, '')) LIKE %s
                OR LOWER(COALESCE(events.item_id, '')) LIKE %s
                OR LOWER(COALESCE(events.item_name, '')) LIKE %s
                OR LOWER(events.action) LIKE %s
                OR LOWER(events.description) LIKE %s
            )
            """
        )
        values.extend([search_value] * 6)

    category = filters.get("category")
    if category:
        conditions.append("events.category = %s")
        values.append(category)

    action = filters.get("action")
    if action:
        conditions.append("events.action = %s")
        values.append(action)

    start_timestamp, end_timestamp = _date_range_bounds(filters, timezone)
    if start_timestamp is not None:
        conditions.append("events.created_at_ms >= %s")
        values.append(start_timestamp)
    if end_timestamp is not None:
        conditions.append("events.created_at_ms < %s")
        values.append(end_timestamp)

    return (
        f"WHERE {' AND '.join(conditions)}" if conditions else "",
        tuple(values),
    )


def _sanitize_details(value):
    if isinstance(value, (str, bytes)):
        try:
            value = json.loads(value)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}
    if not isinstance(value, dict):
        return {}

    safe_details = {}
    for key in _SAFE_DETAIL_KEYS:
        if key not in value:
            continue
        detail = value[key]
        if key in {"fields", "changed_fields"}:
            if isinstance(detail, list):
                safe_details[key] = [
                    entry[:100]
                    for entry in detail
                    if isinstance(entry, str)
                ][:30]
        elif key == "skipped_reasons":
            if isinstance(detail, list):
                safe_details[key] = [
                    entry[:500]
                    for entry in detail
                    if isinstance(entry, str)
                ][:100]
        elif key == "skipped_categories":
            if isinstance(detail, list):
                safe_details[key] = [
                    entry[:100]
                    for entry in detail
                    if isinstance(entry, str)
                ][:100]
        elif key == "skipped_reminders":
            if isinstance(detail, list):
                sanitized = []
                for entry in detail[:100]:
                    if not isinstance(entry, dict):
                        continue
                    reminder = {}
                    for field in ("itemId", "itemName", "ruleName", "reason"):
                        value_field = entry.get(field)
                        if isinstance(value_field, (str, int, float)):
                            reminder[field] = (
                                str(value_field)[:500]
                                if isinstance(value_field, str)
                                else value_field
                            )
                    if reminder:
                        sanitized.append(reminder)
                safe_details[key] = sanitized
        elif isinstance(detail, (str, int, float, bool)) or detail is None:
            safe_details[key] = detail
    return safe_details


def _serialize_event(row):
    if row is None:
        return None

    event = dict(row)
    if event.get("created_at_ms") is not None:
        event["created_at_ms"] = int(event["created_at_ms"])
    if event.get("details") is not None:
        event["details"] = _sanitize_details(event["details"])
    else:
        event["details"] = {}
    return event


def _fetch_page(cursor, filters, timezone, page, page_size):
    where, values = _where_clause(filters, timezone)
    _execute_activity_query(
        cursor,
        "count_all_events",
        f"""
        SELECT COUNT(*) AS total
        FROM ({_ACTIVITY_EVENTS_SQL}) AS events
        """
    )
    total_records = int(cursor.fetchone()["total"])
    _execute_activity_query(
        cursor,
        "count_filtered_events",
        f"""
        SELECT COUNT(*) AS total
        FROM ({_ACTIVITY_EVENTS_SQL}) AS events
        {where}
        """,
        values,
    )
    total = int(cursor.fetchone()["total"])

    offset = (page - 1) * page_size
    _execute_activity_query(
        cursor,
        "fetch_page_records",
        f"""
        SELECT events.*
        FROM ({_ACTIVITY_EVENTS_SQL}) AS events
        {where}
        ORDER BY events.created_at_ms DESC, events.id DESC
        LIMIT %s OFFSET %s
        """,
        values + (page_size, offset),
    )
    return (
        [_serialize_event(row) for row in cursor.fetchall()],
        total,
        total_records,
    )


def get_activity_log_page(filters, page, page_size):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        timezone, _ = _get_settings(cursor)
        records, total, total_records = _fetch_page(
            cursor,
            filters,
            timezone,
            page,
            page_size,
        )
        return records, total, total_records
    finally:
        cursor.close()
        connection.close()


def get_activity_log_filter_options():
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        timezone, date_format = _get_settings(cursor)
        _execute_activity_query(
            cursor,
            "read_filter_options",
            f"""
            SELECT DISTINCT events.category, events.action
            FROM ({_ACTIVITY_EVENTS_SQL}) AS events
            ORDER BY events.category, events.action
            """
        )
        categories = set()
        actions = set()
        for row in cursor.fetchall():
            categories.add(row["category"])
            actions.add(row["action"])
        return {
            "categories": sorted(categories),
            "actions": sorted(actions),
            "timezone": str(timezone),
            "date_format": date_format,
        }
    finally:
        cursor.close()
        connection.close()


def get_activity_log_by_id(record_id):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        _execute_activity_query(
            cursor,
            "read_activity_record",
            f"""
            SELECT events.*
            FROM ({_ACTIVITY_EVENTS_SQL}) AS events
            WHERE events.id = %s
            """,
            (record_id,),
        )
        event = _serialize_event(cursor.fetchone())
        if event is None:
            return None

        if event["record_kind"] == "reminder":
            reminder_id = int(record_id[2:])
            _execute_activity_query(
                cursor,
                "read_delivery_attempts",
                """
                SELECT
                    attempt_number,
                    CAST(ROUND(
                        UNIX_TIMESTAMP(attempted_at) * 1000
                    ) AS UNSIGNED) AS attempted_at_ms,
                    status
                FROM reminder_log_attempts
                WHERE reminder_log_id = %s
                ORDER BY attempt_number
                """,
                (reminder_id,),
            )
            attempts = []
            for attempt in cursor.fetchall():
                attempt["attempt_number"] = int(attempt["attempt_number"])
                attempt["attempted_at_ms"] = int(attempt["attempted_at_ms"])
                if attempt["status"] == "failed":
                    attempt["failure_reason"] = (
                        "Delivery failed. Provider details are not shown."
                    )
                attempts.append(attempt)
            event["attempts"] = attempts
        else:
            event["attempts"] = []

        return event
    finally:
        cursor.close()
        connection.close()


def export_activity_logs(filters):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        timezone, _ = _get_settings(cursor)
        where, values = _where_clause(filters, timezone)
        _execute_activity_query(
            cursor,
            "count_export_records",
            f"""
            SELECT COUNT(*) AS total
            FROM ({_ACTIVITY_EVENTS_SQL}) AS events
            {where}
            """,
            values,
        )
        total = int(cursor.fetchone()["total"])
        if total > EXPORT_LIMIT:
            raise ActivityLogExportTooLargeError

        _execute_activity_query(
            cursor,
            "fetch_export_records",
            f"""
            SELECT events.*
            FROM ({_ACTIVITY_EVENTS_SQL}) AS events
            {where}
            ORDER BY events.created_at_ms DESC, events.id DESC
            """,
            values,
        )
        return [_serialize_event(row) for row in cursor.fetchall()]
    finally:
        cursor.close()
        connection.close()
