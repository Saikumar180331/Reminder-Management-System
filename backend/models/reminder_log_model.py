from datetime import date, datetime, time, timedelta

from database import get_db_connection


REMINDER_LOG_STATUSES = (
    "scheduled",
    "pending",
    "sent",
    "delivered",
    "failed",
    "retrying",
    "skipped",
)


class ReminderLogDatabaseUnavailableError(Exception):
    pass


def _get_connection():
    connection = get_db_connection()
    if connection is None:
        raise ReminderLogDatabaseUnavailableError
    return connection


def _iso(value):
    if value is None:
        return None
    if isinstance(value, timedelta):
        seconds = int(value.total_seconds()) % (24 * 60 * 60)
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    if isinstance(value, (date, datetime, time)):
        return value.isoformat()
    return value


def _serialize_log(row):
    record = {key: _iso(value) for key, value in row.items()}
    record["id"] = str(record["id"])
    if record.get("scheduler_run_id") is not None:
        record["scheduler_run_id"] = str(record["scheduler_run_id"])
    if record.get("recipient_id") is not None:
        record["recipient_id"] = str(record["recipient_id"])
    return record


def _where(filters):
    conditions = []
    values = []
    if filters.get("exclude_skipped"):
        conditions.append("rl.status <> 'skipped'")
    search = filters.get("search")
    if search:
        pattern = f"%{search.lower()}%"
        conditions.append(
            """
            (
                LOWER(CAST(rl.id AS CHAR)) LIKE %s
                OR LOWER(i.item_id) LIKE %s
                OR LOWER(i.item_name) LIKE %s
                OR LOWER(e.name) LIKE %s
                OR LOWER(c.company_name) LIKE %s
            )
            """
        )
        values.extend([pattern] * 5)
    if filters.get("status"):
        conditions.append("rl.status = %s")
        values.append(filters["status"])
    if filters.get("channel"):
        conditions.append("rl.channel = %s")
        values.append(filters["channel"])
    if filters.get("reminder_date_from"):
        conditions.append("rl.scheduled_date >= %s")
        values.append(filters["reminder_date_from"])
    if filters.get("reminder_date_to"):
        conditions.append("rl.scheduled_date <= %s")
        values.append(filters["reminder_date_to"])
    if filters.get("expiry_date_from"):
        conditions.append("i.expiry_date >= %s")
        values.append(datetime.combine(filters["expiry_date_from"], time.min))
    if filters.get("expiry_date_to"):
        conditions.append("i.expiry_date < %s")
        values.append(
            datetime.combine(
                filters["expiry_date_to"] + timedelta(days=1),
                time.min,
            )
        )
    return (
        f"WHERE {' AND '.join(conditions)}" if conditions else "",
        values,
    )


_LOG_SELECT = """
    SELECT
        rl.id,
        rl.scheduler_run_id,
        rl.item_record_id,
        i.item_id,
        i.item_name,
        i.category,
        c.company_name,
        i.expiry_date,
        rl.employee_id,
        e.name AS employee_name,
        e.email AS employee_email,
        e.phone AS employee_phone,
        rl.recipient_id,
        rr.rule_code,
        rr.name AS rule_name,
        rr.interval_unit,
        rr.interval_value,
        rl.channel,
        rl.scheduled_date,
        rl.scheduled_time,
        rl.timezone_snapshot,
        rl.status,
        rl.sent_at,
        rl.delivered_at,
        rl.retry_count,
        rl.error_message,
        rl.created_at,
        rl.updated_at,
        (
            SELECT COUNT(*)
            FROM reminder_log_attempts AS attempt_count
            WHERE attempt_count.reminder_log_id = rl.id
        ) AS attempt_count,
        sr.run_type,
        sr.started_at AS scheduler_started_at
    FROM reminder_log AS rl
    JOIN items AS i ON i.id = rl.item_record_id
    LEFT JOIN employees AS e ON e.id = rl.employee_id
    LEFT JOIN companies AS c ON c.id = i.company_id
    JOIN reminder_rules AS rr ON rr.id = rl.reminder_rule_id
    LEFT JOIN scheduler_runs AS sr ON sr.id = rl.scheduler_run_id
"""


def get_reminder_logs(filters):
    where_clause, values = _where(filters)
    page = filters["page"]
    page_size = filters["page_size"]
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM reminder_log AS rl
            JOIN items AS i ON i.id = rl.item_record_id
            LEFT JOIN employees AS e ON e.id = rl.employee_id
            LEFT JOIN companies AS c ON c.id = i.company_id
            {where_clause}
            """,
            tuple(values),
        )
        total = cursor.fetchone()["total"]
        cursor.execute(
            f"""
            {_LOG_SELECT}
            {where_clause}
            ORDER BY rl.created_at DESC, rl.id DESC
            LIMIT %s OFFSET %s
            """,
            tuple(values + [page_size, (page - 1) * page_size]),
        )
        records = [_serialize_log(row) for row in cursor.fetchall()]
        return {
            "records": records,
            "total": total,
            "page": page,
            "pageSize": page_size,
            "totalPages": max(1, (total + page_size - 1) // page_size),
        }
    finally:
        cursor.close()
        connection.close()


def get_reminder_log(record_id):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            (
                f"{_LOG_SELECT} WHERE rl.id = %s"
            ),
            (record_id,),
        )
        row = cursor.fetchone()
        if row is None:
            return None
        record = _serialize_log(row)
        record["attempts"] = _get_attempts(cursor, record_id)
        return record
    finally:
        cursor.close()
        connection.close()


def _get_attempts(cursor, record_id):
    cursor.execute(
        """
        SELECT
            id,
            attempt_number,
            attempted_at,
            status,
            error_message,
            provider_message_id
        FROM reminder_log_attempts
        WHERE reminder_log_id = %s
        ORDER BY attempt_number, id
        """,
        (record_id,),
    )
    return [
        {
            "id": str(row["id"]),
            "attempt_number": row["attempt_number"],
            "attempted_at": _iso(row["attempted_at"]),
            "status": row["status"],
            "reason": row["error_message"],
            "provider_message_id": row["provider_message_id"],
        }
        for row in cursor.fetchall()
    ]


def get_reminder_log_attempts(record_id):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT id
            FROM reminder_log
            WHERE id = %s
            """,
            (record_id,),
        )
        if cursor.fetchone() is None:
            return None
        return _get_attempts(cursor, record_id)
    finally:
        cursor.close()
        connection.close()


def get_reminder_log_filters():
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT DISTINCT channel
            FROM reminder_log
            ORDER BY channel
            """
        )
        channels = [row["channel"] for row in cursor.fetchall()]
        return {"statuses": list(REMINDER_LOG_STATUSES), "channels": channels}
    finally:
        cursor.close()
        connection.close()
