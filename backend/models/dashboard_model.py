from calendar import monthrange
from datetime import datetime, timedelta
from math import ceil
from zoneinfo import ZoneInfo

from database import get_db_connection
from models.date_time_utils import as_local_datetime


class DashboardDatabaseUnavailableError(Exception):
    pass

class DashboardRecordNotFoundError(Exception):
    pass


def _get_connection():
    connection = get_db_connection()
    if connection is None:
        raise DashboardDatabaseUnavailableError
    return connection


def _add_months(value, months):
    month_index = value.year * 12 + value.month - 1 + months
    year, month_zero = divmod(month_index, 12)
    month = month_zero + 1
    day = min(value.day, monthrange(year, month)[1])
    return value.replace(year=year, month=month, day=day)


def get_dashboard_summary():
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT organization_name, timezone, date_format, reminders_enabled
            FROM application_settings
            WHERE id = 1
            """
        )
        settings = cursor.fetchone()
        if settings is None:
            raise DashboardRecordNotFoundError

        timezone_name = settings["timezone"]
        now = datetime.now(ZoneInfo(timezone_name)).replace(tzinfo=None)
        soon_end = now + timedelta(days=30)
        upcoming_end = now + timedelta(days=90)
        timeline_end = _add_months(now, 6)

        cursor.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM employees) AS total_employees,
                (SELECT COUNT(*) FROM items) AS total_items,
                (SELECT COUNT(*) FROM recipients WHERE status = 'active')
                    AS active_recipients,
                (SELECT COUNT(*) FROM items WHERE expiry_date < %s)
                    AS expired_items,
                (SELECT COUNT(*) FROM items
                    WHERE expiry_date > %s AND expiry_date <= %s)
                    AS expiring_soon,
                (SELECT COUNT(*) FROM items
                    WHERE expiry_date > %s AND expiry_date <= %s)
                    AS upcoming_expiries,
                (SELECT COUNT(*) FROM reminder_log)
                    AS reminder_processing_records,
                (SELECT COUNT(*) FROM reminder_log_attempts
                    WHERE status IN ('sent', 'delivered'))
                    AS successful_delivery_attempts,
                (SELECT COUNT(*) FROM reminder_log_attempts
                    WHERE status = 'failed')
                    AS failed_delivery_attempts
            """,
            (
                now,
                now,
                soon_end,
                soon_end,
                upcoming_end,
            ),
        )
        summary = cursor.fetchone()

        cursor.execute(
            """
            SELECT
                i.id, i.item_id, i.item_name, i.category, i.employee_id,
                e.name AS employee_name, i.expiry_date
            FROM items AS i
            LEFT JOIN employees AS e ON e.id = i.employee_id
            WHERE i.expiry_date >= %s AND i.expiry_date <= %s
            ORDER BY i.expiry_date, i.id
            LIMIT 25
            """,
            (now, upcoming_end),
        )
        upcoming_deadlines = []
        for row in cursor.fetchall():
            expiry_datetime = as_local_datetime(row["expiry_date"])
            days_remaining = max(
                0,
                ceil((expiry_datetime - now).total_seconds() / 86400),
            )
            if expiry_datetime.date() == now.date():
                status = "Expiring Today"
            elif days_remaining <= 30:
                status = "Expiring Soon"
            else:
                status = "Upcoming"
            upcoming_deadlines.append({
                "id": row["id"],
                "itemId": row["item_id"],
                "itemName": row["item_name"],
                "category": row["category"],
                "employeeId": row["employee_id"],
                "employeeName": row["employee_name"],
                "expiryDate": row["expiry_date"].isoformat(),
                "daysRemaining": days_remaining,
                "status": status,
            })

        cursor.execute(
            """
            SELECT
                i.id, i.item_id, i.item_name, i.category, i.employee_id,
                e.name AS employee_name, i.expiry_date
            FROM items AS i
            LEFT JOIN employees AS e ON e.id = i.employee_id
            WHERE i.expiry_date >= %s AND i.expiry_date <= %s
            ORDER BY i.expiry_date, i.id
            """,
            (now, timeline_end),
        )
        timeline_items = [
            {
                "id": row["id"],
                "item_id": row["item_id"],
                "item_name": row["item_name"],
                "category": row["category"],
                "employee_id": row["employee_id"],
                "employee_name": row["employee_name"],
                "expiry_date": row["expiry_date"].isoformat(),
            }
            for row in cursor.fetchall()
        ]

        return {
            "organizationName": settings["organization_name"] or "Reminder Management System",
            "timezone": timezone_name,
            "dateFormat": settings["date_format"] or "MM/DD/YYYY",
            "remindersEnabled": bool(settings["reminders_enabled"]),
            "summary": {
                key: int(value or 0)
                for key, value in summary.items()
            },
            "upcomingDeadlines": upcoming_deadlines,
            "timelineItems": timeline_items,
        }
    finally:
        cursor.close()
        connection.close()
