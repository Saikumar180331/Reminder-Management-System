from datetime import date, datetime, time, timedelta

from database import get_db_connection


class CalendarDatabaseUnavailableError(Exception):
    pass


EVENT_SELECT = """
    SELECT
        i.id,
        i.item_id,
        i.item_name,
        i.category,
        i.employee_id,
        e.name AS employee_name,
        e.email AS employee_email,
        e.phone AS employee_phone,
        i.issue_date,
        i.expiry_date
    FROM items AS i
    LEFT JOIN employees AS e ON e.id = i.employee_id
"""


def _get_connection():
    connection = get_db_connection()
    if connection is None:
        raise CalendarDatabaseUnavailableError
    return connection


def _serialize_event(row):
    return {
        key: value.isoformat() if isinstance(value, (date, datetime)) else value
        for key, value in row.items()
    }


def get_calendar_events(start_date, end_date, filters=None):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        filters = filters or {}
        start = date.fromisoformat(start_date)
        end = date.fromisoformat(end_date) + timedelta(days=1)
        conditions = ["i.expiry_date >= %s AND i.expiry_date < %s"]
        values = [
            datetime.combine(start, time.min),
            datetime.combine(end, time.min),
        ]
        if filters.get("employee_id") is not None:
            conditions.append("i.employee_id = %s")
            values.append(filters["employee_id"])
        if filters.get("category"):
            conditions.append("i.category = %s")
            values.append(filters["category"])

        cursor.execute(
            EVENT_SELECT
            + f"""
            WHERE {" AND ".join(conditions)}
            ORDER BY i.expiry_date, i.item_name, i.id
            """,
            tuple(values),
        )
        return [_serialize_event(row) for row in cursor.fetchall()]
    finally:
        cursor.close()
        connection.close()


def get_upcoming_calendar_events(start_date):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            EVENT_SELECT
            + """
            WHERE i.expiry_date >= %s
            ORDER BY i.expiry_date, i.item_name, i.id
            """,
            (datetime.combine(date.fromisoformat(start_date), time.min),),
        )
        return [_serialize_event(row) for row in cursor.fetchall()]
    finally:
        cursor.close()
        connection.close()


def get_calendar_categories():
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT DISTINCT category
            FROM items
            WHERE category IS NOT NULL AND TRIM(category) <> ''
            ORDER BY category
            """
        )
        return [row["category"] for row in cursor.fetchall()]
    finally:
        cursor.close()
        connection.close()
