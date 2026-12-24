import json
import logging
import os
from decimal import Decimal
from datetime import date, datetime, time, timedelta, timezone
from time import monotonic
from zoneinfo import ZoneInfo

import mysql.connector

from database import get_db_connection
from models.activity_log_model import record_activity
from models.date_time_utils import as_local_datetime
from models.email_service import (
    EmailConfigurationError,
    format_email_reminder,
    get_email_configuration,
    is_email_delivery_configured,
    is_email_delivery_enabled,
    is_valid_email_address,
    render_email_template,
    send_email_message,
)
from models.slack_service import (
    SlackConfigurationError,
    format_slack_message_dates,
    get_slack_configuration,
    render_template,
    send_slack_message,
)


SCHEDULER_POLL_INTERVAL_SECONDS = 30
logger = logging.getLogger(__name__)


def _log_stage_duration(stage, started_at):
    logger.info(
        "%s duration_ms=%d.",
        stage,
        int((monotonic() - started_at) * 1000),
    )


def _record_activity_with_duration(*args, **kwargs):
    started_at = monotonic()
    try:
        return record_activity(*args, **kwargs)
    finally:
        _log_stage_duration("Activity Log persistence", started_at)


AUTOMATIC_DUE_GRACE_SECONDS = SCHEDULER_POLL_INTERVAL_SECONDS + 5
DEFAULT_EMAIL_CATCH_UP_WINDOW_MINUTES = 32 * 24 * 60
DEFAULT_SLACK_CATCH_UP_WINDOW_MINUTES = 32 * 24 * 60
RECOVERY_NOTIFICATION_THRESHOLD_MINUTES = 24 * 60
MAX_AUTOMATIC_REMINDER_BATCH_SIZE = 100
AUTOMATIC_ITEM_BATCH_SIZE = 100
MISSED_AUTOMATIC_REMINDER_REASON = (
    "Skipped because its scheduled time was more than "
    f"{AUTOMATIC_DUE_GRACE_SECONDS} seconds overdue."
)
SLACK_MAX_ATTEMPTS = 4
SLACK_RETRY_DELAY = timedelta(minutes=5)
SLACK_PENDING_STALE_AFTER = timedelta(minutes=2)
SLACK_PENDING_OUTCOME_UNKNOWN = (
    "Delivery outcome is unknown because the scheduler stopped before recording "
    "Slack's response. The reminder was not retried to avoid a duplicate message."
)
EMAIL_MAX_ATTEMPTS = 4
EMAIL_RETRY_DELAY = timedelta(minutes=5)
EMAIL_COMPANY_CONFIGURATION_UNAVAILABLE = (
    "Brevo email configuration is missing or invalid."
)
EMAIL_PENDING_STALE_AFTER = timedelta(minutes=2)
EMAIL_DELIVERY_OUTCOME_UNAVAILABLE = (
    "Email delivery outcome could not be verified; automatic retry was not scheduled."
)
EMAIL_PENDING_OUTCOME_UNKNOWN = (
    "Delivery outcome is unknown because the scheduler stopped before recording "
    "the email provider response. The reminder was not retried to avoid a "
    "duplicate email."
)
ITEM_EXPIRED_BEFORE_DELIVERY = (
    "Notification cancelled because the item expired before provider delivery."
)
PRE_CREATION_REMINDER_SKIP_REASON = (
    "Skipped because the reminder was scheduled before the item was created "
    "or its expiry schedule was last changed."
)
PRE_STARTUP_REMINDER_SKIP_REASON = (
    "Skipped because the reminder was scheduled before the application started."
)

SUPPORTED_REMINDER_RULES = {
    "6_MONTHS": ("6 Months Before", "months", 6),
    "5_MONTHS": ("5 Months Before", "months", 5),
    "4_MONTHS": ("4 Months Before", "months", 4),
    "3_MONTHS": ("3 Months Before", "months", 3),
    "2_MONTHS": ("2 Months Before", "months", 2),
    "1_MONTH": ("1 Month Before", "months", 1),
    "DAILY": ("Daily Reminder", "days", 1),
    "EXPIRY_DAY": ("On Expiry Date", "days", 0),
}
SUPPORTED_REMINDER_RULE_CODES = frozenset(SUPPORTED_REMINDER_RULES)
DAILY_REMINDER_RULE_CODE = "DAILY"

class SchedulerDatabaseUnavailableError(Exception):
    pass


class SchedulerRecordNotFoundError(Exception):
    pass


class SlackDeliveryDisabledError(Exception):
    pass


def _get_connection():
    connection = get_db_connection()
    if connection is None:
        raise SchedulerDatabaseUnavailableError
    return connection


def _add_months(value, months):
    value = as_local_datetime(value)
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    next_month = month % 12 + 1
    next_year = year + (month == 12)
    last_day = (datetime(next_year, next_month, 1) - timedelta(days=1)).day
    return value.replace(year=year, month=month, day=min(value.day, last_day))


def _scheduled_datetime(expiry_date, interval_unit, interval_value):
    expiry_date = as_local_datetime(expiry_date)
    if interval_unit == "months":
        return _add_months(expiry_date, -int(interval_value))
    return expiry_date - timedelta(days=int(interval_value))


def _is_daily_rule(rule):
    return (
        isinstance(rule, dict)
        and rule.get("rule_code") == DAILY_REMINDER_RULE_CODE
    )


def _reminder_status_key(item, rule):
    base = (
        item["item_record_id"],
        rule["id"],
        item.get("renewal_cycle_id"),
    )
    scheduled_at = item.get("_scheduled_at")
    if scheduled_at is None:
        if not rule.get("interval_unit") or rule.get("interval_value") is None:
            return base
        scheduled_at = _scheduled_datetime_for(item, rule)
    if isinstance(scheduled_at, datetime):
        scheduled_date = scheduled_at.date()
    else:
        scheduled_date = as_local_datetime(scheduled_at).date()
    return base + (scheduled_date,)


def _scheduled_datetime_for(item, rule):
    if item.get("_scheduled_at") is not None:
        return as_local_datetime(item["_scheduled_at"])
    return _scheduled_datetime(
        item["expiry_date"],
        rule["interval_unit"],
        rule["interval_value"],
    )


def _combine_scheduled_datetime(date_value, timezone_name, execution_time):
    zone = ZoneInfo(timezone_name)
    if isinstance(date_value, datetime):
        if date_value.tzinfo is not None:
            local_date = date_value.astimezone(zone).date()
            local_time = date_value.astimezone(zone).timetz().replace(tzinfo=None)
        else:
            local_date = date_value.date()
            local_time = date_value.time()
    elif isinstance(date_value, date):
        local_date = date_value
        local_time = time.min
    else:
        local_date = as_local_datetime(date_value).date()
        local_time = time.min
    if execution_time is not None and not isinstance(date_value, datetime):
        local_time = _as_time(execution_time)

    candidate = datetime.combine(local_date, local_time)

    for minute_offset in range(24 * 60 + 1):
        resolved = candidate + timedelta(minutes=minute_offset)
        aware = resolved.replace(tzinfo=zone, fold=0)
        round_trip = aware.astimezone(timezone.utc).astimezone(zone)
        if round_trip.replace(tzinfo=None) == resolved:
            return resolved

    return candidate


def _combine_item_reminder_datetime(date_value, timezone_name, item):
    reminder_time = item.get("reminder_time")
    schedule_date = (
        date_value.date()
        if reminder_time is not None and isinstance(date_value, datetime)
        else date_value
    )
    return _combine_scheduled_datetime(
        schedule_date,
        timezone_name,
        reminder_time,
    )


def _apply_configured_execution_time(due, timezone_name, execution_time):
    configured_due = []
    for item, rule in due:
        base_scheduled_at = _scheduled_datetime_for(item, rule)
        scheduled_at = _combine_item_reminder_datetime(
            base_scheduled_at,
            timezone_name,
            item,
        )
        configured_item = dict(item)
        configured_item["_scheduled_at"] = scheduled_at
        configured_due.append((configured_item, rule))
    configured_due.sort(
        key=lambda pair: _scheduled_datetime_for(*pair)
    )
    return configured_due


def _reminder_interval_text(item, rule, scheduled_at, timezone_name):
    if _is_daily_rule(rule):
        expiry_value = item["expiry_date"]
        zone = ZoneInfo(timezone_name)
        if hasattr(expiry_value, "tzinfo") and expiry_value.tzinfo is not None:
            expiry_date = expiry_value.astimezone(zone).date()
        else:
            expiry_date = as_local_datetime(expiry_value).date()
        if hasattr(scheduled_at, "tzinfo") and scheduled_at.tzinfo is not None:
            scheduled_date = scheduled_at.astimezone(zone).date()
        else:
            scheduled_date = as_local_datetime(scheduled_at).date()
        remaining = max(0, (expiry_date - scheduled_date).days)
        if remaining == 0:
            return "On Expiry Date"
        return f"Before {remaining} {'Day' if remaining == 1 else 'Days'}"
    if rule.get("rule_code") == "EXPIRY_DAY":
        return "On Expiry Date"
    return str(rule.get("name") or "")


def _daily_reminder_datetimes(item, rule):
    if not _is_daily_rule(rule):
        return [_scheduled_datetime(
            item["expiry_date"],
            rule["interval_unit"],
            rule["interval_value"],
        )]

    expiry = as_local_datetime(item["expiry_date"])
    one_month_before = _add_months(expiry, -1)
    first_daily = one_month_before + timedelta(days=1)
    dates = []
    current = first_daily
    while current.date() < expiry.date():
        dates.append(expiry.replace(
            year=current.year,
            month=current.month,
            day=current.day,
        ))
        current += timedelta(days=1)
    return dates


def _datetime_utc(value, timezone_name):
    value = as_local_datetime(value)
    if value.tzinfo is None:
        value = value.replace(tzinfo=ZoneInfo(timezone_name))
    return value.astimezone(timezone.utc)


def _numeric_utc_timestamp(value, field_name):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise TypeError(f"{field_name} must be a numeric UTC timestamp.")
    return datetime.fromtimestamp(float(value), timezone.utc)


def _item_created_at_utc(item, timezone_name):
    created_at_timestamp = item.get("created_at_timestamp")
    if created_at_timestamp is not None:
        return _numeric_utc_timestamp(
            created_at_timestamp,
            "created_at_timestamp",
        )
    created_at = item.get("created_at")
    return (
        _datetime_utc(created_at, timezone_name)
        if created_at is not None
        else None
    )


def _is_scheduled_before_item_creation(item, scheduled_at, timezone_name):
    created_at_utc = _item_created_at_utc(item, timezone_name)
    return created_at_utc is not None and (
        _datetime_utc(scheduled_at, timezone_name) < created_at_utc
    )


def _is_scheduled_before_startup(scheduled_at, startup_at, timezone_name):
    return startup_at is not None and (
        _datetime_utc(scheduled_at, timezone_name)
        < _datetime_utc(startup_at, timezone_name)
    )


def _is_scheduled_before_item_schedule_established(
    item,
    scheduled_at,
    timezone_name,
):
    established_at = _item_created_at_utc(item, timezone_name)
    schedule_changed_timestamp = item.get(
        "expiry_schedule_changed_timestamp"
    )
    if schedule_changed_timestamp is not None:
        schedule_changed_at = _numeric_utc_timestamp(
            schedule_changed_timestamp,
            "expiry_schedule_changed_timestamp",
        )
        if established_at is None or schedule_changed_at > established_at:
            established_at = schedule_changed_at
    return established_at is not None and (
        _datetime_utc(scheduled_at, timezone_name) < established_at
    )


def _filter_due_before_item_schedule_established(due, timezone_name):
    return [
        (item, rule)
        for item, rule in due
        if not _is_scheduled_before_item_schedule_established(
            item,
            _scheduled_datetime_for(item, rule),
            timezone_name,
        )
    ]


def _get_item_configuration_delivery_error(cursor, reservation, channel):
    item = reservation["item"]
    rule = reservation["rule"]
    item_record_id = item["item_record_id"]
    cursor.execute(
        """
        SELECT email_enabled, slack_enabled
        FROM item_reminder_settings
        WHERE item_record_id = %s
        FOR UPDATE
        """,
        (item_record_id,),
    )
    settings = cursor.fetchone()
    if settings is None:
        return {
            "code": "item_configuration_changed",
            "detail": "Delivery cancelled because item reminder configuration is unavailable.",
        }
    channel_field = f"{channel}_enabled"
    if not _database_boolean(
        settings[channel_field],
        f"item_reminder_settings.{channel_field}",
    ):
        return {
            "code": "item_configuration_changed",
            "detail": f"Delivery cancelled because {channel.title()} is disabled for this item.",
        }
    cursor.execute(
        """
        SELECT reminder_rule_id
        FROM item_reminder_rules
        WHERE item_record_id = %s AND reminder_rule_id = %s
        """,
        (item_record_id, rule["id"]),
    )
    if cursor.fetchone() is None:
        return {
            "code": "item_configuration_changed",
            "detail": "Delivery cancelled because this reminder rule is no longer selected for the item.",
        }
    recipient_id = (
        item.get("slack_recipient_id")
        if channel == "slack"
        else item.get("email_recipient_id")
    )
    if recipient_id is None:
        recipient_id = (
            reservation.get("recipient_id")
            or reservation.get("recipient", {}).get("id")
        )
    if recipient_id is None:
        return {
            "code": "item_configuration_changed",
            "detail": "Delivery cancelled because the recipient is no longer selected for this item.",
        }
    cursor.execute(
        f"""
        SELECT selected.recipient_id
        FROM item_reminder_recipients AS selected
        JOIN recipients
            ON recipients.id = selected.recipient_id
        JOIN items
            ON items.id = selected.item_record_id
            AND items.company_id = recipients.company_id
        WHERE selected.item_record_id = %s
            AND selected.recipient_id = %s
            AND recipients.status = 'active'
            AND recipients.{channel}_enabled = 1
        """,
        (item_record_id, recipient_id),
    )
    if cursor.fetchone() is None:
        return {
            "code": "item_configuration_changed",
            "detail": "Delivery cancelled because the recipient is no longer selected for this item.",
        }
    return None


def _scheduler_now_utc(now, timezone_name):
    return _datetime_utc(
        now if now is not None else datetime.now(timezone.utc),
        timezone_name,
    )


def _expand_due_reminders(
    items,
    rules,
    now,
    timezone_name="America/New_York",
    execution_time=None,
):
    now = as_local_datetime(now)
    zone = ZoneInfo(timezone_name)
    now_utc = _datetime_utc(now, timezone_name)
    due = []
    for item in items:
        for rule in rules:
            if rule.get("rule_code") not in SUPPORTED_REMINDER_RULE_CODES:
                continue
            selected_rule_ids = item.get("reminder_rule_ids")
            if (
                selected_rule_ids is not None
                and rule["id"] not in selected_rule_ids
            ):
                continue
            for scheduled_at in _daily_reminder_datetimes(item, rule):
                effective_scheduled_at = _combine_item_reminder_datetime(
                    scheduled_at,
                    timezone_name,
                    item,
                )
                if (
                    _datetime_utc(effective_scheduled_at, timezone_name)
                    <= now_utc
                    and not _is_scheduled_before_item_schedule_established(
                        item,
                        effective_scheduled_at,
                        timezone_name,
                    )
                ):
                    if _is_item_expired(item, now, timezone_name):
                        if not _is_expiry_day_rule(rule):
                            continue
                    if _is_daily_rule(rule):
                        synthetic_item = dict(item)
                        synthetic_item["_scheduled_at"] = (
                            scheduled_at.astimezone(zone).replace(tzinfo=None)
                            if scheduled_at.tzinfo is not None
                            else scheduled_at
                        )
                        due.append((synthetic_item, rule))
                    else:
                        due.append((item, rule))
    return due


def _is_rule_scheduled_after_item_creation(item, rule, timezone_name):
    return not _is_scheduled_before_item_schedule_established(
        item,
        _scheduled_datetime_for(item, rule),
        timezone_name,
    )


def _is_expiry_day_rule(rule):
    return (
        rule["interval_unit"] == "days"
        and int(rule["interval_value"]) == 0
    )


def _is_overdue_email_rule_on_expiry_date(item, rule, now):
    expiry_date = as_local_datetime(item["expiry_date"]).date()
    current_date = as_local_datetime(now).date()
    return expiry_date == current_date and not _is_expiry_day_rule(rule)


def _is_item_expired(item, now, timezone_name):
    return _datetime_utc(now, timezone_name) >= _datetime_utc(
        item["expiry_date"],
        timezone_name,
    )


def _is_expiry_occurrence_within_delivery_grace(
    item,
    rule,
    scheduled_at,
    delivered_at,
    timezone_name,
):
    if not _is_expiry_day_rule(rule):
        return False
    expiry_utc = _datetime_utc(item["expiry_date"], timezone_name)
    scheduled_utc = _datetime_utc(scheduled_at, timezone_name)
    delivered_utc = _datetime_utc(delivered_at, timezone_name)
    return (
        scheduled_utc == expiry_utc
        and delivered_utc >= scheduled_utc
        and delivered_utc - expiry_utc
        <= timedelta(seconds=AUTOMATIC_DUE_GRACE_SECONDS)
    )

def _is_terminal_skipped_reminder(existing):
    if not isinstance(existing, dict) or existing.get("status") != "skipped":
        return False
    reason = str(existing.get("error_message") or "").lower()
    return (
        ("beyond the configured" in reason and "catch-up window" in reason)
        or "scheduled before the item was created" in reason
        or "scheduled before the application started" in reason
    )


def _is_terminal_skipped_occurrence(existing_reminders, item, rule):
    return _is_terminal_skipped_reminder(
        existing_reminders.get(_reminder_status_key(item, rule))
    )


def _database_boolean(value, field):
    if isinstance(value, bool):
        return value
    if value in (0, 1) and not isinstance(value, str):
        return bool(value)
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"1", "true"}:
            return True
        if normalized in {"0", "false"}:
            return False
    raise ValueError(f"{field} must contain a boolean value.")


def _email_catch_up_window_minutes():
    raw_value = os.getenv(
        "EMAIL_CATCH_UP_WINDOW_MINUTES",
        str(DEFAULT_EMAIL_CATCH_UP_WINDOW_MINUTES),
    ).strip()
    try:
        minutes = int(raw_value)
        timedelta(minutes=minutes)
    except (ValueError, OverflowError) as error:
        raise ValueError(
            "EMAIL_CATCH_UP_WINDOW_MINUTES must be a non-negative whole number."
        ) from error
    if minutes < 0:
        raise ValueError(
            "EMAIL_CATCH_UP_WINDOW_MINUTES must be a non-negative whole number."
        )
    return minutes


def _slack_catch_up_window_minutes():
    raw_value = os.getenv(
        "SLACK_CATCH_UP_WINDOW_MINUTES",
        str(DEFAULT_SLACK_CATCH_UP_WINDOW_MINUTES),
    ).strip()
    try:
        minutes = int(raw_value)
        timedelta(minutes=minutes)
    except (ValueError, OverflowError) as error:
        raise ValueError(
            "SLACK_CATCH_UP_WINDOW_MINUTES must be a non-negative whole number."
        ) from error
    if minutes < 0:
        raise ValueError(
            "SLACK_CATCH_UP_WINDOW_MINUTES must be a non-negative whole number."
        )
    return minutes


def _slack_overdue_skip_reason(window_minutes):
    return (
        "Skipped because its scheduled time was more than "
        f"{window_minutes} minutes overdue, beyond the configured Slack "
        "catch-up window."
    )


def _email_overdue_skip_reason(window_minutes):
    return (
        "Skipped because its scheduled time was more than "
        f"{window_minutes} minutes overdue, beyond the configured email "
        "catch-up window."
    )


def _recovery_reminder_keys(due, now, timezone_name, catch_up_window):
    zone = ZoneInfo(timezone_name)
    if now.tzinfo is None:
        now = now.replace(tzinfo=zone)
    now_utc = now.astimezone(timezone.utc)
    recovery_cutoff_utc = now_utc - catch_up_window
    recovered = set()
    for item, rule in due:
        scheduled_at = _scheduled_datetime_for(item, rule)
        if scheduled_at.tzinfo is None:
            scheduled_at = scheduled_at.replace(tzinfo=zone)
        if scheduled_at.astimezone(timezone.utc) < recovery_cutoff_utc:
            recovered.add(_reminder_status_key(item, rule))
    return recovered


def _as_time(value):
    if isinstance(value, time):
        return value
    if isinstance(value, timedelta):
        seconds = int(value.total_seconds()) % (24 * 60 * 60)
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return time(hours, minutes, seconds)
    return time.fromisoformat(str(value))


def _slack_destination(
    slack_channel=None,
    slack_user_id=None,
    default_channel=None,
):
    if isinstance(slack_channel, str) and slack_channel.strip():
        return slack_channel.strip()
    if isinstance(slack_user_id, str) and slack_user_id.strip():
        return slack_user_id.strip()
    if isinstance(default_channel, str) and default_channel.strip():
        return default_channel.strip()
    return None


def _iso(value, timezone_name):
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=ZoneInfo(timezone_name))
        return value.isoformat()
    return value.isoformat() if hasattr(value, "isoformat") else str(value)


def get_scheduler_status():
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            f"""
            SELECT
                ss.enabled,
                ss.execution_time,
                ss.stop_all_messages,
                ss.last_execution_at,
                ss.next_execution_at,
                app.timezone
            FROM scheduler_settings AS ss
            CROSS JOIN application_settings AS app
            WHERE ss.id = 1 AND app.id = 1
            """
        )
        row = cursor.fetchone()
        if row is None:
            raise SchedulerRecordNotFoundError

        zone = row["timezone"]
        execution_time = _as_time(row["execution_time"])
        row["enabled"] = bool(row["enabled"])
        row["stop_all_messages"] = bool(row["stop_all_messages"])
        row["execution_time"] = execution_time.strftime("%H:%M")
        row["last_execution_at"] = _iso(row["last_execution_at"], zone)
        row["next_execution_at"] = None
        row["execution_mode"] = "continuous"
        row["poll_interval_seconds"] = SCHEDULER_POLL_INTERVAL_SECONDS
        return row
    finally:
        cursor.close()
        connection.close()


def _map_run(row, timezone_name=None):
    timezone_name = timezone_name or row["timezone_snapshot"]
    started_at = row["started_at"]
    if isinstance(started_at, datetime):
        started_at = started_at.replace(tzinfo=ZoneInfo(timezone_name)).isoformat()
    return {
        "id": str(row["id"]),
        "executionType": row["run_type"].title(),
        "executedAt": started_at,
        "completedAt": _iso(row.get("completed_at"), timezone_name),
        "totalItemsChecked": int(row["items_checked"] or 0),
        "remindersFound": int(row["reminders_found"] or 0),
        "notificationsProcessed": int(row["notifications_processed"] or 0),
        "successfulNotifications": int(row["succeeded"] or 0),
        "failedNotifications": int(row["failed"] or 0),
        "skippedDuplicates": int(row["duplicate_skips"] or 0),
        "executionStatus": row["status"].replace("_", " ").title(),
        "notificationsPaused": row["status"] == "paused",
        "timezone": timezone_name,
        "errorMessage": (
            "Scheduler processing failed. See server logs for details."
            if row["status"] == "failed"
            else None
        ),
    }


def get_scheduler_history(filters):
    page = filters["page"]
    page_size = filters["page_size"]
    conditions = []
    values = []

    if filters.get("start_date"):
        conditions.append("DATE(started_at) >= %s")
        values.append(filters["start_date"])
    if filters.get("end_date"):
        conditions.append("DATE(started_at) <= %s")
        values.append(filters["end_date"])
    if filters.get("status"):
        conditions.append("status = %s")
        values.append(filters["status"])
    if filters.get("search"):
        pattern = f"%{filters['search'].lower()}%"
        conditions.append(
            "(LOWER(CAST(id AS CHAR)) LIKE %s OR LOWER(run_type) LIKE %s "
            "OR LOWER(status) LIKE %s)"
        )
        values.extend((pattern, pattern, pattern))
    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""

    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            f"SELECT COUNT(*) AS total FROM scheduler_runs {where_clause}",
            tuple(values),
        )
        total = cursor.fetchone()["total"]
        cursor.execute(
            f"""
            SELECT
                id, run_type, started_at, completed_at, timezone_snapshot,
                status, items_checked, reminders_found,
                notifications_processed, succeeded, failed, duplicate_skips
            FROM scheduler_runs
            {where_clause}
            ORDER BY started_at DESC, id DESC
            LIMIT %s OFFSET %s
            """,
            tuple(values + [page_size, (page - 1) * page_size]),
        )
        rows = cursor.fetchall()
        records = [_map_run(row) for row in rows]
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


def get_scheduler_run(run_id):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT
                id, run_type, started_at, completed_at, timezone_snapshot,
                status, items_checked, reminders_found,
                notifications_processed, succeeded, failed, duplicate_skips
            FROM scheduler_runs
            WHERE id = %s
            """,
            (run_id,),
        )
        row = cursor.fetchone()
        return _map_run(row) if row else None
    finally:
        cursor.close()
        connection.close()


def _max_expiry_datetime(now, rules):
    now = as_local_datetime(now)
    horizon = now
    for rule in rules:
        if _is_daily_rule(rule):
            horizon = max(horizon, _add_months(now, 1))
        elif rule["interval_unit"] == "months":
            horizon = max(
                horizon,
                _add_months(now, int(rule["interval_value"])),
            )
        else:
            horizon = max(
                horizon,
                now + timedelta(days=int(rule["interval_value"])),
            )
    return horizon


_EXPIRY_SCHEDULE_CHANGED_TIMESTAMP_SQL = """
(
    SELECT MAX(UNIX_TIMESTAMP(schedule_change.created_at))
    FROM activity_logs AS schedule_change
    WHERE schedule_change.item_record_id = i.id
        AND schedule_change.category = 'Items'
        AND schedule_change.action = 'Item Updated'
        AND JSON_CONTAINS_PATH(
            schedule_change.details,
            'one',
            '$.expiry_schedule_changed'
        ) = 1
) AS expiry_schedule_changed_timestamp
"""


def _get_latest_item_schedule_state(cursor, item_record_id):
    cursor.execute(
        f"""
        SELECT
            i.expiry_date,
            i.renewal_cycle_id AS current_cycle_id,
            UNIX_TIMESTAMP(i.created_at) AS created_at_timestamp,
            irs.reminder_time,
            {_EXPIRY_SCHEDULE_CHANGED_TIMESTAMP_SQL}
        FROM items AS i
        LEFT JOIN item_reminder_settings AS irs
            ON irs.item_record_id = i.id
        WHERE i.id = %s
        """,
        (item_record_id,),
    )
    return cursor.fetchone()


def _is_reservation_stale_after_schedule_change(
    latest_item,
    reservation,
    timezone_name,
):
    if "current_cycle_id" not in latest_item:
        return False
    current_cycle_id = latest_item.get("current_cycle_id")
    reserved_cycle_id = reservation["item"].get("renewal_cycle_id")
    if current_cycle_id is not None and current_cycle_id != reserved_cycle_id:
        return True

    if (
        latest_item.get("expiry_date") is None
        or "interval_unit" not in reservation["rule"]
        or "interval_value" not in reservation["rule"]
    ):
        return False

    latest_scheduled_at = _combine_item_reminder_datetime(
        _scheduled_datetime_for(
            latest_item,
            reservation["rule"],
        ),
        timezone_name,
        latest_item,
    )
    return _datetime_utc(
        latest_scheduled_at,
        timezone_name,
    ) != _datetime_utc(
        reservation["scheduled_at"],
        timezone_name,
    )


def _is_retry_occurrence_stale(candidate, rule, timezone_name):
    if (
        candidate.get("current_cycle_id") is not None
        and candidate.get("current_cycle_id") != candidate.get("renewal_cycle_id")
    ):
        return True
    if (
        not rule.get("interval_unit")
        or rule.get("interval_value") is None
        or candidate.get("expiry_date") is None
    ):
        return False

    latest_item = dict(candidate)
    latest_item["item_record_id"] = candidate["item_record_id"]
    latest_item["renewal_cycle_id"] = candidate.get("current_cycle_id")
    latest_item["_scheduled_at"] = None

    old_scheduled_at = _retry_scheduled_datetime(candidate)
    if "reminder_time" not in candidate:
        latest_scheduled_at = _scheduled_datetime_for(latest_item, rule)
        return latest_scheduled_at.date() != old_scheduled_at.date()

    latest_scheduled_at = _combine_item_reminder_datetime(
        _scheduled_datetime_for(latest_item, rule),
        timezone_name,
        latest_item,
    )
    return _datetime_utc(
        latest_scheduled_at,
        timezone_name,
    ) != _datetime_utc(
        _retry_scheduled_datetime(candidate),
        timezone_name,
    )


def _email_ineligibility_reason(item, email_template, app_email_enabled):
    if not item.get("item_email_enabled", True):
        return "Email is disabled for this item."
    if (
        not item.get("email_recipient_id")
        or item.get("email_recipient_status") != "active"
    ):
        return "No active recipient is assigned to this company and item."
    if not _database_boolean(
        item.get("email_recipient_enabled"),
        "recipients.email_enabled",
    ):
        return "Email is disabled for the matched recipient."
    addresses = item.get("email_recipient_addresses")
    if not isinstance(addresses, list) or not addresses:
        return (
            "The matched recipient has no active associated company "
            "email address."
        )
    if not any(
        isinstance(address, str) and is_valid_email_address(address.strip())
        for address in addresses
    ):
        return (
            "The matched recipient has no valid associated company "
            "email address."
        )
    if not _database_boolean(
        app_email_enabled,
        "application_settings.email_enabled",
    ):
        return "Email reminders are disabled in application settings."
    if not _database_boolean(
        email_template.get("enabled", False),
        "email notification template enabled",
    ):
        return "The email notification template is disabled."
    return None


def _email_configuration_reason(item):
    company_id = item.get("company_id")
    if not is_email_delivery_configured(company_id):
        return EMAIL_COMPANY_CONFIGURATION_UNAVAILABLE
    try:
        get_email_configuration(company_id)
    except EmailConfigurationError:
        return EMAIL_COMPANY_CONFIGURATION_UNAVAILABLE
    return None


def _load_active_company_email_addresses(cursor, recipient_ids):
    unique_ids = sorted({
        recipient_id
        for recipient_id in recipient_ids
        if recipient_id is not None
    })
    addresses_by_recipient = {recipient_id: [] for recipient_id in unique_ids}
    batch_size = 250
    for offset in range(0, len(unique_ids), batch_size):
        batch = unique_ids[offset:offset + batch_size]
        placeholders = ", ".join(["%s"] * len(batch))
        cursor.execute(
            f"""
            SELECT
                rea.recipient_id,
                cea.email_address
            FROM recipient_email_addresses AS rea
            JOIN recipients AS r ON r.id = rea.recipient_id
            JOIN company_email_addresses AS cea
                ON cea.id = rea.company_email_id
                AND cea.company_id = r.company_id
            WHERE rea.recipient_id IN ({placeholders})
                AND cea.is_active = 1
            ORDER BY rea.recipient_id, cea.id
            """,
            tuple(batch),
        )
        for row in cursor.fetchall() or []:
            address = row.get("email_address")
            if (
                not isinstance(address, str)
                or not is_valid_email_address(address.strip())
            ):
                continue
            recipient_id = row["recipient_id"]
            normalized = address.strip().casefold()
            existing = {
                value.casefold()
                for value in addresses_by_recipient.setdefault(recipient_id, [])
            }
            if normalized not in existing:
                addresses_by_recipient[recipient_id].append(address.strip())
    return addresses_by_recipient


def _attach_email_recipients(cursor, items):
    pairs = sorted({
        (item.get("company_id"), item.get("item_record_id"))
        for item in items
        if item.get("company_id") is not None
        and item.get("item_record_id") is not None
    })
    recipients_by_pair = {}
    batch_size = 250
    for offset in range(0, len(pairs), batch_size):
        batch = pairs[offset:offset + batch_size]
        pair_conditions = " OR ".join(
            "(recipients.company_id = %s AND selected.item_record_id = %s)"
            for _ in batch
        )
        values = tuple(value for pair in batch for value in pair)
        cursor.execute(
            f"""
            SELECT
                recipients.id AS email_recipient_id,
                recipients.company_id,
                selected.item_record_id,
                recipients.status AS email_recipient_status,
                recipients.email_enabled AS email_recipient_enabled,
                recipients.employee_id AS email_recipient_employee_id
            FROM item_reminder_recipients AS selected
            JOIN recipients
                ON recipients.id = selected.recipient_id
            WHERE {pair_conditions}
            ORDER BY recipients.company_id, selected.item_record_id, recipients.id
            """,
            values,
        )
        for recipient in cursor.fetchall() or []:
            pair = (recipient["company_id"], recipient["item_record_id"])
            recipients_by_pair.setdefault(pair, []).append(recipient)

    recipients = [
        recipient
        for candidates in recipients_by_pair.values()
        for recipient in candidates
    ]
    addresses_by_recipient = _load_active_company_email_addresses(
        cursor,
        [recipient["email_recipient_id"] for recipient in recipients],
    )
    for recipient in recipients:
        recipient["email_recipient_addresses"] = addresses_by_recipient.get(
            recipient["email_recipient_id"],
            [],
        )
        recipient["email_recipient_email"] = (
            recipient["email_recipient_addresses"][0]
            if recipient["email_recipient_addresses"]
            else None
        )

    for item in items:
        candidates = recipients_by_pair.get(
            (item.get("company_id"), item.get("item_record_id")),
            [],
        )
        if not candidates:
            item.update({
                "email_recipient_id": None,
                "email_recipient_email": None,
                "email_recipient_addresses": [],
                "email_recipient_status": None,
                "email_recipient_enabled": False,
                "email_recipient_employee_id": None,
            })
            continue

        def rank(recipient):
            valid_email = any(
                isinstance(address, str)
                and is_valid_email_address(address.strip())
                for address in recipient["email_recipient_addresses"]
            )
            active = recipient["email_recipient_status"] == "active"
            enabled = _database_boolean(
                recipient["email_recipient_enabled"],
                "recipients.email_enabled",
            )
            eligible = active and enabled and valid_email
            return (
                0 if eligible else 1,
                0 if active else 1,
                0 if enabled else 1,
                0 if valid_email else 1,
                int(recipient["email_recipient_id"]),
            )

        selected = min(candidates, key=rank)
        item.update({
            "email_recipient_id": selected["email_recipient_id"],
            "email_recipient_email": selected["email_recipient_email"],
            "email_recipient_addresses": selected["email_recipient_addresses"],
            "email_recipient_status": selected["email_recipient_status"],
            "email_recipient_enabled": _database_boolean(
                selected["email_recipient_enabled"],
                "recipients.email_enabled",
            ),
            "email_recipient_employee_id": selected.get(
                "email_recipient_employee_id"
            ),
        })


def _load_item_reminder_configurations(cursor, items):
    item_ids = sorted({
        item["item_record_id"]
        for item in items
        if item.get("item_record_id") is not None
    })
    if not item_ids:
        return

    for item in items:
        item.update({
            "reminder_time": None,
            "reminder_rule_ids": set(),
            "item_email_enabled": False,
            "item_slack_enabled": False,
            "selected_recipient_ids": [],
        })

    placeholders = ", ".join(["%s"] * len(item_ids))
    cursor.execute(
        f"""
        SELECT item_record_id, reminder_time, email_enabled, slack_enabled
        FROM item_reminder_settings
        WHERE item_record_id IN ({placeholders})
        """,
        tuple(item_ids),
    )
    items_by_id = {item["item_record_id"]: item for item in items}
    for row in cursor.fetchall() or []:
        item = items_by_id.get(row["item_record_id"])
        if item is not None:
            item["reminder_time"] = row["reminder_time"]
            item["item_email_enabled"] = _database_boolean(
                row["email_enabled"],
                "item_reminder_settings.email_enabled",
            )
            item["item_slack_enabled"] = _database_boolean(
                row["slack_enabled"],
                "item_reminder_settings.slack_enabled",
            )

    cursor.execute(
        f"""
        SELECT selected.item_record_id, selected.reminder_rule_id
        FROM item_reminder_rules AS selected
        WHERE selected.item_record_id IN ({placeholders})
        """,
        tuple(item_ids),
    )
    for row in cursor.fetchall() or []:
        item = items_by_id.get(row["item_record_id"])
        if item is not None:
            item["reminder_rule_ids"].add(row["reminder_rule_id"])

    cursor.execute(
        f"""
        SELECT item_record_id, recipient_id
        FROM item_reminder_recipients
        WHERE item_record_id IN ({placeholders})
        """,
        tuple(item_ids),
    )
    for row in cursor.fetchall() or []:
        item = items_by_id.get(row["item_record_id"])
        if item is not None:
            item["selected_recipient_ids"].append(row["recipient_id"])


def _load_supported_reminder_rules(cursor):
    rule_codes = tuple(SUPPORTED_REMINDER_RULES)
    placeholders = ", ".join(["%s"] * len(rule_codes))
    cursor.execute(
        f"""
        SELECT id, rule_code, name, interval_unit, interval_value
        FROM reminder_rules
        WHERE rule_code IN ({placeholders})
        """,
        rule_codes,
    )
    rules = cursor.fetchall() or []
    rules_by_code = {rule["rule_code"]: rule for rule in rules}
    if set(rules_by_code) != set(rule_codes):
        missing = sorted(set(rule_codes) - set(rules_by_code))
        raise RuntimeError(
            "Canonical reminder rules are missing from reminder_rules: "
            + ", ".join(missing)
        )

    for rule_code, (name, interval_unit, interval_value) in (
        SUPPORTED_REMINDER_RULES.items()
    ):
        rule = rules_by_code[rule_code]
        if (
            rule["name"] != name
            or rule["interval_unit"] != interval_unit
            or rule["interval_value"] != interval_value
        ):
            raise RuntimeError(
                f"Reminder rule {rule_code} does not match its canonical definition."
            )

    return sorted(
        rules_by_code.values(),
        key=lambda rule: (
            0 if rule["interval_unit"] == "months" else 1,
            -rule["interval_value"],
        ),
    )


def get_upcoming_reminders(filters):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT timezone, reminders_enabled
            FROM application_settings
            WHERE id = 1
            """
        )
        app_settings = cursor.fetchone()
        if app_settings is None:
            raise SchedulerRecordNotFoundError

        timezone_name = app_settings["timezone"]
        now = datetime.now(ZoneInfo(timezone_name)).replace(tzinfo=None)
        rules = _load_supported_reminder_rules(cursor)

        cursor.execute(
            """
            SELECT
                i.id AS item_record_id,
                i.item_id,
                i.item_name,
                i.category,
                i.company_id,
                c.company_name,
                i.employee_id,
                i.expiry_date,
                e.name AS employee_name,
                e.email AS employee_email,
                r.id AS recipient_id,
                r.status AS recipient_status,
                r.email_enabled AS recipient_email_enabled,
                r.sms_enabled,
                sr.id AS slack_recipient_id,
                sr.status AS slack_recipient_status,
                sr.slack_enabled AS slack_recipient_enabled,
                sr.slack_user_id,
                sr.slack_channel,
                ss.stop_all_messages,
                app.email_enabled AS app_email_enabled,
                app.reminders_enabled
            FROM items AS i
            LEFT JOIN employees AS e ON e.id = i.employee_id
            LEFT JOIN recipients AS r ON r.employee_id = e.id
            LEFT JOIN (
                SELECT
                    candidate.*,
                    selected.item_record_id AS selected_item_record_id,
                    ROW_NUMBER() OVER (
                        PARTITION BY selected.item_record_id
                        ORDER BY
                            CASE
                                WHEN candidate.status = 'active'
                                    AND candidate.slack_enabled = 1
                                    AND NULLIF(TRIM(candidate.slack_channel), '') IS NOT NULL
                                THEN 0
                                ELSE 1
                            END,
                            candidate.id
                    ) AS recipient_rank
                FROM recipients AS candidate
                JOIN item_reminder_recipients AS selected
                    ON selected.recipient_id = candidate.id
            ) AS sr
                ON sr.company_id = i.company_id
                AND sr.selected_item_record_id = i.id
                AND sr.recipient_rank = 1
            LEFT JOIN companies AS c ON c.id = i.company_id
            CROSS JOIN scheduler_settings AS ss
            CROSS JOIN application_settings AS app
            WHERE i.expiry_date >= %s
                AND i.expiry_date <= %s
                AND ss.id = 1
                AND app.id = 1
            ORDER BY i.expiry_date, i.id
            """,
            (now, _max_expiry_datetime(now, rules)),
        )
        items = cursor.fetchall() or []
        _load_item_reminder_configurations(cursor, items)
        _attach_email_recipients(cursor, items)

        cursor.execute(
            """
            SELECT channel, enabled
            FROM notification_templates
            """
        )
        templates = {}
        for row in cursor.fetchall():
            templates[row["channel"]] = (
                _database_boolean(
                    row["enabled"],
                    "email notification template enabled",
                )
                if row["channel"] == "email"
                else bool(row["enabled"])
            )

        reminders = []
        for item in items:
            if (
                filters.get("item_record_id") is not None
                and item["item_record_id"] != filters["item_record_id"]
            ):
                continue
            for rule in rules:
                if rule["id"] not in item["reminder_rule_ids"]:
                    continue
                if (
                    filters.get("rule_code")
                    and rule["rule_code"] != filters["rule_code"]
                ):
                    continue
                scheduled_dates = _daily_reminder_datetimes(item, rule)
                for scheduled_date in scheduled_dates:
                    scheduled = _combine_item_reminder_datetime(
                        scheduled_date,
                        timezone_name,
                        item,
                    )
                    if scheduled < now:
                        continue
                    start_date = filters.get("start_date")
                    if start_date and scheduled < datetime.combine(start_date, time.min):
                        continue
                    end_date = filters.get("end_date")
                    if end_date and scheduled >= datetime.combine(
                        end_date + timedelta(days=1),
                        time.min,
                    ):
                        continue

                    search = filters.get("search", "").lower()
                    if search and not any(
                        search in str(value or "").lower()
                        for value in (
                            item["item_id"],
                            item["item_name"],
                            item["employee_name"],
                            rule["name"],
                        )
                    ):
                        continue

                    channels = []
                    if (
                        item["item_slack_enabled"]
                        and item["slack_recipient_id"]
                        and item["slack_recipient_status"] == "active"
                        and item["slack_recipient_enabled"]
                        and _slack_destination(
                            item["slack_channel"],
                            item.get("slack_user_id"),
                            get_slack_configuration().default_channel,
                        )
                        and templates.get("slack", False)
                    ):
                        channels.append("slack")

                    if (
                        item["item_email_enabled"]
                        and _email_ineligibility_reason(
                            item,
                            {"enabled": templates.get("email", False)},
                            item["app_email_enabled"],
                        )
                        is None
                    ):
                        channels.append("email")

                    if filters.get("channel") and filters["channel"] not in channels:
                        continue

                    if not _database_boolean(
                        app_settings["reminders_enabled"],
                        "application_settings.reminders_enabled",
                    ):
                        status = "Reminders Disabled"
                    elif _database_boolean(
                        item["stop_all_messages"],
                        "scheduler_settings.stop_all_messages",
                    ):
                        status = "Stop All Messages Enabled"
                    elif not channels:
                        status = "No Active Recipient or Enabled Channel"
                    else:
                        status = "Scheduled (Delivery Disabled)"

                    reminders.append({
                        "itemId": item["item_record_id"],
                        "itemRecordId": item["item_record_id"],
                        "itemCode": item["item_id"],
                        "companyId": item["company_id"],
                        "companyName": item["company_name"],
                        "employeeId": item["employee_id"],
                        "employeeName": item["employee_name"],
                        "employeeEmail": item["employee_email"],
                        "itemName": item["item_name"],
                        "category": item["category"],
                        "expiryDate": item["expiry_date"].isoformat(),
                        "timezone": timezone_name,
                        "ruleId": rule["rule_code"],
                        "ruleName": rule["name"],
                        "scheduledReminderDate": scheduled.isoformat(),
                        "channels": channels,
                        "status": status,
                        "deliveryEnabled": False,
                    })

        reminders.sort(
            key=lambda row: (
                row["scheduledReminderDate"],
                row["itemName"].lower(),
                row["ruleName"].lower(),
            )
        )
        total = len(reminders)
        page = filters["page"]
        page_size = filters["page_size"]
        start = (page - 1) * page_size
        return {
            "records": reminders[start:start + page_size],
            "total": total,
            "page": page,
            "pageSize": page_size,
            "totalPages": max(1, (total + page_size - 1) // page_size),
        }
    finally:
        cursor.close()
        connection.close()


def _get_due_reminders(
    cursor,
    now,
    timezone_name,
    *,
    execution_time=None,
    include_email_recipients=True,
    item_offset=None,
    item_batch_size=None,
):
    now = as_local_datetime(now)
    rules = _load_supported_reminder_rules(cursor)
    expiry_horizon = _max_expiry_datetime(now, rules)
    item_query_values = []
    item_page_join = ""
    earliest_expiry = None
    if item_batch_size is not None:
        earliest_expiry = datetime.combine(now.date(), time.min)
        item_page_join = """
            JOIN (
                SELECT page.id
                FROM items AS page
                WHERE page.expiry_date <= %s
                    AND page.expiry_date >= %s
                ORDER BY page.expiry_date DESC, page.id
                LIMIT %s OFFSET %s
            ) AS recovery_page ON recovery_page.id = i.id
        """
        item_query_values.extend([
            expiry_horizon,
            earliest_expiry,
            item_batch_size,
            item_offset or 0,
        ])
    item_query = """
        SELECT
            i.id AS item_record_id,
            i.item_id,
            i.item_name,
            i.company_id,
            c.company_name,
            i.employee_id,
            i.expiry_date,
            UNIX_TIMESTAMP(i.created_at) AS created_at_timestamp,
            {expiry_schedule_changed_select},
            e.name AS employee_name,
            r.id AS recipient_id,
            r.status AS recipient_status,
            r.email_enabled AS recipient_email_enabled,
            r.sms_enabled,
            sr.id AS slack_recipient_id,
            sr.status AS slack_recipient_status,
            sr.slack_enabled AS slack_recipient_enabled,
            sr.slack_user_id,
            sr.slack_channel,
            COALESCE(sr.employee_id, i.employee_id) AS slack_employee_id,
            COALESCE(slack_employee.name, e.name) AS slack_employee_name,
            i.renewal_cycle_id
        FROM items AS i
        {item_page_join}
        LEFT JOIN employees AS e ON e.id = i.employee_id
        LEFT JOIN recipients AS r ON r.employee_id = e.id
        LEFT JOIN (
            SELECT
                candidate.*,
                selected.item_record_id AS selected_item_record_id,
                ROW_NUMBER() OVER (
                    PARTITION BY selected.item_record_id
                    ORDER BY
                        CASE
                            WHEN candidate.status = 'active'
                                AND candidate.slack_enabled = 1
                                AND NULLIF(TRIM(candidate.slack_channel), '') IS NOT NULL
                            THEN 0
                            ELSE 1
                        END,
                        candidate.id
                ) AS recipient_rank
            FROM recipients AS candidate
            JOIN item_reminder_recipients AS selected
                ON selected.recipient_id = candidate.id
        ) AS sr
            ON sr.company_id = i.company_id
            AND sr.selected_item_record_id = i.id
            AND sr.recipient_rank = 1
        LEFT JOIN employees AS slack_employee ON slack_employee.id = sr.employee_id
        LEFT JOIN companies AS c ON c.id = i.company_id
        WHERE i.expiry_date <= %s
    """.format(
        item_page_join=item_page_join,
        expiry_schedule_changed_select=(
            _EXPIRY_SCHEDULE_CHANGED_TIMESTAMP_SQL
        ),
    )
    item_query_values.append(expiry_horizon)
    if item_batch_size is not None:
        item_query += " AND i.expiry_date >= %s"
        item_query_values.append(earliest_expiry)
    item_query += " ORDER BY i.expiry_date DESC, i.id"
    cursor.execute(item_query, tuple(item_query_values))
    items = cursor.fetchall() or []
    _load_item_reminder_configurations(cursor, items)
    if include_email_recipients:
        _attach_email_recipients(cursor, items)
    cursor.execute(
        "SELECT channel, enabled, subject, body FROM notification_templates"
    )
    templates = {}
    for row in cursor.fetchall() or []:
        templates[row["channel"]] = {
            "enabled": (
                _database_boolean(
                    row["enabled"],
                    "email notification template enabled",
                )
                if row["channel"] == "email"
                else bool(row["enabled"])
            ),
            "body": row["body"],
            "subject": row.get("subject"),
        }

    due = _expand_due_reminders(
        items,
        rules,
        now,
        timezone_name,
        execution_time,
    )
    return items, rules, templates, due


def _scheduler_batch_progress(items, item_offset, item_batch_size, reservations=0):
    if item_batch_size is None:
        return {}
    item_ids = {item["item_record_id"] for item in items}
    return {
        "batchItemsScanned": len(item_ids),
        "batchNextOffset": (item_offset or 0) + len(item_ids),
        "batchHasMoreItems": len(item_ids) == item_batch_size,
        "batchHasMoreWork": reservations >= MAX_AUTOMATIC_REMINDER_BATCH_SIZE,
    }


def _empty_automatic_batch_result(
    channel,
    items,
    item_offset,
    item_batch_size,
    *,
    reminders_found=0,
    skipped_reminders=(),
):
    return {
        "id": None,
        "executionType": f"Automatic {channel} Delivery",
        "totalItemsChecked": len(items),
        "remindersFound": reminders_found,
        "eligibleReminders": 0,
        "notificationsProcessed": 0,
        "successfulNotifications": 0,
        "failedNotifications": 0,
        "recoveredPending": 0,
        "recoveryCandidates": 0,
        "recoveredNotifications": 0,
        "retryScheduled": 0,
        "skippedDuplicates": 0,
        "skippedReminders": list(skipped_reminders),
        "executionStatus": "Completed",
        "notificationsPaused": False,
        "deliveryEnabled": True,
        "message": f"No {channel.lower()} reminders were eligible for processing.",
        **_scheduler_batch_progress(
            items,
            item_offset,
            item_batch_size,
        ),
    }


def _load_renewal_lifecycle_boundaries(cursor, item_ids):
    if not item_ids:
        return {}
    placeholders = ", ".join(["%s"] * len(item_ids))
    cursor.execute(
        f"""
        SELECT
            item_record_id,
            previous_cycle_id,
            new_cycle_id,
            confirmed_at
        FROM certificate_renewals
        WHERE item_record_id IN ({placeholders})
        ORDER BY item_record_id, confirmed_at, id
        """,
        tuple(item_ids),
    )
    boundaries = {}
    for row in cursor.fetchall() or []:
        boundaries.setdefault(row["item_record_id"], []).append({
            "previous_cycle_id": row["previous_cycle_id"],
            "new_cycle_id": row["new_cycle_id"],
            "confirmed_at": row["confirmed_at"],
        })
    return boundaries


def _history_successful_at(row):
    for field in ("sent_at", "delivered_at", "created_at"):
        value = row.get(field)
        if value is not None:
            return value
    return None


def _success_belongs_to_current_lifecycle(
    item,
    row,
    boundaries,
):
    current_cycle_id = item.get("renewal_cycle_id")
    candidate_cycle_id = row.get("renewal_cycle_id")
    if candidate_cycle_id is not None and candidate_cycle_id == current_cycle_id:
        return True

    item_boundaries = boundaries or []
    if not item_boundaries:
        return True

    latest_boundary = item_boundaries[-1]
    previous_cycle_ids = {
        boundary["previous_cycle_id"]
        for boundary in item_boundaries
        if boundary.get("previous_cycle_id") is not None
    }
    known_new_cycle_ids = {
        boundary["new_cycle_id"]
        for boundary in item_boundaries
        if boundary.get("new_cycle_id") is not None
    }

    success_at = _history_successful_at(row)
    if success_at is None:
        if candidate_cycle_id == latest_boundary["new_cycle_id"]:
            return True
        if candidate_cycle_id in previous_cycle_ids:
            return False
        if candidate_cycle_id in known_new_cycle_ids:
            return False
        return False

    if isinstance(success_at, str):
        success_at = datetime.fromisoformat(success_at)

    confirmed_at = latest_boundary["confirmed_at"]
    if isinstance(confirmed_at, str):
        confirmed_at = datetime.fromisoformat(confirmed_at)

    if success_at < confirmed_at:
        return False
    if candidate_cycle_id in previous_cycle_ids:
        return False
    if candidate_cycle_id in known_new_cycle_ids:
        return candidate_cycle_id == latest_boundary["new_cycle_id"]
    return True


def _get_existing_slack_reminder_statuses(cursor, due):
    if not due:
        return {}

    item_ids = sorted({item["item_record_id"] for item, _ in due})
    items_by_id = {item["item_record_id"]: item for item, _ in due}
    boundaries_by_item = _load_renewal_lifecycle_boundaries(cursor, item_ids)
    rule_ids = sorted({rule["id"] for _, rule in due})
    item_placeholders = ", ".join(["%s"] * len(item_ids))
    rule_placeholders = ", ".join(["%s"] * len(rule_ids))
    cursor.execute(
        f"""
            SELECT
                rl.id,
                rl.item_record_id,
                rl.reminder_rule_id,
                rl.renewal_cycle_id,
                rl.scheduled_date,
                rr.rule_code,
                rl.status,
                rl.error_message,
                rl.retry_count,
                rl.sent_at,
                rl.delivered_at,
                rl.created_at,
                (
                    SELECT COUNT(*)
                    FROM reminder_log_attempts AS attempts
                    WHERE attempts.reminder_log_id = rl.id
                ) AS attempt_count
            FROM reminder_log AS rl
            JOIN reminder_rules AS rr ON rr.id = rl.reminder_rule_id
            WHERE rl.channel = 'slack'
                AND rl.item_record_id IN ({item_placeholders})
                AND rl.reminder_rule_id IN ({rule_placeholders})
        """,
        (*item_ids, *rule_ids),
    )
    result = {}
    for row in cursor.fetchall():
        item = items_by_id.get(row["item_record_id"])
        if item is None:
            continue
        if row.get("status") not in {"sent", "delivered"}:
            continue
        boundaries = boundaries_by_item.get(row["item_record_id"], [])
        if not _success_belongs_to_current_lifecycle(item, row, boundaries):
            continue
        scheduled_date = (
            row["scheduled_date"].date()
            if hasattr(row["scheduled_date"], "date")
            else row["scheduled_date"]
        )
        key = (
            row["item_record_id"],
            row["reminder_rule_id"],
            item.get("renewal_cycle_id"),
            scheduled_date,
        )
        existing = result.get(key)
        if existing is None or int(row.get("attempt_count") or 0) >= int(existing.get("attempt_count") or 0):
            result[key] = row
    return result


def _partition_automatic_due_reminders(
    due,
    now,
    existing_reminders,
    timezone_name="America/New_York",
    catch_up_window=None,
):
    if catch_up_window is None:
        catch_up_window = timedelta(
            minutes=DEFAULT_SLACK_CATCH_UP_WINDOW_MINUTES
        )
    zone = ZoneInfo(timezone_name)
    if now.tzinfo is None:
        now = now.replace(tzinfo=zone)
    else:
        now = now.astimezone(zone)
    now_utc = now.astimezone(timezone.utc)
    cutoff_utc = now_utc - catch_up_window
    current_due = []
    missed_due = []
    for item, rule in due:
        if _is_scheduled_before_item_schedule_established(
            item,
            _scheduled_datetime_for(item, rule),
            timezone_name,
        ):
            continue
        cycle_key = _reminder_status_key(item, rule)
        existing = existing_reminders.get(cycle_key)
        if existing:
            status = existing.get("status") if isinstance(existing, dict) else existing
            attempt_count = int(existing.get("attempt_count") or 0) if isinstance(existing, dict) else 0
            if (
                status not in {"scheduled", "skipped"}
                or attempt_count
                or _is_terminal_skipped_reminder(existing)
            ):
                continue

        scheduled_at = _scheduled_datetime_for(item, rule)
        if scheduled_at.tzinfo is None:
            scheduled_at = scheduled_at.replace(tzinfo=zone)
        else:
            scheduled_at = scheduled_at.astimezone(zone)
        scheduled_utc = scheduled_at.astimezone(timezone.utc)
        if (
            item.get("expiry_date") is not None
            and _is_item_expired(item, now, timezone_name)
            and not _is_expiry_occurrence_within_delivery_grace(
                item,
                rule,
                scheduled_at,
                now,
                timezone_name,
            )
        ):
            continue
        if scheduled_utc > now_utc:
            continue
        if scheduled_utc < cutoff_utc:
            missed_due.append((item, rule))
            continue
        current_due.append((item, rule))
    return current_due, missed_due


def _partition_automatic_email_due_reminders(
    due,
    now,
    existing_reminders,
    timezone_name,
    catch_up_window,
):
    zone = ZoneInfo(timezone_name)
    if now.tzinfo is None:
        now = now.replace(tzinfo=zone)
    else:
        now = now.astimezone(zone)
    now_utc = now.astimezone(timezone.utc)
    cutoff_utc = now_utc - catch_up_window
    current_due = []
    missed_due = []

    for item, rule in due:
        if _is_scheduled_before_item_schedule_established(
            item,
            _scheduled_datetime_for(item, rule),
            timezone_name,
        ):
            continue
        cycle_key = _reminder_status_key(item, rule)
        existing = existing_reminders.get(cycle_key)
        if existing:
            status = existing.get("status") if isinstance(existing, dict) else existing
            attempt_count = (
                int(existing.get("attempt_count") or 0)
                if isinstance(existing, dict)
                else 0
            )
            if (
                status not in {"scheduled", "skipped"}
                or attempt_count
                or _is_terminal_skipped_reminder(existing)
            ):
                continue

        scheduled_at = _scheduled_datetime_for(item, rule)
        if scheduled_at.tzinfo is None:
            scheduled_at = scheduled_at.replace(tzinfo=zone)
        else:
            scheduled_at = scheduled_at.astimezone(zone)
        scheduled_utc = scheduled_at.astimezone(timezone.utc)
        if (
            item.get("expiry_date") is not None
            and _is_item_expired(item, now, timezone_name)
            and not _is_expiry_occurrence_within_delivery_grace(
                item,
                rule,
                scheduled_at,
                now,
                timezone_name,
            )
        ):
            continue
        if scheduled_utc > now_utc:
            continue
        if scheduled_utc < cutoff_utc:
            missed_due.append((item, rule))
            continue
        current_due.append((item, rule))

    return current_due, missed_due


def _record_slack_processing_status(
    cursor,
    *,
    run_id,
    item,
    rule,
    scheduled_at,
    timezone_name,
    cycle_id,
    status,
    reason,
):
    if status not in {"scheduled", "skipped"}:
        raise ValueError("Only scheduled or skipped reminder records can be persisted.")
    if _is_scheduled_before_item_schedule_established(
        item,
        scheduled_at,
        timezone_name,
    ):
        return False

    scheduled_date = scheduled_at.date()
    scheduled_condition = "AND rl.scheduled_date = %s"
    params = [item["item_record_id"], rule["id"], cycle_id]
    params.append(scheduled_date)
    cursor.execute(
        f"""
        SELECT
            rl.id,
            rl.status,
            rl.error_message,
            (
                SELECT COUNT(*)
                FROM reminder_log_attempts AS attempts
                WHERE attempts.reminder_log_id = rl.id
            ) AS attempt_count
        FROM reminder_log AS rl
        WHERE rl.channel = 'slack'
            AND rl.item_record_id = %s
            AND rl.reminder_rule_id = %s
            AND rl.renewal_cycle_id <=> %s
            {scheduled_condition}
        FOR UPDATE
        """,
        tuple(params),
    )
    existing = cursor.fetchone()
    if existing is not None:
        if _is_terminal_skipped_reminder(existing):
            return False
        if (
            existing["status"] in {"scheduled", "skipped"}
            and not existing["attempt_count"]
        ):
            cursor.execute(
                """
                UPDATE reminder_log
                SET scheduler_run_id = COALESCE(%s, scheduler_run_id),
                    status = %s,
                    error_message = %s
                WHERE id = %s
                    AND status = %s
                """,
                (run_id, status, reason, existing["id"], existing["status"]),
            )
            return cursor.rowcount == 1
        return False

    cursor.execute(
        """
        INSERT INTO reminder_log (
            scheduler_run_id,
            item_record_id,
            employee_id,
            recipient_id,
            reminder_rule_id,
            channel,
            renewal_cycle_id,
            scheduled_date,
            scheduled_time,
            timezone_snapshot,
            status,
            retry_count,
            error_message,
            recipient_snapshot
        )
        VALUES (%s, %s, %s, %s, %s, 'slack', %s, %s, %s, %s, %s, 0, %s, %s)
        """,
        (
            run_id,
            item["item_record_id"],
            item.get("slack_employee_id", item.get("employee_id")),
            item.get("slack_recipient_id"),
            rule["id"],
            cycle_id,
            scheduled_at.date(),
            scheduled_at.time(),
            timezone_name,
            status,
            reason,
            item.get("slack_channel"),
        ),
    )
    return True


def _slack_ineligibility_reason(
    item,
    slack_template,
    default_channel=None,
):
    if not item.get("item_slack_enabled", True):
        return "Slack is disabled for this item."
    if default_channel is None:
        try:
            default_channel = get_slack_configuration().default_channel
        except SlackConfigurationError:
            default_channel = None
    if (
        not item["slack_recipient_id"]
        or item["slack_recipient_status"] != "active"
    ):
        return "No active recipient is assigned to this company and item."
    if not item["slack_recipient_enabled"]:
        return "Slack is disabled for the matched recipient."
    if not _slack_destination(
        item["slack_channel"],
        item.get("slack_user_id"),
        default_channel,
    ):
        return "The matched recipient has no configured Slack channel."
    if not slack_template.get("enabled", False):
        return "The Slack notification template is disabled."
    return None


def _record_email_processing_status(
    cursor,
    *,
    run_id,
    item,
    rule,
    scheduled_at,
    timezone_name,
    cycle_id,
    status,
    reason,
):
    if status not in {"scheduled", "skipped"}:
        raise ValueError("Only scheduled or skipped reminder records can be persisted.")
    if _is_scheduled_before_item_schedule_established(
        item,
        scheduled_at,
        timezone_name,
    ):
        return False

    scheduled_date = scheduled_at.date()
    scheduled_condition = "AND rl.scheduled_date = %s"
    params = [item["item_record_id"], rule["id"], cycle_id]
    params.append(scheduled_date)
    cursor.execute(
        f"""
        SELECT
            rl.id,
            rl.status,
            rl.error_message,
            (
                SELECT COUNT(*)
                FROM reminder_log_attempts AS attempts
                WHERE attempts.reminder_log_id = rl.id
            ) AS attempt_count
        FROM reminder_log AS rl
        WHERE rl.item_record_id = %s
            AND rl.reminder_rule_id = %s
            AND rl.renewal_cycle_id <=> %s
            AND rl.channel = 'email'
            {scheduled_condition}
        FOR UPDATE
        """,
        tuple(params),
    )
    existing = cursor.fetchone()
    if existing is not None:
        if _is_terminal_skipped_reminder(existing):
            return False
        if (
            existing["status"] in {"scheduled", "skipped"}
            and not existing["attempt_count"]
        ):
            cursor.execute(
                """
                UPDATE reminder_log
                SET scheduler_run_id = COALESCE(%s, scheduler_run_id),
                    recipient_id = %s,
                    status = %s,
                    error_message = %s
                WHERE id = %s
                    AND status = %s
                """,
                (
                    run_id,
                    item.get("email_recipient_id"),
                    status,
                    reason,
                    existing["id"],
                    existing["status"],
                ),
            )
            return cursor.rowcount == 1
        return False

    address = item.get("email_recipient_email")
    recipient_snapshot = (
        address.strip()
        if isinstance(address, str) and is_valid_email_address(address.strip())
        else None
    )
    cursor.execute(
        """
        INSERT INTO reminder_log (
            scheduler_run_id,
            item_record_id,
            employee_id,
            recipient_id,
            reminder_rule_id,
            channel,
            renewal_cycle_id,
            scheduled_date,
            scheduled_time,
            timezone_snapshot,
            status,
            retry_count,
            error_message,
            recipient_snapshot
        )
        VALUES (%s, %s, %s, %s, %s, 'email', %s, %s, %s, %s, %s, 0, %s, %s)
        """,
        (
            run_id,
            item["item_record_id"],
            item.get("email_recipient_employee_id"),
            item.get("email_recipient_id"),
            rule["id"],
            cycle_id,
            scheduled_at.date(),
            scheduled_at.time(),
            timezone_name,
            status,
            reason,
            recipient_snapshot,
        ),
    )
    return True


def _format_reminder_explanations(reminders):
    return "\n".join(
        f"{reminder['itemName']} ({reminder['ruleName']}): {reminder['reason']}"
        for reminder in reminders
    )


def run_safe_scheduler(admin_id, now=None, *, startup_at=None):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT enabled, stop_all_messages, execution_time
            FROM scheduler_settings
            WHERE id = 1
            FOR UPDATE
            """
        )
        settings = cursor.fetchone()
        if settings is None:
            raise SchedulerRecordNotFoundError
        cursor.execute(
            """
            SELECT timezone, reminders_enabled, email_enabled
            FROM application_settings
            WHERE id = 1
            """
        )
        app_settings = cursor.fetchone()
        if app_settings is None:
            raise SchedulerRecordNotFoundError

        timezone_name = app_settings["timezone"]
        zone = ZoneInfo(timezone_name)
        current = now or datetime.now(zone)
        if current.tzinfo is None:
            current = current.replace(tzinfo=zone)
        local_now = current.astimezone(zone)
        local_now_naive = local_now.replace(tzinfo=None)
        items, _, templates, due = _get_due_reminders(
            cursor,
            local_now_naive,
            timezone_name,
            execution_time=settings.get("execution_time"),
        )
        due = _apply_configured_execution_time(
            due,
            timezone_name,
            settings.get("execution_time"),
        )
        due = _filter_due_before_item_schedule_established(
            due,
            timezone_name,
        )
        prestartup_due = [
            (item, rule)
            for item, rule in due
            if _is_scheduled_before_startup(
                _scheduled_datetime_for(item, rule),
                startup_at,
                timezone_name,
            )
        ]
        prestartup_due_keys = {
            _reminder_status_key(item, rule)
            for item, rule in prestartup_due
        }
        existing_email_reminders = _get_existing_email_reminder_statuses(
            cursor,
            due,
        )
        email_due = _filter_email_due_reminders(
            due,
            existing_email_reminders,
            timezone_name,
            local_now_naive,
        )
        email_due_keys = {
            _reminder_status_key(item, rule)
            for item, rule in email_due
        }
        run_status = "completed"
        paused_reason = None
        if settings["stop_all_messages"]:
            run_status = "paused"
            paused_reason = "Stop All Messages is enabled."
        elif not app_settings["reminders_enabled"]:
            run_status = "paused"
            paused_reason = "Reminders are disabled in application settings."

        cursor.execute(
            """
            INSERT INTO scheduler_runs (
                run_type, started_at, timezone_snapshot, status,
                triggered_by_admin_id
            )
            VALUES ('manual', %s, %s, 'running', %s)
            """,
            (local_now_naive, timezone_name, admin_id),
        )
        run_id = cursor.lastrowid

        duplicate_skips = 0
        processing_records = 0
        no_recipient = 0
        no_channel = 0
        skipped_reminders = []
        if run_status != "paused":
            for item, rule in due:
                scheduled_at = _scheduled_datetime_for(item, rule)
                reminder_key = _reminder_status_key(item, rule)
                if reminder_key in prestartup_due_keys:
                    for record_status in (
                        _record_email_processing_status,
                        _record_slack_processing_status,
                    ):
                        if record_status(
                            cursor,
                            run_id=run_id,
                            item=item,
                            rule=rule,
                            scheduled_at=scheduled_at,
                            timezone_name=timezone_name,
                            cycle_id=item.get("renewal_cycle_id"),
                            status="skipped",
                            reason=PRE_STARTUP_REMINDER_SKIP_REASON,
                        ):
                            processing_records += 1
                        else:
                            duplicate_skips += 1
                    skipped_reminders.append(
                        _skipped_slack_reminder(
                            item,
                            rule,
                            PRE_STARTUP_REMINDER_SKIP_REASON,
                        )
                    )
                    continue
                recipient_active = (
                    item["recipient_id"]
                    and item["recipient_status"] == "active"
                )
                slack_recipient_active = (
                    item["slack_recipient_id"]
                    and item["slack_recipient_status"] == "active"
                )
                email_recipient_active = (
                    item.get("email_recipient_id")
                    and item.get("email_recipient_status") == "active"
                )
                if (
                    not recipient_active
                    and not slack_recipient_active
                    and not email_recipient_active
                ):
                    no_recipient += 1

                channels = []
                email_reason = _email_ineligibility_reason(
                    item,
                    templates.get("email", {}),
                    app_settings["email_enabled"],
                )
                email_key = _reminder_status_key(item, rule)
                if email_reason is None and email_key in email_due_keys:
                    channels.append("email")
                if (
                    recipient_active
                    and bool(item["sms_enabled"])
                    and templates.get("sms", {}).get("enabled", False)
                ):
                    channels.append("sms")

                if email_key in email_due_keys:
                    if _record_email_processing_status(
                        cursor,
                        run_id=run_id,
                        item=item,
                        rule=rule,
                        scheduled_at=scheduled_at,
                        timezone_name=timezone_name,
                        cycle_id=item.get("renewal_cycle_id"),
                        status="scheduled" if email_reason is None else "skipped",
                        reason=email_reason,
                    ):
                        processing_records += 1
                    else:
                        duplicate_skips += 1

                ineligibility_reason = _slack_ineligibility_reason(
                    item,
                    templates.get("slack", {}),
                )
                if ineligibility_reason is None:
                    channels.append("slack")
                    if _record_slack_processing_status(
                        cursor,
                        run_id=run_id,
                        item=item,
                        rule=rule,
                        scheduled_at=scheduled_at,
                        timezone_name=timezone_name,
                        cycle_id=item.get("renewal_cycle_id"),
                        status="scheduled",
                        reason=(
                            "No messages were sent during safe scheduler "
                            "processing."
                        ),
                    ):
                        processing_records += 1
                    else:
                        duplicate_skips += 1
                        skipped_reminders.append(
                            _skipped_slack_reminder(
                                item,
                                rule,
                                "A delivery record or reservation already exists "
                                "for this reminder cycle.",
                            )
                        )
                else:
                    if _record_slack_processing_status(
                        cursor,
                        run_id=run_id,
                        item=item,
                        rule=rule,
                        scheduled_at=scheduled_at,
                        timezone_name=timezone_name,
                        cycle_id=item.get("renewal_cycle_id"),
                        status="skipped",
                        reason=ineligibility_reason,
                    ):
                        processing_records += 1
                    else:
                        duplicate_skips += 1
                    skipped_reminders.append(
                        _skipped_slack_reminder(
                            item,
                            rule,
                            ineligibility_reason,
                        )
                    )

                if not channels:
                    no_channel += 1
                    continue

                processing_records += channels.count("sms")
        else:
            for item, rule in due:
                scheduled_at = _scheduled_datetime_for(item, rule)
                startup_skipped = (
                    _reminder_status_key(item, rule) in prestartup_due_keys
                )
                skip_reason = (
                    PRE_STARTUP_REMINDER_SKIP_REASON
                    if startup_skipped
                    else paused_reason
                )
                if _record_slack_processing_status(
                    cursor,
                    run_id=run_id,
                    item=item,
                    rule=rule,
                    scheduled_at=scheduled_at,
                    timezone_name=timezone_name,
                    cycle_id=item.get("renewal_cycle_id"),
                    status="skipped",
                    reason=skip_reason,
                ):
                    processing_records += 1
                else:
                    duplicate_skips += 1
                skipped_reminders.append(
                    _skipped_slack_reminder(item, rule, skip_reason)
                )
                if (
                    _reminder_status_key(item, rule) in email_due_keys
                    or startup_skipped
                ):
                    if _record_email_processing_status(
                        cursor,
                        run_id=run_id,
                        item=item,
                        rule=rule,
                        scheduled_at=scheduled_at,
                        timezone_name=timezone_name,
                        cycle_id=item.get("renewal_cycle_id"),
                        status="skipped",
                        reason=skip_reason,
                    ):
                        processing_records += 1
                    else:
                        duplicate_skips += 1

        cursor.execute(
            """
            UPDATE scheduler_settings
            SET last_execution_at = %s
            WHERE id = 1
            """,
            (local_now_naive,),
        )
        if cursor.rowcount != 1:
            raise RuntimeError("The Slack reminder reservation was not updated.")
        cursor.execute(
            """
            UPDATE scheduler_runs
            SET
                completed_at = %s,
                status = %s,
                items_checked = %s,
                reminders_found = %s,
                notifications_processed = %s,
                succeeded = %s,
                failed = %s,
                duplicate_skips = %s,
                error_message = %s
            WHERE id = %s
            """,
            (
                local_now_naive,
                run_status,
                len(items),
                len(due),
                processing_records,
                0,
                0,
                duplicate_skips,
                paused_reason,
                run_id,
            ),
        )
        _record_activity_with_duration(
            cursor,
            admin_id,
            "Scheduler",
            "Safe Scheduler Run",
            (
                f"Completed a safe reminder processing run: {len(items)} items "
                f"checked, {len(due)} reminders found, "
                f"{processing_records} processing records "
                "created; no messages were sent."
            ),
            entity_type="scheduler_run",
            entity_id=run_id,
            scheduler_run_id=run_id,
            details={
                "items_checked": len(items),
                "reminders_found": len(due),
                "processing_records": processing_records,
                "duplicate_skips": duplicate_skips,
                "no_active_recipient": no_recipient,
                "no_enabled_channel": no_channel,
                "delivery_disabled": True,
            },
        )
        connection.commit()

        message = (
            "Safe processing completed. No Email, SMS, or Slack messages were sent."
            if run_status == "completed"
            else f"Safe processing paused. {paused_reason} No Slack messages were sent."
        )
        if skipped_reminders:
            message += "\n" + _format_reminder_explanations(skipped_reminders)

        return {
            "id": str(run_id),
            "executionType": "Manual",
            "executedAt": local_now.isoformat(),
            "totalItemsChecked": len(items),
            "remindersFound": len(due),
            "notificationsProcessed": processing_records,
            "successfulNotifications": 0,
            "failedNotifications": 0,
            "skippedDuplicates": duplicate_skips,
            "skippedReminders": skipped_reminders,
            "executionStatus": run_status.replace("_", " ").title(),
            "notificationsPaused": run_status == "paused",
            "deliveryEnabled": False,
            "message": message,
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def _skipped_slack_reminder(item, rule, reason):
    result = {
        "itemId": item["item_record_id"],
        "itemName": item["item_name"],
        "employeeName": item["employee_name"],
        "ruleName": rule["name"],
        "reason": reason,
    }
    if reason.startswith("Already sent -"):
        result["status"] = "Skipped - Already Sent"
    return result


def _safe_slack_skip_category(reason):
    lowered = str(reason or "").lower()
    if "no active recipient" in lowered:
        return "no_active_recipient"
    if "slack is disabled" in lowered:
        return "recipient_disabled"
    if "no configured slack channel" in lowered or "no valid destination" in lowered:
        return "no_valid_destination"
    if "template" in lowered and "disabled" in lowered:
        return "template_disabled"
    if "renewal cycle" in lowered:
        return "renewal_cycle_mismatch"
    if "missed" in lowered or "catch-up" in lowered or "overdue" in lowered:
        return "missed_reminder"
    if "already sent" in lowered or "already exists" in lowered:
        return "duplicate_delivery"
    if "stop all" in lowered or "reminders are disabled" in lowered:
        return "delivery_disabled"
    return "other"


def _attempt_time_utc(value, timezone_name):
    if value.tzinfo is None:
        value = value.replace(tzinfo=ZoneInfo(timezone_name))
    return value.astimezone(timezone.utc)


def _get_slack_retry_candidates(
    cursor,
    now=None,
    timezone_name="America/New_York",
):
    cursor.execute(
        f"""
        SELECT
            rl.id AS reminder_log_id,
            rl.item_record_id,
            rl.employee_id,
            rl.recipient_id,
            rl.reminder_rule_id,
            rl.renewal_cycle_id,
            rl.scheduled_date,
            rl.scheduled_time,
            rl.timezone_snapshot,
            rl.retry_count,
            rl.error_message,
            rl.recipient_snapshot,
            rl.message_snapshot,
            latest.attempted_at,
            i.renewal_cycle_id AS current_cycle_id,
            i.item_id,
            i.item_name,
            i.company_id,
            i.expiry_date,
            irs.reminder_time,
            UNIX_TIMESTAMP(i.created_at) AS created_at_timestamp,
            {_EXPIRY_SCHEDULE_CHANGED_TIMESTAMP_SQL},
            c.company_name,
            e.name AS employee_name,
            rr.name AS rule_name,
            rr.rule_code,
            rr.interval_unit,
            rr.interval_value,
            r.status AS recipient_status,
            r.slack_enabled,
            r.slack_user_id,
            r.slack_channel
        FROM reminder_log AS rl
        JOIN items AS i ON i.id = rl.item_record_id
        LEFT JOIN item_reminder_settings AS irs
            ON irs.item_record_id = i.id
        LEFT JOIN employees AS e ON e.id = rl.employee_id
        LEFT JOIN recipients AS r
            ON r.id = rl.recipient_id
            AND r.company_id = i.company_id
        LEFT JOIN companies AS c ON c.id = i.company_id
        JOIN reminder_rules AS rr ON rr.id = rl.reminder_rule_id
        JOIN (
            SELECT
                attempts.reminder_log_id,
                MAX(attempts.attempt_number) AS attempt_number
            FROM reminder_log_attempts AS attempts
            JOIN reminder_log AS candidate_log
                ON candidate_log.id = attempts.reminder_log_id
            WHERE candidate_log.channel = 'slack'
                AND candidate_log.status = 'retrying'
            GROUP BY attempts.reminder_log_id
        ) AS latest_attempt ON latest_attempt.reminder_log_id = rl.id
        JOIN reminder_log_attempts AS latest
            ON latest.reminder_log_id = latest_attempt.reminder_log_id
            AND latest.attempt_number = latest_attempt.attempt_number
        WHERE rl.channel = 'slack'
            AND rl.status = 'retrying'
            AND rl.retry_count < %s
            AND rr.rule_code IN (
                '6_MONTHS', '5_MONTHS', '4_MONTHS', '3_MONTHS',
                '2_MONTHS', '1_MONTH', 'DAILY', 'EXPIRY_DAY'
            )
            AND latest.status = 'failed'
            AND NOT EXISTS (
                SELECT 1
                FROM reminder_log_attempts AS successful_attempt
                WHERE successful_attempt.reminder_log_id = rl.id
                    AND successful_attempt.status IN ('sent', 'delivered')
            )
        ORDER BY latest.attempted_at, rl.id
        LIMIT %s
        FOR UPDATE
        """,
        (SLACK_MAX_ATTEMPTS, MAX_AUTOMATIC_REMINDER_BATCH_SIZE),
    )
    candidates = cursor.fetchall()
    for candidate in candidates:
        candidate["item_expired"] = _is_item_expired(
            candidate,
            _scheduler_now_utc(now, timezone_name),
            timezone_name,
        )
        candidate["next_retry_at"] = (
            candidate["attempted_at"] + SLACK_RETRY_DELAY
        )
    return candidates


def _is_retry_due(candidate, now_utc):
    retry_at = candidate.get("next_retry_at")
    if retry_at is None:
        return False
    return _attempt_time_utc(
        retry_at,
        candidate["timezone_snapshot"],
    ) <= now_utc


def _retry_scheduled_datetime(candidate):
    return datetime.combine(
        candidate["scheduled_date"],
        _as_time(candidate["scheduled_time"]),
    )


def _mark_retry_skipped(cursor, candidate, reason):
    cursor.execute(
        """
        UPDATE reminder_log
        SET status = 'skipped',
            error_message = %s
        WHERE id = %s
            AND status = 'retrying'
        """,
        (reason, candidate["reminder_log_id"]),
    )
    return cursor.rowcount == 1


def _mark_pending_reminder_skipped(cursor, reminder, reason, channel):
    cursor.execute(
        """
        UPDATE reminder_log_attempts
        SET status = 'skipped',
            error_message = %s
        WHERE id = %s
            AND status = 'pending'
        """,
        (reason, reminder["attempt_id"]),
    )
    if cursor.rowcount != 1:
        raise RuntimeError(
            f"The pending {channel} attempt was not reconciled."
        )
    cursor.execute(
        """
        UPDATE reminder_log
        SET status = 'skipped',
            error_message = %s
        WHERE id = %s
            AND status = 'pending'
        """,
        (reason, reminder["reminder_log_id"]),
    )
    if cursor.rowcount != 1:
        raise RuntimeError(
            f"The pending {channel} reminder was not reconciled."
        )


def _reserve_slack_reminder(
    cursor,
    *,
    run_id,
    item,
    rule,
    scheduled_at,
    timezone_name,
    cycle_id,
    message,
    reserved_at,
    startup_at=None,
):
    if _is_scheduled_before_startup(
        scheduled_at,
        startup_at,
        timezone_name,
    ):
        _record_slack_processing_status(
            cursor,
            run_id=run_id,
            item=item,
            rule=rule,
            scheduled_at=scheduled_at,
            timezone_name=timezone_name,
            cycle_id=cycle_id,
            status="skipped",
            reason=PRE_STARTUP_REMINDER_SKIP_REASON,
        )
        return None, PRE_STARTUP_REMINDER_SKIP_REASON
    if _is_scheduled_before_item_schedule_established(
        item,
        scheduled_at,
        timezone_name,
    ):
        return None, PRE_CREATION_REMINDER_SKIP_REASON
    if (
        _is_item_expired(item, reserved_at, timezone_name)
        and not _is_expiry_occurrence_within_delivery_grace(
            item,
            rule,
            scheduled_at,
            reserved_at,
            timezone_name,
        )
    ):
        return None, "Reminder cancelled because the item expired before reservation."
    scheduled_condition = "AND rl.scheduled_date = %s"
    params = [item["item_record_id"], rule["id"], cycle_id]
    params.append(scheduled_at.date())
    cursor.execute(
        f"""
        SELECT
            rl.id,
            rl.status,
            rl.error_message,
            rl.retry_count,
            (
                SELECT COUNT(*)
                FROM reminder_log_attempts AS attempts
                WHERE attempts.reminder_log_id = rl.id
            ) AS attempt_count
        FROM reminder_log AS rl
        WHERE rl.item_record_id = %s
            AND rl.reminder_rule_id = %s
            AND rl.renewal_cycle_id <=> %s
            AND rl.channel = 'slack'
            {scheduled_condition}
        FOR UPDATE
        """,
        tuple(params),
    )
    existing = cursor.fetchone()
    if existing is not None and not (
        existing["status"] in {"scheduled", "skipped"}
        and not int(existing["attempt_count"] or 0)
        and not _is_terminal_skipped_reminder(existing)
    ):
        reason = (
            "Already sent - Slack reminder has already been sent for this "
            "reminder cycle."
            if existing["status"] in {"sent", "delivered"}
            else "A delivery attempt or reservation already exists for this reminder cycle."
        )
        return None, reason

    if existing is None:
        cursor.execute(
            """
            INSERT INTO reminder_log (
                scheduler_run_id,
                item_record_id,
                employee_id,
                recipient_id,
                reminder_rule_id,
                channel,
                renewal_cycle_id,
                scheduled_date,
                scheduled_time,
                timezone_snapshot,
                status,
                retry_count,
                error_message,
                recipient_snapshot,
                message_snapshot
            )
            VALUES (%s, %s, %s, %s, %s, 'slack', %s, %s, %s, %s,
                    'pending', 0, NULL, %s, %s)
            """,
            (
                run_id,
                item["item_record_id"],
                item.get("employee_id"),
                item.get("slack_recipient_id"),
                rule["id"],
                cycle_id,
                scheduled_at.date(),
                scheduled_at.time(),
                timezone_name,
                item.get("slack_channel"),
                message,
            ),
        )
        reminder_log_id = cursor.lastrowid
        attempt_number = 1
    else:
        reminder_log_id = existing["id"]
        attempt_number = int(existing["retry_count"] or 0) + 1
        cursor.execute(
            """
            UPDATE reminder_log
            SET scheduler_run_id = %s,
                employee_id = %s,
                recipient_id = %s,
                scheduled_date = %s,
                scheduled_time = %s,
                timezone_snapshot = %s,
                status = 'pending',
                retry_count = %s,
                error_message = NULL,
                recipient_snapshot = %s,
                message_snapshot = %s
            WHERE id = %s
                AND status IN ('scheduled', 'skipped')
            """,
            (
                run_id,
                item.get("employee_id"),
                item.get("slack_recipient_id"),
                scheduled_at.date(),
                scheduled_at.time(),
                timezone_name,
                attempt_number - 1,
                item.get("slack_channel"),
                message,
                reminder_log_id,
            ),
        )
        if cursor.rowcount != 1:
            return None, "The scheduled reminder was reserved by another run."

    cursor.execute(
        """
        INSERT INTO reminder_log_attempts (
            reminder_log_id,
            attempt_number,
            attempted_at,
            status
        )
        VALUES (%s, %s, %s, 'pending')
        """,
        (reminder_log_id, attempt_number, reserved_at),
    )
    return {
        "reminder_log_id": reminder_log_id,
        "attempt_number": attempt_number,
        "reserved_at": reserved_at,
    }, None


def _reserve_slack_retry(
    cursor,
    candidate,
    run_id,
    reserved_at,
    default_channel=None,
    current_utc=None,
    timezone_name=None,
    startup_at=None,
):
    expiry_timezone = timezone_name or candidate.get(
        "timezone_snapshot",
        "America/New_York",
    )
    rule = {
        "id": candidate.get("reminder_rule_id", candidate.get("rule_id")),
        "name": candidate.get("rule_name"),
        "interval_unit": candidate.get("interval_unit"),
        "interval_value": candidate.get("interval_value"),
        "rule_code": candidate.get("rule_code"),
    }
    if _is_retry_occurrence_stale(candidate, rule, expiry_timezone):
        _mark_retry_skipped(
            cursor,
            candidate,
            "Retry cancelled because the reminder schedule changed.",
        )
        return None, "Retry cancelled because the reminder schedule changed."
    if startup_at is not None and _is_scheduled_before_startup(
        _retry_scheduled_datetime(candidate),
        startup_at,
        candidate.get("timezone_snapshot", expiry_timezone),
    ):
        _mark_retry_skipped(
            cursor,
            candidate,
            PRE_STARTUP_REMINDER_SKIP_REASON,
        )
        return None, PRE_STARTUP_REMINDER_SKIP_REASON
    if (
        candidate.get("created_at_timestamp") is not None
        and _is_scheduled_before_item_schedule_established(
            candidate,
            _retry_scheduled_datetime(candidate),
            candidate.get("timezone_snapshot", expiry_timezone),
        )
    ):
        _mark_retry_skipped(
            cursor,
            candidate,
            PRE_CREATION_REMINDER_SKIP_REASON,
        )
        return None, PRE_CREATION_REMINDER_SKIP_REASON
    expiry_now = current_utc if current_utc is not None else reserved_at
    if candidate.get("expiry_date") is not None and _is_item_expired(
        candidate,
        expiry_now,
        expiry_timezone,
    ):
        cursor.execute(
            """
            UPDATE reminder_log
            SET status = 'failed',
                error_message = %s
            WHERE id = %s AND status = 'retrying'
            """,
            (
                "Retry cancelled because the item expired before reservation.",
                candidate["reminder_log_id"],
            ),
        )
        return None, "Retry cancelled because the item expired before reservation."
    attempt_number = int(candidate["retry_count"]) + 1
    effective_destination = _slack_destination(
        candidate.get("slack_channel"),
        candidate.get("slack_user_id"),
        default_channel,
    )
    cursor.execute(
        """
        UPDATE reminder_log
        SET status = 'pending',
            scheduler_run_id = %s,
            recipient_snapshot = %s
        WHERE id = %s
            AND status = 'retrying'
            AND retry_count = %s
        """,
        (
            run_id,
            effective_destination,
            candidate["reminder_log_id"],
            candidate["retry_count"],
        ),
    )
    if cursor.rowcount != 1:
        return None, "The retry was reserved by another scheduler run."
    cursor.execute(
        """
        INSERT INTO reminder_log_attempts (
            reminder_log_id,
            attempt_number,
            attempted_at,
            status
        )
        VALUES (%s, %s, %s, 'pending')
        """,
        (candidate["reminder_log_id"], attempt_number, reserved_at),
    )
    return {
        "reminder_log_id": candidate["reminder_log_id"],
        "attempt_number": attempt_number,
        "reserved_at": reserved_at,
    }, None


def _recover_stale_pending_reminders(
    cursor,
    now_utc,
    *,
    startup_at=None,
):
    cursor.execute(
        f"""
        SELECT
            rl.id AS reminder_log_id,
            rl.reminder_rule_id,
            rl.scheduler_run_id,
            rl.retry_count,
            rl.timezone_snapshot,
            rl.scheduled_date,
            rl.scheduled_time,
            latest.id AS attempt_id,
            latest.attempt_number,
            latest.attempted_at,
            sr.timezone_snapshot AS run_timezone_snapshot
        FROM reminder_log AS rl
        JOIN scheduler_runs AS sr
            ON sr.id = rl.scheduler_run_id
            AND sr.run_type = 'automatic'
            AND sr.status = 'running'
        JOIN (
            SELECT
                attempts.reminder_log_id,
                MAX(attempts.attempt_number) AS attempt_number
            FROM reminder_log_attempts AS attempts
            JOIN reminder_log AS candidate_log
                ON candidate_log.id = attempts.reminder_log_id
            JOIN scheduler_runs AS candidate_run
                ON candidate_run.id = candidate_log.scheduler_run_id
                AND candidate_run.run_type = 'automatic'
                AND candidate_run.status = 'running'
            WHERE candidate_log.channel = 'slack'
                AND candidate_log.status = 'pending'
            GROUP BY attempts.reminder_log_id
        ) AS latest_attempt ON latest_attempt.reminder_log_id = rl.id
        JOIN reminder_log_attempts AS latest
            ON latest.reminder_log_id = latest_attempt.reminder_log_id
            AND latest.attempt_number = latest_attempt.attempt_number
        WHERE rl.channel = 'slack'
            AND rl.status = 'pending'
            AND latest.status = 'pending'
        ORDER BY latest.attempted_at, rl.id
        LIMIT %s
        FOR UPDATE
        """,
        (MAX_AUTOMATIC_REMINDER_BATCH_SIZE,),
    )
    stale_reminders = cursor.fetchall()
    recovered_by_run = {}

    for reminder in stale_reminders:
        reserved_at_utc = _attempt_time_utc(
            reminder["attempted_at"],
            reminder["timezone_snapshot"],
        )
        if startup_at is not None and _is_scheduled_before_startup(
            datetime.combine(
                reminder["scheduled_date"],
                _as_time(reminder["scheduled_time"]),
            ),
            startup_at,
            reminder["timezone_snapshot"],
        ):
            cursor.execute(
                """
                UPDATE reminder_log_attempts
                SET status = 'failed',
                    error_message = %s
                WHERE id = %s
                    AND status = 'pending'
                """,
                (PRE_STARTUP_REMINDER_SKIP_REASON, reminder["attempt_id"]),
            )
            if cursor.rowcount != 1:
                raise RuntimeError(
                    "The pre-startup Slack attempt was not reconciled."
                )
            cursor.execute(
                """
                UPDATE reminder_log
                SET status = 'skipped',
                    error_message = %s
                WHERE id = %s
                    AND status = 'pending'
                """,
                (
                    PRE_STARTUP_REMINDER_SKIP_REASON,
                    reminder["reminder_log_id"],
                ),
            )
            if cursor.rowcount != 1:
                raise RuntimeError(
                    "The pre-startup Slack reminder was not reconciled."
                )
            run_recovery = recovered_by_run.setdefault(
                reminder["scheduler_run_id"],
                {
                    "count": 0,
                    "failed": 0,
                    "timezone_snapshot": reminder["run_timezone_snapshot"],
                },
            )
            run_recovery["count"] += 1
            run_recovery["skip_reason"] = PRE_STARTUP_REMINDER_SKIP_REASON
            continue
        if now_utc - reserved_at_utc < SLACK_PENDING_STALE_AFTER:
            continue

        cursor.execute(
            """
            UPDATE reminder_log_attempts
            SET status = 'failed',
                error_message = %s
            WHERE id = %s
                AND status = 'pending'
            """,
            (SLACK_PENDING_OUTCOME_UNKNOWN, reminder["attempt_id"]),
        )
        if cursor.rowcount != 1:
            raise RuntimeError("The stale Slack attempt was not reconciled.")
        cursor.execute(
            """
            UPDATE reminder_log
            SET status = 'failed',
                retry_count = GREATEST(retry_count, %s),
                error_message = %s
            WHERE id = %s
                AND status = 'pending'
            """,
            (
                reminder["attempt_number"],
                SLACK_PENDING_OUTCOME_UNKNOWN,
                reminder["reminder_log_id"],
            ),
        )
        if cursor.rowcount != 1:
            raise RuntimeError("The stale reminder log was not reconciled.")

        run_recovery = recovered_by_run.setdefault(
            reminder["scheduler_run_id"],
            {
                "count": 0,
                "failed": 0,
                "timezone_snapshot": reminder["run_timezone_snapshot"],
            },
        )
        run_recovery["count"] += 1
        run_recovery["failed"] += 1

    for scheduler_run_id, recovery in recovered_by_run.items():
        completed_at = now_utc.astimezone(
            ZoneInfo(recovery["timezone_snapshot"])
        ).replace(tzinfo=None)
        cursor.execute(
            """
            UPDATE scheduler_runs
            SET completed_at = %s,
                status = %s,
                notifications_processed = notifications_processed + %s,
                failed = failed + %s,
                error_message = COALESCE(error_message, %s)
            WHERE id = %s
                AND run_type = 'automatic'
                AND status = 'running'
            """,
            (
                completed_at,
                "failed" if recovery["failed"] else "completed",
                recovery["count"],
                recovery["failed"],
                (
                    SLACK_PENDING_OUTCOME_UNKNOWN
                    if recovery["failed"]
                    else recovery.get("skip_reason")
                    or PRE_STARTUP_REMINDER_SKIP_REASON
                ),
                scheduler_run_id,
            ),
        )
        if cursor.rowcount != 1:
            raise RuntimeError("The abandoned Slack scheduler run was not reconciled.")

    return {
        "count": sum(recovery["count"] for recovery in recovered_by_run.values()),
        "failed": sum(recovery["failed"] for recovery in recovered_by_run.values()),
    }


def _retry_error_message(error):
    code = str((error or {}).get("code") or "slack_delivery_failed")
    detail = str((error or {}).get("detail") or "Slack rejected the message.")
    return detail, code


def _is_retryable_slack_error(error):
    code = _retry_error_message(error)[1].lower()
    return code in {
        "internal_error",
        "network_error",
        "ratelimited",
        "request_timeout",
        "service_unavailable",
        "timeout",
    }


def _record_slack_attempt(
    cursor,
    *,
    admin_id,
    run_id,
    reservation,
    delivery,
    attempted_at,
    completed_at,
):
    item = reservation["item"]
    rule = reservation["rule"]
    attempt_number = reservation["attempt_number"]
    success = bool(delivery["success"])
    skipped_for_eligibility = (delivery.get("error") or {}).get("code") in {
        "scheduled_before_creation",
        "scheduled_before_startup",
        "item_configuration_changed",
    }
    retryable = (
        not success
        and not skipped_for_eligibility
        and attempt_number < SLACK_MAX_ATTEMPTS
        and _is_retryable_slack_error(delivery.get("error"))
    )
    status = (
        "sent"
        if success
        else "skipped"
        if skipped_for_eligibility
        else "retrying"
        if retryable
        else "failed"
    )
    error_message = (
        None
        if success
        else _retry_error_message(delivery.get("error"))[0]
    )
    cursor.execute(
        """
        UPDATE reminder_log_attempts
        SET attempted_at = %s,
            status = %s,
            error_message = %s,
            provider_message_id = %s
        WHERE reminder_log_id = %s
            AND attempt_number = %s
            AND status = 'pending'
        """,
        (
            attempted_at,
            "sent"
            if success
            else "skipped"
            if skipped_for_eligibility
            else "failed",
            error_message,
            delivery.get("provider_message_id") if success else None,
            reservation["reminder_log_id"],
            attempt_number,
        ),
    )
    if cursor.rowcount != 1:
        raise RuntimeError("The pending Slack attempt was not updated.")
    cursor.execute(
        """
        UPDATE reminder_log
        SET status = %s,
            sent_at = %s,
            delivered_at = %s,
            retry_count = %s,
            error_message = %s,
            recipient_snapshot = %s,
            message_snapshot = %s
        WHERE id = %s
            AND status = 'pending'
        """,
        (
            status,
            completed_at if success else None,
            completed_at if success else None,
            attempt_number,
            error_message,
            delivery.get("channel"),
            reservation["message"],
            reservation["reminder_log_id"],
        ),
    )
    if cursor.rowcount != 1:
        raise RuntimeError("The pending Slack reminder was not updated.")

    attempt_status = (
        "sent" if success else "skipped" if skipped_for_eligibility else "failed"
    )
    _record_activity_with_duration(
        cursor,
        admin_id,
        "Notifications",
        "Slack Reminder Attempt",
        (
            f"Slack reminder attempt {attempt_number} for {item['item_name']} "
            f"was {attempt_status}."
            + (
                f" Employee: {item['employee_name']}."
                if item.get("employee_name")
                else ""
            )
        ),
        entity_type="reminder",
        entity_id=reservation["reminder_log_id"],
        employee_id=item.get("employee_id"),
        item_record_id=item["item_record_id"],
        scheduler_run_id=run_id,
        details={
            "channel": delivery.get("channel") or "slack",
            "attempt_number": attempt_number,
            "delivery_result": attempt_status,
            "failure_reason": error_message,
            "provider_message_id": delivery.get("provider_message_id"),
            "renewal_cycle_id": item.get("renewal_cycle_id"),
            "employee_name": item.get("employee_name"),
            "item_name": item["item_name"],
            "reminder_rule": rule["name"],
            "error_code": (
                None
                if delivery["success"]
                else _retry_error_message(delivery.get("error"))[1]
            ),
        },
    )
    return status, error_message, retryable


def run_slack_scheduler(
    admin_id,
    now=None,
    *,
    run_type="manual",
    include_new_due=True,
    include_retries=True,
    item_offset=0,
    item_batch_size=None,
    startup_at=None,
):
    if run_type not in {"manual", "automatic"}:
        raise ValueError("run_type must be 'manual' or 'automatic'.")
    slack_config = get_slack_configuration()
    slack_delivery_enabled = slack_config.enabled
    if not slack_delivery_enabled:
        if run_type == "automatic":
            return None
        raise SlackDeliveryDisabledError(
            "Slack reminder delivery is disabled. Set SLACK_ENABLED=True to enable it."
        )

    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT enabled, stop_all_messages, execution_time
            FROM scheduler_settings
            WHERE id = 1
            FOR UPDATE
            """
        )
        settings = cursor.fetchone()
        if settings is None:
            raise SchedulerRecordNotFoundError
        cursor.execute(
            """
            SELECT timezone, reminders_enabled
            FROM application_settings
            WHERE id = 1
            """
        )
        app_settings = cursor.fetchone()
        if app_settings is None:
            raise SchedulerRecordNotFoundError

        timezone_name = app_settings["timezone"]
        zone = ZoneInfo(timezone_name)
        current = now or datetime.now(zone)
        if current.tzinfo is None:
            current = current.replace(tzinfo=zone)
        local_now = current.astimezone(zone)
        local_now_naive = local_now.replace(tzinfo=None)
        now_utc = local_now.astimezone(timezone.utc)
        due_loading_started = monotonic()
        items, _, templates, due = _get_due_reminders(
            cursor,
            local_now_naive,
            timezone_name,
            execution_time=settings.get("execution_time"),
            include_email_recipients=False,
            item_offset=item_offset,
            item_batch_size=item_batch_size,
        )
        due = [
            (item, rule)
            for item, rule in due
            if item.get("item_slack_enabled", True)
        ]
        _log_stage_duration("Slack due loading", due_loading_started)
        filtering_started = monotonic()
        due = _apply_configured_execution_time(
            due,
            timezone_name,
            settings.get("execution_time"),
        )
        due = _filter_due_before_item_schedule_established(
            due,
            timezone_name,
        )
        prestartup_due = [
            (item, rule)
            for item, rule in due
            if _is_scheduled_before_startup(
                _scheduled_datetime_for(item, rule),
                startup_at,
                timezone_name,
            )
        ]
        prestartup_keys = {
            _reminder_status_key(item, rule)
            for item, rule in prestartup_due
        }
        due = [
            (item, rule)
            for item, rule in due
            if _reminder_status_key(item, rule) not in prestartup_keys
        ]
        missed_due = []
        existing_cycles = {}
        slack_catch_up_window_minutes = None
        slack_recovery_window_minutes = None
        recovery_reminder_keys = set()

        if run_type == "automatic":
            if (
                not settings["enabled"]
                or settings["stop_all_messages"]
                or not app_settings["reminders_enabled"]
            ):
                connection.rollback()
                return None
            existing_cycles = _get_existing_slack_reminder_statuses(
                cursor,
                due + prestartup_due,
            )
            slack_catch_up_window_minutes = _slack_catch_up_window_minutes()
            recovery_window = timedelta(minutes=slack_catch_up_window_minutes)
            slack_recovery_window_minutes = int(
                recovery_window.total_seconds() // 60
            )
            due, missed_due = _partition_automatic_due_reminders(
                due,
                local_now_naive,
                existing_cycles,
                timezone_name,
                recovery_window,
            )
            recovery_reminder_keys = _recovery_reminder_keys(
                due,
                local_now,
                timezone_name,
                timedelta(minutes=RECOVERY_NOTIFICATION_THRESHOLD_MINUTES),
            )
            if not include_new_due:
                due = []
                prestartup_due = []
                recovery_reminder_keys = set()

        pending_recovery = (
            _recover_stale_pending_reminders(
                cursor,
                now_utc,
                startup_at=startup_at,
            )
            if run_type == "automatic"
            else {"count": 0, "failed": 0}
        )
        recovered_pending = pending_recovery["count"]
        recovered_pending_failed = pending_recovery["failed"]
        skipped_reminders = []
        retry_candidates = (
            _get_slack_retry_candidates(cursor, local_now, timezone_name)
            if include_retries and slack_delivery_enabled
            else []
        )
        startup_retry_candidates = []
        startup_retry_ids = set()
        for candidate in retry_candidates:
            candidate_timezone = candidate.get(
                "timezone_snapshot",
                timezone_name,
            )
            if startup_at is not None and _is_scheduled_before_startup(
                _retry_scheduled_datetime(candidate),
                startup_at,
                candidate_timezone,
            ):
                if _mark_retry_skipped(
                    cursor,
                    candidate,
                    PRE_STARTUP_REMINDER_SKIP_REASON,
                ):
                    startup_retry_candidates.append(candidate)
                    startup_retry_ids.add(candidate["reminder_log_id"])
        due_retries = [
            candidate
            for candidate in retry_candidates
            if candidate["reminder_log_id"] not in startup_retry_ids
            if (
                candidate["current_cycle_id"] != candidate["renewal_cycle_id"]
                or candidate.get("item_expired", False)
                or _is_retry_due(candidate, now_utc)
            )
        ]
        reminders_due_found = (
            len(due)
            + len(missed_due)
            + len(prestartup_due)
        )
        reminders_found = (
            reminders_due_found
            + len(due_retries)
            + len(startup_retry_candidates)
        )
        slack_template = templates.get("slack", {})
        ineligible_due = []
        for item, rule in due:
            reason = _slack_ineligibility_reason(
                item,
                slack_template,
                slack_config.default_channel,
            )
            if reason:
                ineligible_due.append((item, rule, reason))

        missed_candidates = [
            (
                item,
                rule,
                _slack_overdue_skip_reason(
                    slack_recovery_window_minutes
                ),
            )
            for item, rule in missed_due
        ]
        skip_candidates = [
            (item, rule, PRE_STARTUP_REMINDER_SKIP_REASON)
            for item, rule in prestartup_due
        ] + missed_candidates + ineligible_due
        _log_stage_duration(
            "Slack reminder filtering",
            filtering_started,
        )

        if (
            run_type == "automatic"
            and not any(
                _slack_ineligibility_reason(
                    item,
                    slack_template,
                    slack_config.default_channel,
                )
                is None
                for item, rule in due
            )
            and not due_retries
            and not recovered_pending
            and not startup_retry_candidates
        ):
            if not skip_candidates:
                connection.rollback()
                if item_batch_size is not None:
                    return _empty_automatic_batch_result(
                        "Slack",
                        items,
                        item_offset,
                        item_batch_size,
                    )
                return None

            needs_skip_records = any(
                (
                    existing_cycles.get(_reminder_status_key(item, rule)) is None
                    or existing_cycles[
                        _reminder_status_key(item, rule)
                    ].get("status") != "skipped"
                )
                for item, rule, _ in skip_candidates
            )
            if not needs_skip_records:
                skipped_reminders = [
                    _skipped_slack_reminder(item, rule, reason)
                    for item, rule, reason in skip_candidates
                ]
                connection.rollback()
                return {
                    "id": None,
                    "executionType": "Automatic Slack Delivery",
                    "executedAt": local_now.isoformat(),
                    "timezone": timezone_name,
                    "totalItemsChecked": len(items),
                    "remindersFound": reminders_due_found,
                    "eligibleReminders": 0,
                    "notificationsProcessed": 0,
                    "successfulNotifications": 0,
                    "failedNotifications": 0,
                    "recoveredPending": 0,
                    "recoveryCandidates": len(recovery_reminder_keys),
                    "recoveredNotifications": 0,
                    "retryScheduled": 0,
                    "skippedDuplicates": 0,
                    "skippedReminders": skipped_reminders,
                    "executionStatus": "Completed",
                    "notificationsPaused": False,
                    "deliveryEnabled": True,
                    "message": (
                        "No Slack messages were sent. "
                        f"{len(skipped_reminders)} reminders were not eligible "
                        "for processing."
                    ),
                    **_scheduler_batch_progress(
                        items,
                        item_offset,
                        item_batch_size,
                    ),
                }

        run_status = "completed"
        paused_reason = None
        if settings["stop_all_messages"]:
            run_status = "paused"
            paused_reason = "Stop All Messages is enabled."
        elif not app_settings["reminders_enabled"]:
            run_status = "paused"
            paused_reason = "Reminders are disabled in application settings."

        cursor.execute(
            """
            INSERT INTO scheduler_runs (
                run_type, started_at, timezone_snapshot, status,
                triggered_by_admin_id, items_checked, reminders_found
            )
            VALUES (%s, %s, %s, 'running', %s, %s, %s)
            """,
            (
                run_type,
                local_now_naive,
                timezone_name,
                admin_id,
                len(items),
                reminders_due_found,
            ),
        )
        run_id = cursor.lastrowid

        eligible_reminders = 0
        duplicate_skips = 0
        slack_succeeded = 0
        slack_failed = recovered_pending_failed
        retry_scheduled = 0
        recovered_notifications = 0
        reservations = []
        reservation_started = monotonic()

        for item, rule in prestartup_due:
            if _is_terminal_skipped_occurrence(
                existing_cycles,
                item,
                rule,
            ):
                continue
            _record_slack_processing_status(
                cursor,
                run_id=run_id,
                item=item,
                rule=rule,
                scheduled_at=_scheduled_datetime_for(item, rule),
                timezone_name=timezone_name,
                cycle_id=item.get("renewal_cycle_id"),
                status="skipped",
                reason=PRE_STARTUP_REMINDER_SKIP_REASON,
            )
            skipped_reminders.append(
                _skipped_slack_reminder(
                    item,
                    rule,
                    PRE_STARTUP_REMINDER_SKIP_REASON,
                )
            )

        for item, rule in missed_due:
            if _is_terminal_skipped_occurrence(
                existing_cycles,
                item,
                rule,
            ):
                continue
            reason = _slack_overdue_skip_reason(
                slack_recovery_window_minutes
                if slack_recovery_window_minutes is not None
                else DEFAULT_SLACK_CATCH_UP_WINDOW_MINUTES
            )
            scheduled_at = _scheduled_datetime_for(item, rule)
            _record_slack_processing_status(
                cursor,
                run_id=run_id,
                item=item,
                rule=rule,
                scheduled_at=scheduled_at,
                timezone_name=timezone_name,
                cycle_id=item.get("renewal_cycle_id"),
                status="skipped",
                reason=reason,
            )
            skipped_reminders.append(
                _skipped_slack_reminder(item, rule, reason)
            )

        for candidate in startup_retry_candidates:
            skipped_reminders.append(
                _skipped_slack_reminder(
                    {
                        "item_record_id": candidate["item_record_id"],
                        "item_name": candidate["item_name"],
                        "employee_name": candidate.get("employee_name"),
                    },
                    {"name": candidate["rule_name"]},
                    PRE_STARTUP_REMINDER_SKIP_REASON,
                )
            )

        if run_status == "paused":
            for item, rule in due:
                scheduled_at = _scheduled_datetime_for(item, rule)
                _record_slack_processing_status(
                    cursor,
                    run_id=run_id,
                    item=item,
                    rule=rule,
                    scheduled_at=scheduled_at,
                    timezone_name=timezone_name,
                    cycle_id=item.get("renewal_cycle_id"),
                    status="skipped",
                    reason=paused_reason,
                )
                skipped_reminders.append(
                    _skipped_slack_reminder(item, rule, paused_reason)
                )
            skipped_reminders.extend(
                _skipped_slack_reminder(
                    {
                        "item_record_id": candidate["item_record_id"],
                        "item_name": candidate["item_name"],
                        "employee_name": candidate["employee_name"],
                    },
                    {"name": candidate["rule_name"]},
                    paused_reason,
                )
                for candidate in due_retries
            )
        else:
            for item, rule in due:
                if (
                    run_type == "automatic"
                    and len(reservations) >= MAX_AUTOMATIC_REMINDER_BATCH_SIZE
                ):
                    break
                reason = _slack_ineligibility_reason(
                    item,
                    slack_template,
                    slack_config.default_channel,
                )

                if reason:
                    scheduled_at = _scheduled_datetime_for(item, rule)
                    _record_slack_processing_status(
                        cursor,
                        run_id=run_id,
                        item=item,
                        rule=rule,
                        scheduled_at=scheduled_at,
                        timezone_name=timezone_name,
                        cycle_id=item.get("renewal_cycle_id"),
                        status="skipped",
                        reason=reason,
                    )
                    skipped_reminders.append(
                        _skipped_slack_reminder(item, rule, reason)
                    )
                    continue

                scheduled_at = _scheduled_datetime_for(item, rule)
                slack_destination = _slack_destination(
                    item["slack_channel"],
                    item.get("slack_user_id"),
                    slack_config.default_channel,
                )
                eligible_reminders += 1
                slack_item = {
                    **item,
                    "employee_id": item["slack_employee_id"],
                    "employee_name": item["slack_employee_name"],
                    "slack_channel": slack_destination,
                }
                interval_text = _reminder_interval_text(
                    item,
                    rule,
                    scheduled_at,
                    timezone_name,
                )
                message = render_template(
                    slack_template["body"],
                    {**slack_item, "rule_name": interval_text},
                    source_timezone=timezone_name,
                )
                if _is_item_expired(
                    slack_item,
                    _scheduler_now_utc(now, timezone_name),
                    timezone_name,
                ) and not _is_expiry_occurrence_within_delivery_grace(
                    slack_item,
                    rule,
                    scheduled_at,
                    _scheduler_now_utc(now, timezone_name),
                    timezone_name,
                ):
                    skipped_reminders.append(
                        _skipped_slack_reminder(
                            item,
                            rule,
                            "Reminder cancelled because the item expired before reservation.",
                        )
                    )
                    continue
                reservation, skip_reason = _reserve_slack_reminder(
                    cursor,
                    run_id=run_id,
                    item=slack_item,
                    rule=rule,
                    scheduled_at=scheduled_at,
                    timezone_name=timezone_name,
                    cycle_id=item["renewal_cycle_id"],
                    message=message,
                    reserved_at=_scheduler_now_utc(
                        now,
                        timezone_name,
                    ).astimezone(zone).replace(tzinfo=None),
                    startup_at=startup_at,
                )
                if skip_reason:
                    duplicate_skips += 1
                    skipped_reminders.append(
                        _skipped_slack_reminder(item, rule, skip_reason)
                    )
                    continue

                reservations.append({
                    **reservation,
                    "scheduled_at": scheduled_at,
                    "item": slack_item,
                    "rule": rule,
                    "message": message,
                    "timezone_name": timezone_name,
                    "startup_at": startup_at,
                    "recipient": {
                        "status": item["slack_recipient_status"],
                        "slack_enabled": bool(item["slack_recipient_enabled"]),
                        "slack_channel": slack_destination,
                    },
                })

            for candidate in due_retries:
                if (
                    run_type == "automatic"
                    and len(reservations) >= MAX_AUTOMATIC_REMINDER_BATCH_SIZE
                ):
                    break
                item = {
                    "item_record_id": candidate["item_record_id"],
                    "item_id": candidate["item_id"],
                    "item_name": candidate["item_name"],
                    "expiry_date": candidate["expiry_date"],
                    "created_at_timestamp": candidate.get(
                        "created_at_timestamp"
                    ),
                    "employee_id": candidate["employee_id"],
                    "employee_name": candidate.get("employee_name"),
                    "slack_recipient_id": candidate["recipient_id"],
                    "renewal_cycle_id": candidate["renewal_cycle_id"],
                }
                rule = {
                    "id": candidate.get("reminder_rule_id", candidate.get("rule_id")),
                    "name": candidate["rule_name"],
                    "rule_code": candidate.get("rule_code"),
                    "interval_unit": candidate.get("interval_unit"),
                    "interval_value": candidate.get("interval_value"),
                }
                if _is_retry_occurrence_stale(
                    candidate,
                    rule,
                    candidate.get("timezone_snapshot", timezone_name),
                ):
                    reason = "Retry cancelled because the reminder schedule changed."
                    _mark_email_retry_failed(cursor, candidate, reason)
                    skipped_reminders.append({
                        "itemId": item["item_record_id"],
                        "itemName": item["item_name"],
                        "ruleName": rule["name"],
                        "reason": reason,
                    })
                    continue
                if _is_retry_occurrence_stale(
                    candidate,
                    rule,
                    candidate.get("timezone_snapshot", timezone_name),
                ):
                    reason = "Retry cancelled because the reminder schedule changed."
                    _mark_retry_skipped(cursor, candidate, reason)
                    skipped_reminders.append(
                        _skipped_slack_reminder(item, rule, reason)
                    )
                    continue
                if _is_scheduled_before_item_schedule_established(
                    candidate,
                    _retry_scheduled_datetime(candidate),
                    candidate.get("timezone_snapshot", timezone_name),
                ):
                    reason = PRE_CREATION_REMINDER_SKIP_REASON
                    _mark_retry_skipped(cursor, candidate, reason)
                    skipped_reminders.append(
                        _skipped_slack_reminder(item, rule, reason)
                    )
                    continue
                if _is_item_expired(candidate, local_now, timezone_name):
                    reason = "Retry cancelled because the item has expired."
                    cursor.execute(
                        """
                        UPDATE reminder_log
                        SET status = 'failed',
                            error_message = %s
                        WHERE id = %s AND status = 'retrying'
                        """,
                        (reason, candidate["reminder_log_id"]),
                    )
                    skipped_reminders.append(
                        _skipped_slack_reminder(item, rule, reason)
                    )
                    continue
                elif candidate["current_cycle_id"] != candidate["renewal_cycle_id"]:
                    reason = "Retry cancelled because the item renewal cycle changed."
                    cursor.execute(
                        """
                        UPDATE reminder_log
                        SET status = 'failed',
                            error_message = %s
                        WHERE id = %s AND status = 'retrying'
                        """,
                        (reason, candidate["reminder_log_id"]),
                    )
                    _record_activity_with_duration(
                        cursor,
                        admin_id,
                        "Notifications",
                        "Slack Retry Cancelled",
                        reason,
                        entity_type="reminder",
                        entity_id=candidate["reminder_log_id"],
                        employee_id=item["employee_id"],
                        item_record_id=item["item_record_id"],
                        scheduler_run_id=run_id,
                        details={
                            "channel": "slack",
                            "delivery_result": "failed",
                            "failure_reason": reason,
                            "renewal_cycle_id": candidate["renewal_cycle_id"],
                            "employee_name": item["employee_name"],
                            "item_name": item["item_name"],
                            "reminder_rule": rule["name"],
                        },
                    )
                    skipped_reminders.append(
                        _skipped_slack_reminder(item, rule, reason)
                    )
                    continue

                retry_destination = _slack_destination(
                    candidate["slack_channel"],
                    candidate.get("slack_user_id"),
                    slack_config.default_channel,
                )
                if (
                    not candidate["recipient_id"]
                    or candidate["recipient_status"] != "active"
                ):
                    reason = (
                        "Retry stopped because the matched company-and-item "
                        "recipient is no longer active."
                    )
                elif not candidate["slack_enabled"]:
                    reason = (
                        "Retry stopped because Slack is disabled for the "
                        "matched recipient."
                    )
                elif not retry_destination:
                    reason = (
                        "Retry stopped because the matched recipient has no "
                        "configured Slack channel."
                    )
                else:
                    reason = None
                if not slack_template.get("enabled", False):
                    reason = "The Slack template is disabled."
                if reason:
                    cursor.execute(
                        """
                        UPDATE reminder_log
                        SET status = 'failed',
                            error_message = %s
                        WHERE id = %s AND status = 'retrying'
                        """,
                        (reason, candidate["reminder_log_id"]),
                    )
                    skipped_reminders.append(
                        _skipped_slack_reminder(item, rule, reason)
                    )
                    continue

                eligible_reminders += 1
                if _is_item_expired(
                    candidate,
                    _scheduler_now_utc(now, timezone_name),
                    timezone_name,
                ):
                    reason = "Retry cancelled because the item expired before reservation."
                    cursor.execute(
                        """
                        UPDATE reminder_log
                        SET status = 'failed',
                            error_message = %s
                        WHERE id = %s AND status = 'retrying'
                        """,
                        (reason, candidate["reminder_log_id"]),
                    )
                    skipped_reminders.append(
                        _skipped_slack_reminder(item, rule, reason)
                    )
                    continue
                retry_time = _scheduler_now_utc(
                    now,
                    candidate["timezone_snapshot"],
                ).astimezone(
                    ZoneInfo(candidate["timezone_snapshot"])
                ).replace(tzinfo=None)
                retry_reservation, skip_reason = _reserve_slack_retry(
                    cursor,
                    candidate,
                    run_id,
                    retry_time,
                    slack_config.default_channel,
                    current_utc=_scheduler_now_utc(now, timezone_name),
                    timezone_name=timezone_name,
                    startup_at=startup_at,
                )
                if skip_reason:
                    skipped_reminders.append(
                        _skipped_slack_reminder(item, rule, skip_reason)
                    )
                    continue
                reservations.append({
                    **retry_reservation,
                    "recipient_id": candidate["recipient_id"],
                    "scheduled_at": datetime.combine(
                        candidate["scheduled_date"],
                        _as_time(candidate["scheduled_time"]),
                    ),
                    "item": item,
                    "rule": rule,
                    "message": format_slack_message_dates(
                        candidate["message_snapshot"],
                        source_timezone=candidate["timezone_snapshot"],
                    ),
                    "timezone_name": candidate["timezone_snapshot"],
                    "expiry_timezone_name": timezone_name,
                    "startup_at": startup_at,
                    "recipient": {
                        "id": candidate["recipient_id"],
                        "status": candidate["recipient_status"],
                        "slack_enabled": bool(candidate["slack_enabled"]),
                        "slack_channel": retry_destination,
                    },
                })

        _log_stage_duration("Slack reservation/claim", reservation_started)

        # Commit reservations before calling Slack so concurrent runs cannot repeat them.
        connection.commit()

        for reservation in reservations:
            started_at_utc = _scheduler_now_utc(now, reservation["timezone_name"])
            attempted_at = started_at_utc.astimezone(
                ZoneInfo(reservation["timezone_name"])
            ).replace(tzinfo=None)
            delivery_started = monotonic()
            try:
                configuration_error = _get_item_configuration_delivery_error(
                    cursor,
                    reservation,
                    "slack",
                )
                latest_item_state = (
                    None
                    if configuration_error
                    else _get_latest_item_schedule_state(
                        cursor,
                        reservation["item"]["item_record_id"],
                    )
                )
                pre_delivery_item = (
                    {
                        **reservation["item"],
                        **latest_item_state,
                    }
                    if latest_item_state is not None
                    else None
                )
                if configuration_error:
                    delivery = {
                        "success": False,
                        "error": configuration_error,
                        "provider_message_id": None,
                        "channel": reservation["recipient"].get(
                            "slack_channel"
                        ),
                    }
                elif pre_delivery_item is None:
                    delivery = {
                        "success": False,
                        "error": {
                            "code": "item_unavailable",
                            "detail": (
                                "Notification cancelled because the item "
                                "no longer exists before provider delivery."
                            ),
                        },
                        "provider_message_id": None,
                        "channel": reservation["recipient"].get(
                            "slack_channel"
                        ),
                    }
                elif _is_reservation_stale_after_schedule_change(
                    pre_delivery_item,
                    reservation,
                    reservation["timezone_name"],
                ):
                    delivery = {
                        "success": False,
                        "error": {
                            "code": "item_configuration_changed",
                            "detail": (
                                "Delivery cancelled because the reminder "
                                "schedule or renewal cycle changed."
                            ),
                        },
                        "provider_message_id": None,
                        "channel": reservation["recipient"].get(
                            "slack_channel"
                        ),
                    }
                elif _is_scheduled_before_item_schedule_established(
                    pre_delivery_item,
                    reservation["scheduled_at"],
                    reservation["timezone_name"],
                ):
                    delivery = {
                        "success": False,
                        "error": {
                            "code": "scheduled_before_creation",
                            "detail": PRE_CREATION_REMINDER_SKIP_REASON,
                        },
                        "provider_message_id": None,
                        "channel": reservation["recipient"].get(
                            "slack_channel"
                        ),
                    }
                elif _is_scheduled_before_startup(
                    reservation["scheduled_at"],
                    reservation.get("startup_at"),
                    reservation["timezone_name"],
                ):
                    delivery = {
                        "success": False,
                        "error": {
                            "code": "scheduled_before_startup",
                            "detail": PRE_STARTUP_REMINDER_SKIP_REASON,
                        },
                        "provider_message_id": None,
                        "channel": reservation["recipient"].get(
                            "slack_channel"
                        ),
                    }
                elif _is_item_expired(
                    pre_delivery_item,
                    _scheduler_now_utc(
                        now,
                        reservation.get(
                            "expiry_timezone_name",
                            reservation["timezone_name"],
                        ),
                    ),
                    reservation.get(
                        "expiry_timezone_name",
                        reservation["timezone_name"],
                    ),
                ) and not _is_expiry_occurrence_within_delivery_grace(
                    pre_delivery_item,
                    reservation["rule"],
                    reservation["scheduled_at"],
                    _scheduler_now_utc(
                        now,
                        reservation.get(
                            "expiry_timezone_name",
                            reservation["timezone_name"],
                        ),
                    ),
                    reservation.get(
                        "expiry_timezone_name",
                        reservation["timezone_name"],
                    ),
                ):
                    delivery = {
                        "success": False,
                        "error": {
                            "code": "item_expired",
                            "detail": ITEM_EXPIRED_BEFORE_DELIVERY,
                        },
                        "provider_message_id": None,
                        "channel": reservation["recipient"].get(
                            "slack_channel"
                        ),
                    }
                else:
                    delivery = send_slack_message(
                        reservation["recipient"],
                        reservation["message"],
                    )
            finally:
                _log_stage_duration("Slack API delivery", delivery_started)
            completed_at_utc = _scheduler_now_utc(
                now,
                reservation["timezone_name"],
            )
            completed_at = completed_at_utc.astimezone(
                ZoneInfo(reservation["timezone_name"])
            ).replace(tzinfo=None)
            status, _, retry_was_scheduled = _record_slack_attempt(
                cursor,
                admin_id=admin_id,
                run_id=run_id,
                reservation=reservation,
                delivery=delivery,
                attempted_at=attempted_at,
                completed_at=completed_at,
            )
            if status == "sent":
                slack_succeeded += 1
                if _reminder_status_key(
                    reservation["item"],
                    reservation["rule"],
                ) in recovery_reminder_keys:
                    recovered_notifications += 1
            elif status == "skipped":
                skipped_reminders.append(
                    _skipped_slack_reminder(
                        reservation["item"],
                        reservation["rule"],
                        _retry_error_message(delivery.get("error"))[0],
                    )
                )
            else:
                slack_failed += 1
                if retry_was_scheduled:
                    retry_scheduled += 1
            connection.commit()

        if slack_failed:
            run_status = "completed_with_failures"

        if run_type == "manual":
            cursor.execute(
                """
                UPDATE scheduler_settings
                SET last_execution_at = %s
                WHERE id = 1
                """,
                (local_now_naive,),
            )
        elif due or missed_due or due_retries or recovered_pending:
            cursor.execute(
                """
                UPDATE scheduler_settings
                SET last_execution_at = %s
                WHERE id = 1
                """,
                (local_now_naive,),
            )
        cursor.execute(
            """
            UPDATE scheduler_runs
            SET completed_at = %s,
                status = %s,
                items_checked = %s,
                reminders_found = %s,
                notifications_processed = %s,
                succeeded = %s,
                failed = %s,
                duplicate_skips = %s,
                error_message = %s
            WHERE id = %s
            """,
            (
                local_now_naive,
                run_status,
                len(items),
                reminders_found,
                len(reservations) + recovered_pending,
                slack_succeeded,
                slack_failed,
                duplicate_skips,
                paused_reason,
                run_id,
            ),
        )
        _record_activity_with_duration(
            cursor,
            admin_id,
            "Scheduler",
            "Slack Reminder Delivery Run",
            (
                f"Slack delivery run checked {len(items)} items and found "
                f"{reminders_found} due reminders: "
                f"{slack_succeeded} sent, {slack_failed} failed, "
                f"{len(skipped_reminders)} skipped."
            ),
            entity_type="scheduler_run",
            entity_id=run_id,
            scheduler_run_id=run_id,
            details={
                "delivery_channel": "slack",
                "items_checked": len(items),
                "reminders_found": reminders_found,
                "eligible_reminders": eligible_reminders,
                "sent": slack_succeeded,
                "failed": slack_failed,
                "recovered_pending": recovered_pending,
                "recovery_candidates": len(recovery_reminder_keys),
                "recovered_notifications": recovered_notifications,
                "retry_scheduled": retry_scheduled,
                "skipped": len(skipped_reminders),
                "duplicate_skips": duplicate_skips,
                "catch_up_window_minutes": (
                    slack_catch_up_window_minutes
                    if slack_catch_up_window_minutes is not None
                    else DEFAULT_SLACK_CATCH_UP_WINDOW_MINUTES
                ),
                "recovery_window_minutes": slack_recovery_window_minutes,
                "skipped_reasons": [
                    reminder["reason"]
                    for reminder in skipped_reminders
                ],
                "skipped_reminders": skipped_reminders,
                "skipped_categories": [
                    _safe_slack_skip_category(reminder["reason"])
                    for reminder in skipped_reminders
                ],
            },
        )
        connection.commit()

        return {
            "id": str(run_id),
            "executionType": (
                "Automatic Slack Delivery"
                if run_type == "automatic"
                else "Manual Slack Delivery"
            ),
            "executedAt": local_now.isoformat(),
            "timezone": timezone_name,
            "totalItemsChecked": len(items),
            "remindersFound": reminders_found,
            "eligibleReminders": eligible_reminders,
            "notificationsProcessed": len(reservations) + recovered_pending,
            "successfulNotifications": slack_succeeded,
            "failedNotifications": slack_failed,
            "recoveredPending": recovered_pending,
            "recoveryCandidates": len(recovery_reminder_keys),
            "recoveredNotifications": recovered_notifications,
            "retryScheduled": retry_scheduled,
            "skippedDuplicates": duplicate_skips,
            "skippedReminders": skipped_reminders,
            "executionStatus": run_status.replace("_", " ").title(),
            "notificationsPaused": run_status == "paused",
            "deliveryEnabled": True,
            "message": (
                f"Slack run completed: {slack_succeeded} sent, "
                f"{slack_failed} failed ({retry_scheduled} retry scheduled), "
                f"{len(skipped_reminders)} skipped."
            ),
            **_scheduler_batch_progress(
                items,
                item_offset,
                item_batch_size,
                len(reservations),
            ),
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def _get_existing_email_reminder_statuses(cursor, due):
    if not due:
        return {}

    item_ids = sorted({item["item_record_id"] for item, _ in due})
    items_by_id = {item["item_record_id"]: item for item, _ in due}
    boundaries_by_item = _load_renewal_lifecycle_boundaries(cursor, item_ids)
    rule_ids = sorted({rule["id"] for _, rule in due})
    item_placeholders = ", ".join(["%s"] * len(item_ids))
    rule_placeholders = ", ".join(["%s"] * len(rule_ids))
    cursor.execute(
        f"""
            SELECT
                rl.id,
                rl.item_record_id,
                rl.reminder_rule_id,
                rl.renewal_cycle_id,
                rl.scheduled_date,
                rr.rule_code,
                rl.status,
                rl.error_message,
                rl.retry_count,
                rl.sent_at,
                rl.delivered_at,
                rl.created_at,
                (
                    SELECT COUNT(*)
                    FROM reminder_log_attempts AS attempts
                    WHERE attempts.reminder_log_id = rl.id
                ) AS attempt_count
            FROM reminder_log AS rl
            JOIN reminder_rules AS rr ON rr.id = rl.reminder_rule_id
            WHERE rl.channel = 'email'
                AND rl.item_record_id IN ({item_placeholders})
                AND rl.reminder_rule_id IN ({rule_placeholders})
        """,
        (*item_ids, *rule_ids),
    )
    result = {}
    for row in cursor.fetchall():
        item = items_by_id.get(row["item_record_id"])
        if item is None:
            continue
        if row.get("status") not in {"sent", "delivered"}:
            continue
        boundaries = boundaries_by_item.get(row["item_record_id"], [])
        if not _success_belongs_to_current_lifecycle(item, row, boundaries):
            continue
        scheduled_date = (
            row["scheduled_date"].date()
            if hasattr(row["scheduled_date"], "date")
            else row["scheduled_date"]
        )
        key = (
            row["item_record_id"],
            row["reminder_rule_id"],
            item.get("renewal_cycle_id"),
            scheduled_date,
        )
        existing = result.get(key)
        if existing is None or int(row.get("attempt_count") or 0) >= int(existing.get("attempt_count") or 0):
            result[key] = row
    return result


def _filter_email_due_reminders(due, existing_reminders, timezone_name, now):
    filtered_due = []
    for item, rule in due:
        if _is_scheduled_before_item_schedule_established(
            item,
            _scheduled_datetime_for(item, rule),
            timezone_name,
        ):
            continue
        if _is_overdue_email_rule_on_expiry_date(item, rule, now):
            continue
        cycle_key = _reminder_status_key(item, rule)
        if (
            cycle_key in existing_reminders
            or _is_rule_scheduled_after_item_creation(
                item,
                rule,
                timezone_name,
            )
        ):
            filtered_due.append((item, rule))
    return filtered_due


def _get_email_retry_candidates(
    cursor,
    now=None,
    timezone_name="America/New_York",
):
    cursor.execute(
        f"""
        SELECT
            rl.id AS reminder_log_id,
            rl.item_record_id,
            rl.employee_id,
            rl.recipient_id,
            rl.reminder_rule_id,
            rl.renewal_cycle_id,
            rl.scheduled_date,
            rl.scheduled_time,
            rl.timezone_snapshot,
            rl.retry_count,
            rl.error_message,
            rl.recipient_snapshot,
            rl.message_snapshot,
            latest.attempted_at,
            i.renewal_cycle_id AS current_cycle_id,
            i.item_id,
            i.item_name,
            i.company_id,
            i.expiry_date,
            irs.reminder_time,
            UNIX_TIMESTAMP(i.created_at) AS created_at_timestamp,
            {_EXPIRY_SCHEDULE_CHANGED_TIMESTAMP_SQL},
            c.company_name,
            rr.name AS rule_name,
            rr.rule_code,
            rr.interval_unit,
            rr.interval_value,
            r.id AS matched_recipient_id,
            r.status AS recipient_status,
            r.email_enabled AS recipient_email_enabled
        FROM reminder_log AS rl
        JOIN items AS i ON i.id = rl.item_record_id
        LEFT JOIN item_reminder_settings AS irs
            ON irs.item_record_id = i.id
        LEFT JOIN recipients AS r
            ON r.id = rl.recipient_id
            AND r.company_id = i.company_id
        LEFT JOIN companies AS c ON c.id = i.company_id
        JOIN reminder_rules AS rr ON rr.id = rl.reminder_rule_id
        JOIN (
            SELECT
                attempts.reminder_log_id,
                MAX(attempts.attempt_number) AS attempt_number
            FROM reminder_log_attempts AS attempts
            JOIN reminder_log AS candidate_log
                ON candidate_log.id = attempts.reminder_log_id
            WHERE candidate_log.channel = 'email'
                AND candidate_log.status = 'retrying'
            GROUP BY attempts.reminder_log_id
        ) AS latest_attempt ON latest_attempt.reminder_log_id = rl.id
        JOIN reminder_log_attempts AS latest
            ON latest.reminder_log_id = latest_attempt.reminder_log_id
            AND latest.attempt_number = latest_attempt.attempt_number
        WHERE rl.channel = 'email'
            AND rl.status = 'retrying'
            AND rl.retry_count < %s
            AND rr.rule_code IN (
                '6_MONTHS', '5_MONTHS', '4_MONTHS', '3_MONTHS',
                '2_MONTHS', '1_MONTH', 'DAILY', 'EXPIRY_DAY'
            )
            AND latest.status = 'failed'
            AND NOT EXISTS (
                SELECT 1
                FROM reminder_log_attempts AS successful_attempt
                WHERE successful_attempt.reminder_log_id = rl.id
                    AND successful_attempt.status IN ('sent', 'delivered')
            )
        ORDER BY latest.attempted_at, rl.id
        LIMIT %s
        FOR UPDATE
        """,
        (EMAIL_MAX_ATTEMPTS, MAX_AUTOMATIC_REMINDER_BATCH_SIZE),
    )
    candidates = cursor.fetchall()
    addresses_by_recipient = _load_active_company_email_addresses(
        cursor,
        [candidate["matched_recipient_id"] for candidate in candidates],
    )
    for candidate in candidates:
        candidate["item_expired"] = _is_item_expired(
            candidate,
            _scheduler_now_utc(now, timezone_name),
            timezone_name,
        )
        candidate["current_email_addresses"] = addresses_by_recipient.get(
            candidate["matched_recipient_id"],
            [],
        )
        candidate["next_retry_at"] = (
            candidate["attempted_at"] + EMAIL_RETRY_DELAY
        )
    return candidates


def _reserve_email_reminder(
    cursor,
    *,
    run_id,
    item,
    rule,
    scheduled_at,
    timezone_name,
    cycle_id,
    email_address,
    message_snapshot,
    reserved_at,
    startup_at=None,
):
    if _is_scheduled_before_startup(
        scheduled_at,
        startup_at,
        timezone_name,
    ):
        _record_email_processing_status(
            cursor,
            run_id=run_id,
            item=item,
            rule=rule,
            scheduled_at=scheduled_at,
            timezone_name=timezone_name,
            cycle_id=cycle_id,
            status="skipped",
            reason=PRE_STARTUP_REMINDER_SKIP_REASON,
        )
        return None, PRE_STARTUP_REMINDER_SKIP_REASON
    if _is_scheduled_before_item_schedule_established(
        item,
        scheduled_at,
        timezone_name,
    ):
        return None, PRE_CREATION_REMINDER_SKIP_REASON
    if (
        _is_item_expired(item, reserved_at, timezone_name)
        and not _is_expiry_occurrence_within_delivery_grace(
            item,
            rule,
            scheduled_at,
            reserved_at,
            timezone_name,
        )
    ):
        return None, "Reminder cancelled because the item expired before reservation."
    scheduled_condition = "AND rl.scheduled_date = %s"
    params = [item["item_record_id"], rule["id"], cycle_id]
    params.append(scheduled_at.date())
    cursor.execute(
        f"""
        SELECT
            rl.id,
            rl.status,
            rl.error_message,
            rl.retry_count,
            (
                SELECT COUNT(*)
                FROM reminder_log_attempts AS attempts
                WHERE attempts.reminder_log_id = rl.id
            ) AS attempt_count
        FROM reminder_log AS rl
        WHERE rl.item_record_id = %s
            AND rl.reminder_rule_id = %s
            AND rl.renewal_cycle_id <=> %s
            AND rl.channel = 'email'
            {scheduled_condition}
        FOR UPDATE
        """,
        tuple(params),
    )
    existing = cursor.fetchone()
    if existing is not None and not (
        existing["status"] in {"scheduled", "skipped"}
        and not int(existing["attempt_count"] or 0)
        and not _is_terminal_skipped_reminder(existing)
    ):
        return None, (
            "A delivery attempt or reservation already exists for this "
            "email reminder cycle."
        )

    if existing is None:
        try:
            cursor.execute(
                """
                INSERT INTO reminder_log (
                    scheduler_run_id,
                    item_record_id,
                    employee_id,
                    recipient_id,
                    reminder_rule_id,
                    channel,
                    renewal_cycle_id,
                    scheduled_date,
                    scheduled_time,
                    timezone_snapshot,
                    status,
                    retry_count,
                    error_message,
                    recipient_snapshot,
                    message_snapshot
                )
                VALUES (%s, %s, %s, %s, %s, 'email', %s, %s, %s, %s,
                        'pending', 0, NULL, %s, %s)
                """,
                (
                    run_id,
                    item["item_record_id"],
                    item.get("email_recipient_employee_id"),
                    item["email_recipient_id"],
                    rule["id"],
                    cycle_id,
                    scheduled_at.date(),
                    scheduled_at.time(),
                    timezone_name,
                    email_address,
                    message_snapshot,
                ),
            )
        except mysql.connector.IntegrityError as error:
            if error.errno == mysql.connector.errorcode.ER_DUP_ENTRY:
                return None, (
                    "An email reminder already exists for this reminder cycle."
                )
            raise
        reminder_log_id = cursor.lastrowid
        attempt_number = 1
    else:
        reminder_log_id = existing["id"]
        attempt_number = int(existing["retry_count"] or 0) + 1
        cursor.execute(
            """
            UPDATE reminder_log
            SET scheduler_run_id = %s,
                employee_id = %s,
                recipient_id = %s,
                scheduled_date = %s,
                scheduled_time = %s,
                timezone_snapshot = %s,
                status = 'pending',
                retry_count = %s,
                error_message = NULL,
                recipient_snapshot = %s,
                message_snapshot = %s
            WHERE id = %s
                AND status IN ('scheduled', 'skipped')
            """,
            (
                run_id,
                item["email_recipient_employee_id"],
                item["email_recipient_id"],
                scheduled_at.date(),
                scheduled_at.time(),
                timezone_name,
                attempt_number - 1,
                email_address,
                message_snapshot,
                reminder_log_id,
            ),
        )
        if cursor.rowcount != 1:
            return None, "The email reminder was reserved by another run."

    cursor.execute(
        """
        INSERT INTO reminder_log_attempts (
            reminder_log_id,
            attempt_number,
            attempted_at,
            status
        )
        VALUES (%s, %s, %s, 'pending')
        """,
        (reminder_log_id, attempt_number, reserved_at),
    )
    return {
        "reminder_log_id": reminder_log_id,
        "attempt_number": attempt_number,
        "reserved_at": reserved_at,
    }, None


def _reserve_email_retry(
    cursor,
    candidate,
    run_id,
    reserved_at,
    *,
    current_utc=None,
    timezone_name=None,
    startup_at=None,
):
    expiry_timezone = timezone_name or candidate.get(
        "timezone_snapshot",
        "America/New_York",
    )
    rule = {
        "id": candidate["reminder_rule_id"],
        "name": candidate.get("rule_name"),
        "interval_unit": candidate.get("interval_unit"),
        "interval_value": candidate.get("interval_value"),
        "rule_code": candidate.get("rule_code"),
    }
    if _is_retry_occurrence_stale(candidate, rule, expiry_timezone):
        _mark_email_retry_failed(
            cursor,
            candidate,
            "Retry cancelled because the reminder schedule changed.",
        )
        return None, "Retry cancelled because the reminder schedule changed."
    if startup_at is not None and _is_scheduled_before_startup(
        _retry_scheduled_datetime(candidate),
        startup_at,
        candidate.get("timezone_snapshot", expiry_timezone),
    ):
        _mark_retry_skipped(
            cursor,
            candidate,
            PRE_STARTUP_REMINDER_SKIP_REASON,
        )
        return None, PRE_STARTUP_REMINDER_SKIP_REASON
    if (
        candidate.get("created_at_timestamp") is not None
        and _is_scheduled_before_item_schedule_established(
            candidate,
            _retry_scheduled_datetime(candidate),
            candidate.get("timezone_snapshot", expiry_timezone),
        )
    ):
        _mark_retry_skipped(
            cursor,
            candidate,
            PRE_CREATION_REMINDER_SKIP_REASON,
        )
        return None, PRE_CREATION_REMINDER_SKIP_REASON
    expiry_now = current_utc if current_utc is not None else reserved_at
    if candidate.get("expiry_date") is not None and _is_item_expired(
        candidate,
        expiry_now,
        expiry_timezone,
    ):
        _mark_email_retry_failed(
            cursor,
            candidate,
            "Retry cancelled because the item expired before reservation.",
        )
        return None, "Retry cancelled because the item expired before reservation."
    attempt_number = int(candidate["retry_count"]) + 1
    cursor.execute(
        """
        UPDATE reminder_log
        SET status = 'pending',
            scheduler_run_id = %s,
            recipient_snapshot = %s
        WHERE id = %s
            AND status = 'retrying'
            AND retry_count = %s
        """,
        (
            run_id,
            candidate["current_email_addresses"][0],
            candidate["reminder_log_id"],
            candidate["retry_count"],
        ),
    )
    if cursor.rowcount != 1:
        return None, "The email retry was reserved by another scheduler run."
    cursor.execute(
        """
        INSERT INTO reminder_log_attempts (
            reminder_log_id,
            attempt_number,
            attempted_at,
            status
        )
        VALUES (%s, %s, %s, 'pending')
        """,
        (candidate["reminder_log_id"], attempt_number, reserved_at),
    )
    return {
        "reminder_log_id": candidate["reminder_log_id"],
        "attempt_number": attempt_number,
        "reserved_at": reserved_at,
    }, None


def _recover_stale_pending_email_reminders(
    cursor,
    now_utc,
    *,
    startup_at=None,
):
    cursor.execute(
        """
        SELECT
            rl.id AS reminder_log_id,
            rl.reminder_rule_id,
            rl.scheduler_run_id,
            rl.timezone_snapshot,
            rl.scheduled_date,
            rl.scheduled_time,
            latest.id AS attempt_id,
            latest.attempt_number,
            latest.attempted_at,
            sr.timezone_snapshot AS run_timezone_snapshot
        FROM reminder_log AS rl
        JOIN scheduler_runs AS sr
            ON sr.id = rl.scheduler_run_id
            AND sr.run_type = 'automatic'
            AND sr.status = 'running'
        JOIN (
            SELECT
                attempts.reminder_log_id,
                MAX(attempts.attempt_number) AS attempt_number
            FROM reminder_log_attempts AS attempts
            JOIN reminder_log AS candidate_log
                ON candidate_log.id = attempts.reminder_log_id
            JOIN scheduler_runs AS candidate_run
                ON candidate_run.id = candidate_log.scheduler_run_id
                AND candidate_run.run_type = 'automatic'
                AND candidate_run.status = 'running'
            WHERE candidate_log.channel = 'email'
                AND candidate_log.status = 'pending'
            GROUP BY attempts.reminder_log_id
        ) AS latest_attempt ON latest_attempt.reminder_log_id = rl.id
        JOIN reminder_log_attempts AS latest
            ON latest.reminder_log_id = latest_attempt.reminder_log_id
            AND latest.attempt_number = latest_attempt.attempt_number
        WHERE rl.channel = 'email'
            AND rl.status = 'pending'
            AND latest.status = 'pending'
        ORDER BY latest.attempted_at, rl.id
        LIMIT %s
        FOR UPDATE
        """,
        (MAX_AUTOMATIC_REMINDER_BATCH_SIZE,),
    )
    stale_reminders = cursor.fetchall()
    recovered_by_run = {}

    for reminder in stale_reminders:
        reserved_at_utc = _attempt_time_utc(
            reminder["attempted_at"],
            reminder["timezone_snapshot"],
        )
        if startup_at is not None and _is_scheduled_before_startup(
            datetime.combine(
                reminder["scheduled_date"],
                _as_time(reminder["scheduled_time"]),
            ),
            startup_at,
            reminder["timezone_snapshot"],
        ):
            cursor.execute(
                """
                UPDATE reminder_log_attempts
                SET status = 'failed',
                    error_message = %s
                WHERE id = %s
                    AND status = 'pending'
                """,
                (PRE_STARTUP_REMINDER_SKIP_REASON, reminder["attempt_id"]),
            )
            if cursor.rowcount != 1:
                raise RuntimeError(
                    "The pre-startup email attempt was not reconciled."
                )
            cursor.execute(
                """
                UPDATE reminder_log
                SET status = 'skipped',
                    error_message = %s
                WHERE id = %s
                    AND status = 'pending'
                """,
                (
                    PRE_STARTUP_REMINDER_SKIP_REASON,
                    reminder["reminder_log_id"],
                ),
            )
            if cursor.rowcount != 1:
                raise RuntimeError(
                    "The pre-startup email reminder was not reconciled."
                )
            run_recovery = recovered_by_run.setdefault(
                reminder["scheduler_run_id"],
                {
                    "count": 0,
                    "failed": 0,
                    "timezone_snapshot": reminder["run_timezone_snapshot"],
                },
            )
            run_recovery["count"] += 1
            run_recovery["skip_reason"] = PRE_STARTUP_REMINDER_SKIP_REASON
            continue
        if now_utc - reserved_at_utc < EMAIL_PENDING_STALE_AFTER:
            continue

        cursor.execute(
            """
            UPDATE reminder_log_attempts
            SET status = 'failed',
                error_message = %s
            WHERE id = %s
                AND status = 'pending'
            """,
            (EMAIL_PENDING_OUTCOME_UNKNOWN, reminder["attempt_id"]),
        )
        if cursor.rowcount != 1:
            raise RuntimeError("The stale email attempt was not reconciled.")
        cursor.execute(
            """
            UPDATE reminder_log
            SET status = 'failed',
                retry_count = GREATEST(retry_count, %s),
                error_message = %s
            WHERE id = %s
                AND status = 'pending'
            """,
            (
                reminder["attempt_number"],
                EMAIL_PENDING_OUTCOME_UNKNOWN,
                reminder["reminder_log_id"],
            ),
        )
        if cursor.rowcount != 1:
            raise RuntimeError("The stale email reminder was not reconciled.")

        run_recovery = recovered_by_run.setdefault(
            reminder["scheduler_run_id"],
            {
                "count": 0,
                "failed": 0,
                "timezone_snapshot": reminder["run_timezone_snapshot"],
            },
        )
        run_recovery["count"] += 1
        run_recovery["failed"] += 1

    for scheduler_run_id, recovery in recovered_by_run.items():
        completed_at = now_utc.astimezone(
            ZoneInfo(recovery["timezone_snapshot"])
        ).replace(tzinfo=None)
        cursor.execute(
            """
            UPDATE scheduler_runs
            SET completed_at = %s,
                status = %s,
                notifications_processed = notifications_processed + %s,
                failed = failed + %s,
                error_message = COALESCE(error_message, %s)
            WHERE id = %s
                AND run_type = 'automatic'
                AND status = 'running'
            """,
            (
                completed_at,
                "failed" if recovery["failed"] else "completed",
                recovery["count"],
                recovery["failed"],
                (
                    EMAIL_PENDING_OUTCOME_UNKNOWN
                    if recovery["failed"]
                    else recovery.get("skip_reason")
                    or PRE_STARTUP_REMINDER_SKIP_REASON
                ),
                scheduler_run_id,
            ),
        )
        if cursor.rowcount != 1:
            raise RuntimeError(
                "The abandoned email scheduler run was not reconciled."
            )
    return {
        "count": sum(recovery["count"] for recovery in recovered_by_run.values()),
        "failed": sum(recovery["failed"] for recovery in recovered_by_run.values()),
    }


def _email_error_details(error):
    code = str((error or {}).get("code") or "email_delivery_failed")
    if code == "item_configuration_changed":
        return (
            str(
                (error or {}).get("detail")
                or "Notification cancelled because the item's reminder "
                "configuration changed."
            ),
            code,
        )
    details = {
        "network_error": "Unable to reach the Brevo API.",
        "timeout": "The Brevo API request timed out.",
        "rate_limited": "The Brevo API rate limit was exceeded.",
        "provider_unavailable": "The Brevo API is temporarily unavailable.",
        "provider_bad_request": "Brevo rejected the email request.",
        "provider_authentication_failed": "Brevo authentication failed.",
        "provider_error": "Brevo rejected the email request.",
        "recipient_rejected": "Brevo rejected a recipient.",
        "delivery_outcome_unavailable": (
            "Brevo acceptance could not be confirmed; manual review is required."
        ),
        "item_expired": ITEM_EXPIRED_BEFORE_DELIVERY,
        "scheduled_before_creation": PRE_CREATION_REMINDER_SKIP_REASON,
        "scheduled_before_startup": PRE_STARTUP_REMINDER_SKIP_REASON,
        "configuration_error": "Email delivery configuration is invalid.",
        "recipient_email_missing": "A selected recipient email address is missing.",
        "recipient_email_invalid": "A selected recipient email address is invalid.",
        "recipient_inactive": "The email recipient is inactive.",
        "recipient_email_disabled": "Email is disabled for the recipient.",
        "email_disabled": "Email delivery is disabled.",
        "invalid_message": "The email message is invalid.",
    }
    return details.get(code, "Email delivery failed."), code


def _is_retryable_email_error(error):
    code = _email_error_details(error)[1].lower()
    return code in {
        "network_error",
        "timeout",
        "rate_limited",
        "provider_unavailable",
    }


def _email_retry_pending_addresses(
    email_addresses,
    delivery,
    *,
    retryable_only=False,
):
    if not isinstance(email_addresses, list) or not email_addresses:
        return None
    if not isinstance(delivery, dict):
        return None

    reserved_by_address = {}
    for address in email_addresses:
        if (
            not isinstance(address, str)
            or not is_valid_email_address(address.strip())
        ):
            return None
        reserved_by_address.setdefault(address.strip().casefold(), address.strip())

    has_delivered_outcomes = "delivered_addresses" in delivery
    has_failed_outcomes = "failed_addresses" in delivery
    if not has_delivered_outcomes and not has_failed_outcomes:
        return None

    def normalized_outcomes(key, present):
        if not present:
            return None
        values = delivery[key]
        if not isinstance(values, list):
            return None
        normalized = set()
        for address in values:
            if (
                not isinstance(address, str)
                or not is_valid_email_address(address.strip())
            ):
                return None
            value = address.strip().casefold()
            if value not in reserved_by_address:
                return None
            normalized.add(value)
        return normalized

    delivered = normalized_outcomes(
        "delivered_addresses",
        has_delivered_outcomes,
    )
    failed = normalized_outcomes("failed_addresses", has_failed_outcomes)
    if (
        (has_delivered_outcomes and delivered is None)
        or (has_failed_outcomes and failed is None)
        or (
            delivered is not None
            and failed is not None
            and delivered.intersection(failed)
        )
    ):
        return None

    if delivered is not None:
        pending_addresses = [
            address
            for normalized, address in reserved_by_address.items()
            if normalized not in delivered
        ]
    else:
        logger.warning(
            "Email API response omitted delivered-address outcomes; "
            "retrying only explicitly failed recipients."
        )
        pending_addresses = [
            address
            for normalized, address in reserved_by_address.items()
            if normalized in failed
        ]

    if "retryable_failed_addresses" not in delivery:
        return pending_addresses
    retryable = normalized_outcomes("retryable_failed_addresses", True)
    if (
        retryable is None
        or failed is None
        or not retryable.issubset(failed)
        or not retryable.issubset({
            address.casefold() for address in pending_addresses
        })
    ):
        return None
    if not retryable_only:
        return pending_addresses
    return [
        address
        for address in pending_addresses
        if address.casefold() in retryable
    ]


def _record_email_attempt(
    cursor,
    *,
    admin_id,
    run_id,
    reservation,
    delivery,
    attempted_at,
    completed_at,
):
    item = reservation["item"]
    rule = reservation["rule"]
    attempt_number = reservation["attempt_number"]
    if not isinstance(delivery, dict):
        delivery = {}
    delivery_error = delivery.get("error")
    if not isinstance(delivery_error, dict):
        delivery_error = None
    success_value = delivery.get("success")
    success = success_value is True
    skipped_for_eligibility = (
        isinstance(delivery_error, dict)
        and delivery_error.get("code") in {
            "scheduled_before_creation",
            "scheduled_before_startup",
            "item_configuration_changed",
        }
    )
    malformed_result = (
        not isinstance(success_value, bool)
        or delivery.get("channel") != "email"
    )
    error_message, error_code = (
        (None, None)
        if success
        else _email_error_details(delivery_error)
    )
    email_addresses = reservation.get("email_addresses", [])
    retryable_email_addresses = []
    if success:
        pending_email_addresses = _email_retry_pending_addresses(
            email_addresses,
            delivery,
        )
        outcome_error = (
            malformed_result
            or pending_email_addresses is None
            or bool(pending_email_addresses)
            or delivery_error is not None
        )
        if outcome_error:
            success = False
            pending_email_addresses = []
            error_message = EMAIL_DELIVERY_OUTCOME_UNAVAILABLE
            error_code = "delivery_outcome_unavailable"
    elif skipped_for_eligibility:
        pending_email_addresses = []
        retryable_email_addresses = []
        outcome_error = False
    else:
        pending_email_addresses = _email_retry_pending_addresses(
            email_addresses,
            delivery,
        )
        retryable_email_addresses = _email_retry_pending_addresses(
            email_addresses,
            delivery,
            retryable_only=True,
        )
        outcome_error = (
            malformed_result
            or pending_email_addresses is None
            or retryable_email_addresses is None
            or not pending_email_addresses
        )
        if outcome_error:
            pending_email_addresses = []
            retryable_email_addresses = []
            error_message = EMAIL_DELIVERY_OUTCOME_UNAVAILABLE
            error_code = "delivery_outcome_unavailable"

    retryable = (
        not success
        and not skipped_for_eligibility
        and not outcome_error
        and attempt_number < EMAIL_MAX_ATTEMPTS
        and bool(retryable_email_addresses)
        and _is_retryable_email_error(delivery_error)
    )
    status = (
        "sent"
        if success
        else "skipped"
        if skipped_for_eligibility
        else "retrying"
        if retryable
        else "failed"
    )
    message_snapshot = _email_message_snapshot(
        reservation["message"]["subject"],
        reservation["message"]["text_body"],
        reservation["message"].get("html_body"),
        pending_email_addresses=(
            retryable_email_addresses if retryable else []
        ),
        company_id=item.get("company_id"),
    )

    cursor.execute(
        """
        UPDATE reminder_log_attempts
        SET attempted_at = %s,
            status = %s,
            error_message = %s,
            provider_message_id = %s
        WHERE reminder_log_id = %s
            AND attempt_number = %s
            AND status = 'pending'
        """,
        (
            attempted_at,
            "sent"
            if success
            else "skipped"
            if skipped_for_eligibility
            else "failed",
            error_message,
            delivery.get("provider_message_id") if success else None,
            reservation["reminder_log_id"],
            attempt_number,
        ),
    )
    if cursor.rowcount != 1:
        raise RuntimeError("The pending email attempt was not updated.")
    cursor.execute(
        """
        UPDATE reminder_log
        SET status = %s,
            sent_at = %s,
            delivered_at = NULL,
            retry_count = %s,
            error_message = %s,
            recipient_snapshot = %s,
            message_snapshot = %s
        WHERE id = %s
            AND status = 'pending'
        """,
        (
            status,
            completed_at if success else None,
            attempt_number,
            error_message,
            pending_email_addresses[0]
            if pending_email_addresses
            else reservation["email_address"],
            message_snapshot,
            reservation["reminder_log_id"],
        ),
    )
    if cursor.rowcount != 1:
        raise RuntimeError("The pending email reminder was not updated.")

    attempt_status = (
        "sent"
        if success
        else "skipped"
        if skipped_for_eligibility
        else "failed"
    )
    _record_activity_with_duration(
        cursor,
        admin_id,
        "Notifications",
        "Email Reminder Attempt",
        (
            f"Email reminder attempt {attempt_number} for {item['item_name']} "
            f"was {attempt_status}."
        ),
        entity_type="reminder",
        entity_id=reservation["reminder_log_id"],
        employee_id=item.get("email_recipient_employee_id"),
        item_record_id=item["item_record_id"],
        scheduler_run_id=run_id,
        details={
            "channel": "email",
            "attempt_number": attempt_number,
            "delivery_result": attempt_status,
            "failure_reason": error_message,
            "provider_message_id": delivery.get("provider_message_id"),
            "renewal_cycle_id": item.get("renewal_cycle_id"),
            "item_name": item["item_name"],
            "reminder_rule": rule["name"],
            "error_code": error_code,
        },
    )
    return status, error_message, retryable


def _mark_email_retry_failed(cursor, candidate, reason):
    cursor.execute(
        """
        UPDATE reminder_log
        SET status = 'failed',
            error_message = %s
        WHERE id = %s
            AND status = 'retrying'
        """,
        (reason, candidate["reminder_log_id"]),
    )
    return cursor.rowcount == 1


def _email_message_snapshot(
    subject,
    text_body,
    html_body,
    *,
    pending_email_addresses=None,
    company_id=None,
):
    snapshot = {
        "subject": subject,
        "text_body": text_body,
        "html_body": html_body,
    }
    if pending_email_addresses is not None:
        snapshot["pending_email_addresses"] = list(pending_email_addresses)
    if company_id is not None:
        snapshot["company_id"] = company_id
    return json.dumps(snapshot, ensure_ascii=False, separators=(",", ":"))


def _decode_email_message_snapshot(value):
    try:
        snapshot = json.loads(value)
    except (TypeError, ValueError):
        return None
    if not isinstance(snapshot, dict) or not all(
        isinstance(snapshot.get(field), str)
        for field in ("subject", "text_body")
    ):
        return None
    if snapshot.get("html_body") is not None and not isinstance(
        snapshot["html_body"],
        str,
    ):
        return None
    if "company_id" in snapshot and (
        isinstance(snapshot["company_id"], bool)
        or not isinstance(snapshot["company_id"], int)
        or snapshot["company_id"] < 1
    ):
        return None
    if "pending_email_addresses" in snapshot:
        pending = snapshot["pending_email_addresses"]
        if not isinstance(pending, list) or any(
            not isinstance(address, str)
            or not is_valid_email_address(address)
            for address in pending
        ):
            return None
        snapshot["pending_email_addresses"] = list(dict.fromkeys(
            address.casefold() for address in pending
        ))
    return snapshot


def run_email_scheduler(
    admin_id=None,
    now=None,
    *,
    run_type="automatic",
    include_new_due=True,
    include_retries=True,
    item_offset=0,
    item_batch_size=None,
    startup_at=None,
):
    if run_type not in {"manual", "automatic"}:
        raise ValueError("run_type must be 'manual' or 'automatic'.")
    try:
        email_enabled = is_email_delivery_enabled()
    except EmailConfigurationError:
        logger.warning(
            "Email scheduler could not read the EMAIL_ENABLED setting."
        )
        return None
    if not email_enabled:
        return None

    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT enabled, stop_all_messages, execution_time
            FROM scheduler_settings
            WHERE id = 1
            FOR UPDATE
            """
        )
        settings = cursor.fetchone()
        if settings is None:
            raise SchedulerRecordNotFoundError
        cursor.execute(
            """
            SELECT timezone, reminders_enabled, email_enabled
            FROM application_settings
            WHERE id = 1
            """
        )
        app_settings = cursor.fetchone()
        if app_settings is None:
            raise SchedulerRecordNotFoundError

        timezone_name = app_settings["timezone"]
        application_email_enabled = _database_boolean(
            app_settings["email_enabled"],
            "application_settings.email_enabled",
        )
        application_reminders_enabled = _database_boolean(
            app_settings["reminders_enabled"],
            "application_settings.reminders_enabled",
        )
        scheduler_enabled = _database_boolean(
            settings["enabled"],
            "scheduler_settings.enabled",
        )
        stop_all_messages = _database_boolean(
            settings["stop_all_messages"],
            "scheduler_settings.stop_all_messages",
        )
        zone = ZoneInfo(timezone_name)
        current = now or datetime.now(zone)
        if current.tzinfo is None:
            current = current.replace(tzinfo=zone)
        local_now = current.astimezone(zone)
        local_now_naive = local_now.replace(tzinfo=None)
        now_utc = local_now.astimezone(timezone.utc)
        due_loading_started = monotonic()
        items, _, templates, due = _get_due_reminders(
            cursor,
            local_now_naive,
            timezone_name,
            execution_time=settings.get("execution_time"),
            item_offset=item_offset,
            item_batch_size=item_batch_size,
        )
        due = [
            (item, rule)
            for item, rule in due
            if item.get("item_email_enabled", True)
        ]
        _log_stage_duration("Email due loading", due_loading_started)
        filtering_started = monotonic()
        due = _apply_configured_execution_time(
            due,
            timezone_name,
            settings.get("execution_time"),
        )
        due = _filter_due_before_item_schedule_established(
            due,
            timezone_name,
        )
        prestartup_due = [
            (item, rule)
            for item, rule in due
            if _is_scheduled_before_startup(
                _scheduled_datetime_for(item, rule),
                startup_at,
                timezone_name,
            )
        ]
        prestartup_keys = {
            _reminder_status_key(item, rule)
            for item, rule in prestartup_due
        }
        due = [
            (item, rule)
            for item, rule in due
            if _reminder_status_key(item, rule) not in prestartup_keys
        ]
        email_template = templates.get("email", {})
        paused_reason = None
        if stop_all_messages:
            paused_reason = "Stop All Messages is enabled."
        elif not application_reminders_enabled:
            paused_reason = "Reminders are disabled in application settings."
        if run_type == "automatic" and (not scheduler_enabled or paused_reason):
            connection.rollback()
            return None

        existing_cycles = _get_existing_email_reminder_statuses(
            cursor,
            due + prestartup_due,
        )
        due = _filter_email_due_reminders(
            due,
            existing_cycles,
            timezone_name,
            local_now_naive,
        )
        missed_due = []
        email_catch_up_window_minutes = None
        email_recovery_window_minutes = None
        recovery_reminder_keys = set()
        if run_type == "automatic":
            email_catch_up_window_minutes = _email_catch_up_window_minutes()
            recovery_window = timedelta(minutes=email_catch_up_window_minutes)
            email_recovery_window_minutes = int(
                recovery_window.total_seconds() // 60
            )
            due, missed_due = _partition_automatic_email_due_reminders(
                due,
                local_now,
                existing_cycles,
                timezone_name,
                recovery_window,
            )
            recovery_reminder_keys = _recovery_reminder_keys(
                due,
                local_now,
                timezone_name,
                timedelta(minutes=RECOVERY_NOTIFICATION_THRESHOLD_MINUTES),
            )
            if not include_new_due:
                due = []
                prestartup_due = []
                recovery_reminder_keys = set()

        pending_recovery = (
            _recover_stale_pending_email_reminders(
                cursor,
                now_utc,
                startup_at=startup_at,
            )
            if run_type == "automatic"
            else {"count": 0, "failed": 0}
        )
        recovered_pending = pending_recovery["count"]
        recovered_pending_failed = pending_recovery["failed"]
        skipped_reminders = []
        retry_candidates = (
            _get_email_retry_candidates(cursor, local_now, timezone_name)
            if include_retries
            else []
        )
        startup_retry_candidates = []
        startup_retry_ids = set()
        for candidate in retry_candidates:
            candidate_timezone = candidate.get(
                "timezone_snapshot",
                timezone_name,
            )
            if startup_at is not None and _is_scheduled_before_startup(
                _retry_scheduled_datetime(candidate),
                startup_at,
                candidate_timezone,
            ):
                if _mark_retry_skipped(
                    cursor,
                    candidate,
                    PRE_STARTUP_REMINDER_SKIP_REASON,
                ):
                    startup_retry_candidates.append(candidate)
                    startup_retry_ids.add(candidate["reminder_log_id"])
        due_retries = [
            candidate
            for candidate in retry_candidates
            if candidate["reminder_log_id"] not in startup_retry_ids
            if (
                candidate["current_cycle_id"] != candidate["renewal_cycle_id"]
                or candidate.get("item_expired", False)
                or _is_retry_due(candidate, now_utc)
            )
        ]
        reminders_found = (
            len(due)
            + len(missed_due)
            + len(prestartup_due)
            + len(due_retries)
            + len(startup_retry_candidates)
        )
        ineligible_due = [
            (item, rule, reason)
            for item, rule in due
            if (
                reason := (
                    _email_ineligibility_reason(
                        item,
                        email_template,
                        application_email_enabled,
                    )
                    or _email_configuration_reason(item)
                )
            )
        ]
        skip_candidates = [
            (
                item,
                rule,
                _email_overdue_skip_reason(email_recovery_window_minutes),
            )
            for item, rule in missed_due
        ] + (
            [(item, rule, paused_reason) for item, rule in due]
            if paused_reason
            else ineligible_due
        )
        skip_candidates.extend(
            (item, rule, PRE_STARTUP_REMINDER_SKIP_REASON)
            for item, rule in prestartup_due
        )
        _log_stage_duration("Email reminder filtering", filtering_started)

        if (
            run_type == "automatic"
            and not due
            and not due_retries
            and not recovered_pending
            and not startup_retry_candidates
        ):
            needs_skip_records = any(
                (
                    existing_cycles.get(_reminder_status_key(item, rule)) is None
                    or existing_cycles[_reminder_status_key(item, rule)].get("status") != "skipped"
                )
                for item, rule, _ in skip_candidates
            )
            if not needs_skip_records:
                connection.rollback()
                if item_batch_size is not None:
                    return _empty_automatic_batch_result(
                        "Email",
                        items,
                        item_offset,
                        item_batch_size,
                        reminders_found=reminders_found,
                        skipped_reminders=[
                            {
                                "itemId": item["item_record_id"],
                                "itemName": item["item_name"],
                                "ruleName": rule["name"],
                                "reason": reason,
                            }
                            for item, rule, reason in skip_candidates
                        ],
                    )
                return None

        cursor.execute(
            """
            INSERT INTO scheduler_runs (
                run_type, started_at, timezone_snapshot, status,
                triggered_by_admin_id, items_checked, reminders_found
            )
            VALUES (%s, %s, %s, 'running', %s, %s, %s)
            """,
            (
                run_type,
                local_now_naive,
                timezone_name,
                admin_id,
                len(items),
                reminders_found,
            ),
        )
        run_id = cursor.lastrowid

        eligible_reminders = 0
        duplicate_skips = 0
        email_succeeded = 0
        email_failed = recovered_pending_failed
        retry_scheduled = 0
        recovered_notifications = 0
        reservations = []
        reservation_started = monotonic()

        for item, rule, reason in skip_candidates:
            if _is_terminal_skipped_occurrence(
                existing_cycles,
                item,
                rule,
            ):
                continue
            scheduled_at = _scheduled_datetime_for(item, rule)
            if _record_email_processing_status(
                cursor,
                run_id=run_id,
                item=item,
                rule=rule,
                scheduled_at=scheduled_at,
                timezone_name=timezone_name,
                cycle_id=item.get("renewal_cycle_id"),
                status="skipped",
                reason=reason,
            ):
                skipped_reminders.append({
                    "itemId": item["item_record_id"],
                    "itemName": item["item_name"],
                    "ruleName": rule["name"],
                    "reason": reason,
                })
            else:
                duplicate_skips += 1
        skipped_reminders.extend(
            {
                "itemId": candidate["item_record_id"],
                "itemName": candidate["item_name"],
                "ruleName": candidate["rule_name"],
                "reason": PRE_STARTUP_REMINDER_SKIP_REASON,
            }
            for candidate in startup_retry_candidates
        )

        for item, rule in due:
            if (
                run_type == "automatic"
                and len(reservations) >= MAX_AUTOMATIC_REMINDER_BATCH_SIZE
            ):
                break
            if paused_reason:
                continue
            reason = _email_ineligibility_reason(
                item,
                email_template,
                application_email_enabled,
            )
            if reason is None:
                reason = _email_configuration_reason(item)
            if reason:
                continue

            scheduled_at = _scheduled_datetime_for(item, rule)
            interval_text = _reminder_interval_text(
                item,
                rule,
                scheduled_at,
                timezone_name,
            )

            subject_template = email_template.get("subject")
            subject_template = (
                subject_template.strip()
                if isinstance(subject_template, str)
                else ""
            )
            if not subject_template:
                subject_template = "Expiry reminder"
            subject = render_email_template(
                subject_template,
                item,
                subject=subject_template,
                reminder_name=rule["name"],
                reminder_interval=interval_text,
            )
            text_body, html_body = format_email_reminder(
                item,
                subject,
                template_body=email_template.get("body"),
                reminder_name=rule["name"],
                reminder_interval=interval_text,
            )
            email_addresses = item["email_recipient_addresses"]
            message_snapshot = _email_message_snapshot(
                subject,
                text_body,
                html_body,
                pending_email_addresses=email_addresses,
                company_id=item["company_id"],
            )
            email_address = email_addresses[0]
            eligible_reminders += 1
            if _is_item_expired(
                item,
                _scheduler_now_utc(now, timezone_name),
                timezone_name,
            ) and not _is_expiry_occurrence_within_delivery_grace(
                item,
                rule,
                scheduled_at,
                _scheduler_now_utc(now, timezone_name),
                timezone_name,
            ):
                skipped_reminders.append({
                    "itemId": item["item_record_id"],
                    "itemName": item["item_name"],
                    "ruleName": rule["name"],
                    "reason": (
                        "Reminder cancelled because the item expired before "
                        "reservation."
                    ),
                })
                continue
            reservation, skip_reason = _reserve_email_reminder(
                cursor,
                run_id=run_id,
                item=item,
                rule=rule,
                scheduled_at=scheduled_at,
                timezone_name=timezone_name,
                cycle_id=item.get("renewal_cycle_id"),
                email_address=email_address,
                message_snapshot=message_snapshot,
                reserved_at=_scheduler_now_utc(
                    now,
                    timezone_name,
                ).astimezone(zone).replace(tzinfo=None),
                startup_at=startup_at,
            )
            if skip_reason:
                duplicate_skips += 1
                skipped_reminders.append({
                    "itemId": item["item_record_id"],
                    "itemName": item["item_name"],
                    "ruleName": rule["name"],
                    "reason": skip_reason,
                })
                continue
            reservations.append({
                **reservation,
                "scheduled_at": scheduled_at,
                "item": item,
                "rule": rule,
                "email_address": email_address,
                "email_addresses": email_addresses,
                "message_snapshot": message_snapshot,
                "message": {
                    "subject": subject,
                    "text_body": text_body,
                    "html_body": html_body,
                },
                "timezone_name": timezone_name,
                "startup_at": startup_at,
            })

        for candidate in due_retries:
            if (
                run_type == "automatic"
                and len(reservations) >= MAX_AUTOMATIC_REMINDER_BATCH_SIZE
            ):
                break
            if paused_reason:
                skipped_reminders.append({
                    "itemId": candidate["item_record_id"],
                    "itemName": candidate["item_name"],
                    "ruleName": candidate["rule_name"],
                    "reason": paused_reason,
                })
                continue
            message = _decode_email_message_snapshot(
                candidate.get("message_snapshot")
            )
            retry_review_reason = None
            if message is not None and not {
                "pending_email_addresses",
                "company_id",
            }.issubset(message):
                retry_review_reason = (
                    "Retry paused because this legacy message snapshot lacks "
                    "company or per-address delivery data; manual review "
                    "is required."
                )
            elif (
                message is not None
                and message["company_id"] != candidate["company_id"]
            ):
                retry_review_reason = (
                    "Retry paused because the reminder company changed; "
                    "manual review is required."
                )
            if retry_review_reason:
                logger.warning(
                    "Skipping email retry requiring manual review "
                    "(reminder_log_id=%s).",
                    candidate["reminder_log_id"],
                )
                skipped_reminders.append({
                    "itemId": candidate["item_record_id"],
                    "itemName": candidate["item_name"],
                    "ruleName": candidate["rule_name"],
                    "reason": retry_review_reason,
                })
                continue

            current_email_addresses = candidate["current_email_addresses"]
            if (
                message is not None
                and "pending_email_addresses" in message
            ):
                pending_addresses = set(message["pending_email_addresses"])
                current_email_addresses = [
                    address for address in current_email_addresses
                    if address.casefold() in pending_addresses
                ]
            candidate["current_email_addresses"] = current_email_addresses
            item = {
                "item_record_id": candidate["item_record_id"],
                "item_id": candidate["item_id"],
                "item_name": candidate["item_name"],
                "company_id": candidate["company_id"],
                "company_name": candidate["company_name"],
                "expiry_date": candidate["expiry_date"],
                "created_at_timestamp": candidate.get(
                    "created_at_timestamp"
                ),
                "renewal_cycle_id": candidate["renewal_cycle_id"],
                "email_recipient_id": candidate["matched_recipient_id"],
                "email_recipient_addresses": candidate["current_email_addresses"],
                "email_recipient_email": (
                    candidate["current_email_addresses"][0]
                    if candidate["current_email_addresses"]
                    else None
                ),
                "email_recipient_status": candidate["recipient_status"],
                "email_recipient_enabled": candidate["recipient_email_enabled"],
                "email_recipient_employee_id": candidate["employee_id"],
            }
            rule = {
                "id": candidate["reminder_rule_id"],
                "name": candidate["rule_name"],
                "rule_code": candidate.get("rule_code"),
                "interval_unit": candidate.get("interval_unit"),
                "interval_value": candidate.get("interval_value"),
            }
            if _is_scheduled_before_item_schedule_established(
                candidate,
                _retry_scheduled_datetime(candidate),
                candidate.get("timezone_snapshot", timezone_name),
            ):
                reason = PRE_CREATION_REMINDER_SKIP_REASON
                _mark_retry_skipped(cursor, candidate, reason)
                skipped_reminders.append({
                    "itemId": item["item_record_id"],
                    "itemName": item["item_name"],
                    "ruleName": rule["name"],
                    "reason": reason,
                })
                continue
            if _is_scheduled_before_startup(
                _retry_scheduled_datetime(candidate),
                startup_at,
                candidate.get("timezone_snapshot", timezone_name),
            ):
                reason = PRE_STARTUP_REMINDER_SKIP_REASON
                _mark_retry_skipped(cursor, candidate, reason)
                skipped_reminders.append({
                    "itemId": item["item_record_id"],
                    "itemName": item["item_name"],
                    "ruleName": rule["name"],
                    "reason": reason,
                })
                continue
            if _is_item_expired(candidate, local_now, timezone_name):
                reason = "Retry cancelled because the item has expired."
                _mark_email_retry_failed(cursor, candidate, reason)
                skipped_reminders.append({
                    "itemId": item["item_record_id"],
                    "itemName": item["item_name"],
                    "ruleName": rule["name"],
                    "reason": reason,
                })
                continue
            elif _is_overdue_email_rule_on_expiry_date(
                candidate,
                {
                    "interval_unit": candidate["interval_unit"],
                    "interval_value": candidate["interval_value"],
                },
                local_now_naive,
            ):
                reason = (
                    "Retry cancelled because this reminder is overdue on "
                    "the item expiry date."
                )
            elif candidate["current_cycle_id"] != candidate["renewal_cycle_id"]:
                reason = "Retry cancelled because the item renewal cycle changed."
            else:
                reason = _email_ineligibility_reason(
                    item,
                    email_template,
                    application_email_enabled,
                )
                if reason is None:
                    reason = _email_configuration_reason(item)
            if reason is None and message is None:
                reason = "Retry cancelled because the message snapshot is invalid."
            if reason:
                if (
                    reason == EMAIL_COMPANY_CONFIGURATION_UNAVAILABLE
                    or not is_email_delivery_configured(
                        candidate["company_id"]
                    )
                ):
                    skipped_reminders.append({
                        "itemId": item["item_record_id"],
                        "itemName": item["item_name"],
                        "ruleName": rule["name"],
                        "reason": reason,
                    })
                    continue
                if _mark_email_retry_failed(cursor, candidate, reason):
                    email_failed += 1
                skipped_reminders.append({
                    "itemId": item["item_record_id"],
                    "itemName": item["item_name"],
                    "ruleName": rule["name"],
                    "reason": reason,
                })
                continue

            eligible_reminders += 1
            if _is_item_expired(
                candidate,
                _scheduler_now_utc(now, timezone_name),
                timezone_name,
            ):
                reason = "Retry cancelled because the item expired before reservation."
                _mark_email_retry_failed(cursor, candidate, reason)
                skipped_reminders.append({
                    "itemId": item["item_record_id"],
                    "itemName": item["item_name"],
                    "ruleName": rule["name"],
                    "reason": reason,
                })
                continue
            reserved_at = _scheduler_now_utc(
                now,
                candidate["timezone_snapshot"],
            ).astimezone(
                ZoneInfo(candidate["timezone_snapshot"])
            ).replace(tzinfo=None)
            retry_reservation, skip_reason = _reserve_email_retry(
                cursor,
                candidate,
                run_id,
                reserved_at,
                current_utc=_scheduler_now_utc(now, timezone_name),
                timezone_name=timezone_name,
                startup_at=startup_at,
            )
            if skip_reason:
                duplicate_skips += 1
                continue
            reservations.append({
                **retry_reservation,
                "recipient_id": candidate["matched_recipient_id"],
                "scheduled_at": datetime.combine(
                    candidate["scheduled_date"],
                    _as_time(candidate["scheduled_time"]),
                ),
                "item": item,
                "rule": rule,
                "email_address": current_email_addresses[0],
                "email_addresses": current_email_addresses,
                "message_snapshot": candidate["message_snapshot"],
                "message": message,
                "timezone_name": candidate["timezone_snapshot"],
                "expiry_timezone_name": timezone_name,
                "startup_at": startup_at,
            })

        _log_stage_duration("Email reservation/claim", reservation_started)

        connection.commit()

        for reservation in reservations:
            started_at_utc = _scheduler_now_utc(now, reservation["timezone_name"])
            attempted_at = started_at_utc.astimezone(
                ZoneInfo(reservation["timezone_name"])
            ).replace(tzinfo=None)
            delivery_started = monotonic()
            try:
                configuration_error = _get_item_configuration_delivery_error(
                    cursor,
                    reservation,
                    "email",
                )
                latest_item_state = (
                    None
                    if configuration_error
                    else _get_latest_item_schedule_state(
                        cursor,
                        reservation["item"]["item_record_id"],
                    )
                )
                pre_delivery_item = (
                    {
                        **reservation["item"],
                        **latest_item_state,
                    }
                    if latest_item_state is not None
                    else None
                )
                if configuration_error:
                    delivery = {
                        "success": False,
                        "error": configuration_error,
                        "provider_message_id": None,
                        "channel": "email",
                        "delivered_addresses": [],
                        "failed_addresses": [],
                        "retryable_failed_addresses": [],
                    }
                elif pre_delivery_item is None:
                    delivery = {
                        "success": False,
                        "error": {
                            "code": "item_unavailable",
                            "detail": (
                                "Notification cancelled because the item "
                                "no longer exists before provider delivery."
                            ),
                        },
                        "provider_message_id": None,
                        "channel": "email",
                        "delivered_addresses": [],
                        "failed_addresses": reservation["email_addresses"],
                        "retryable_failed_addresses": [],
                    }
                elif _is_reservation_stale_after_schedule_change(
                    pre_delivery_item,
                    reservation,
                    reservation["timezone_name"],
                ):
                    delivery = {
                        "success": False,
                        "error": {
                            "code": "item_configuration_changed",
                            "detail": (
                                "Delivery cancelled because the reminder "
                                "schedule or renewal cycle changed."
                            ),
                        },
                        "provider_message_id": None,
                        "channel": "email",
                        "delivered_addresses": [],
                        "failed_addresses": reservation["email_addresses"],
                        "retryable_failed_addresses": [],
                    }
                elif _is_scheduled_before_item_schedule_established(
                    pre_delivery_item,
                    reservation["scheduled_at"],
                    reservation["timezone_name"],
                ):
                    delivery = {
                        "success": False,
                        "error": {
                            "code": "scheduled_before_creation",
                            "detail": PRE_CREATION_REMINDER_SKIP_REASON,
                        },
                        "provider_message_id": None,
                        "channel": "email",
                        "delivered_addresses": [],
                        "failed_addresses": reservation["email_addresses"],
                        "retryable_failed_addresses": [],
                    }
                elif _is_scheduled_before_startup(
                    reservation["scheduled_at"],
                    reservation.get("startup_at"),
                    reservation["timezone_name"],
                ):
                    delivery = {
                        "success": False,
                        "error": {
                            "code": "scheduled_before_startup",
                            "detail": PRE_STARTUP_REMINDER_SKIP_REASON,
                        },
                        "provider_message_id": None,
                        "channel": "email",
                        "delivered_addresses": [],
                        "failed_addresses": reservation["email_addresses"],
                        "retryable_failed_addresses": [],
                    }
                elif _is_item_expired(
                    pre_delivery_item,
                    _scheduler_now_utc(
                        now,
                        reservation.get(
                            "expiry_timezone_name",
                            reservation["timezone_name"],
                        ),
                    ),
                    reservation.get(
                        "expiry_timezone_name",
                        reservation["timezone_name"],
                    ),
                ) and not _is_expiry_occurrence_within_delivery_grace(
                    pre_delivery_item,
                    reservation["rule"],
                    reservation["scheduled_at"],
                    _scheduler_now_utc(
                        now,
                        reservation.get(
                            "expiry_timezone_name",
                            reservation["timezone_name"],
                        ),
                    ),
                    reservation.get(
                        "expiry_timezone_name",
                        reservation["timezone_name"],
                    ),
                ):
                    delivery = {
                        "success": False,
                        "error": {
                            "code": "item_expired",
                            "detail": ITEM_EXPIRED_BEFORE_DELIVERY,
                        },
                        "provider_message_id": None,
                        "channel": "email",
                        "delivered_addresses": [],
                        "failed_addresses": reservation["email_addresses"],
                        "retryable_failed_addresses": [],
                    }
                else:
                    delivery = send_email_message(
                        {
                            "email_addresses": reservation["email_addresses"],
                            "status": "active",
                            "email_enabled": True,
                            "company_id": reservation["item"]["company_id"],
                        },
                        reservation["message"]["subject"],
                        reservation["message"]["text_body"],
                        reservation["message"].get("html_body"),
                    )
            finally:
                _log_stage_duration("Brevo API delivery", delivery_started)
            completed_at_utc = _scheduler_now_utc(
                now,
                reservation["timezone_name"],
            )
            completed_at = completed_at_utc.astimezone(
                ZoneInfo(reservation["timezone_name"])
            ).replace(tzinfo=None)
            status, _, retry_was_scheduled = _record_email_attempt(
                cursor,
                admin_id=admin_id,
                run_id=run_id,
                reservation=reservation,
                delivery=delivery,
                attempted_at=attempted_at,
                completed_at=completed_at,
            )
            if status == "sent":
                email_succeeded += 1
                if _reminder_status_key(
                    reservation["item"],
                    reservation["rule"],
                ) in recovery_reminder_keys:
                    recovered_notifications += 1
            elif status == "skipped":
                skipped_reminders.append({
                    "itemId": reservation["item"]["item_record_id"],
                    "itemName": reservation["item"]["item_name"],
                    "ruleName": reservation["rule"]["name"],
                    "reason": _email_error_details(
                        delivery.get("error")
                    )[0],
                })
            else:
                email_failed += 1
                if retry_was_scheduled:
                    retry_scheduled += 1
            connection.commit()

        if paused_reason:
            run_status = "paused"
        elif email_failed:
            run_status = "completed_with_failures"
        else:
            run_status = "completed"
        if (
            run_type == "manual"
            or due
            or missed_due
            or due_retries
            or recovered_pending
        ):
            cursor.execute(
                """
                UPDATE scheduler_settings
                SET last_execution_at = %s
                WHERE id = 1
                """,
                (local_now_naive,),
            )
        cursor.execute(
            """
            UPDATE scheduler_runs
            SET completed_at = %s,
                status = %s,
                items_checked = %s,
                reminders_found = %s,
                notifications_processed = %s,
                succeeded = %s,
                failed = %s,
                duplicate_skips = %s,
                error_message = NULL
            WHERE id = %s
            """,
            (
                local_now_naive,
                run_status,
                len(items),
                reminders_found,
                len(reservations) + recovered_pending,
                email_succeeded,
                email_failed,
                duplicate_skips,
                run_id,
            ),
        )
        _record_activity_with_duration(
            cursor,
            admin_id,
            "Scheduler",
            "Email Reminder Delivery Run",
            (
                f"Email delivery run checked {len(items)} items and found "
                f"{reminders_found} due reminders: "
                f"{email_succeeded} sent, {email_failed} failed, "
                f"{len(skipped_reminders)} skipped."
            ),
            entity_type="scheduler_run",
            entity_id=run_id,
            scheduler_run_id=run_id,
            details={
                "delivery_channel": "email",
                "items_checked": len(items),
                "reminders_found": reminders_found,
                "eligible_reminders": eligible_reminders,
                "sent": email_succeeded,
                "failed": email_failed,
                "recovered_pending": recovered_pending,
                "recovery_candidates": len(recovery_reminder_keys),
                "recovered_notifications": recovered_notifications,
                "retry_scheduled": retry_scheduled,
                "skipped": len(skipped_reminders),
                "duplicate_skips": duplicate_skips,
                "application_email_enabled": application_email_enabled,
                "catch_up_window_minutes": email_catch_up_window_minutes,
                "recovery_window_minutes": email_recovery_window_minutes,
                "skipped_reasons": [
                    reminder["reason"]
                    for reminder in skipped_reminders
                ],
                "skipped_reminders": skipped_reminders,
            },
        )
        connection.commit()

        return {
            "id": str(run_id),
            "executionType": (
                "Automatic Email Delivery"
                if run_type == "automatic"
                else "Manual Email Delivery"
            ),
            "executedAt": local_now.isoformat(),
            "timezone": timezone_name,
            "totalItemsChecked": len(items),
            "remindersFound": reminders_found,
            "eligibleReminders": eligible_reminders,
            "notificationsProcessed": len(reservations) + recovered_pending,
            "successfulNotifications": email_succeeded,
            "failedNotifications": email_failed,
            "recoveredPending": recovered_pending,
            "recoveryCandidates": len(recovery_reminder_keys),
            "recoveredNotifications": recovered_notifications,
            "retryScheduled": retry_scheduled,
            "skippedDuplicates": duplicate_skips,
            "skippedReminders": skipped_reminders,
            "executionStatus": run_status.replace("_", " ").title(),
            "notificationsPaused": bool(paused_reason),
            "deliveryEnabled": True,
            "message": (
                f"Email run completed: {email_succeeded} sent, "
                f"{email_failed} failed ({retry_scheduled} retry scheduled), "
                f"{len(skipped_reminders)} skipped."
            ),
            **_scheduler_batch_progress(
                items,
                item_offset,
                item_batch_size,
                len(reservations),
            ),
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()
