import re
from datetime import date

from flask import Blueprint, current_app, jsonify, request

from models.reminder_log_model import (
    REMINDER_LOG_STATUSES,
    ReminderLogDatabaseUnavailableError,
    get_reminder_log,
    get_reminder_log_attempts,
    get_reminder_log_filters,
    get_reminder_logs,
)
from routes.auth import admin_required


reminder_log_bp = Blueprint(
    "reminder_log",
    __name__,
    url_prefix="/api/reminder-logs",
)
POSITIVE_INTEGER = re.compile(r"^[1-9]\d*$")
STATUSES = set(REMINDER_LOG_STATUSES)
CHANNELS = {"email", "sms", "slack"}
MAX_RECORD_ID = 18446744073709551615


def _positive_integer(value, field, maximum=None):
    if not POSITIVE_INTEGER.fullmatch(value):
        raise ValueError(f"{field} must be a positive integer.")
    parsed = int(value)
    if maximum is not None and parsed > maximum:
        raise ValueError(f"{field} is out of range.")
    return parsed


def _date_filter(name):
    value = request.args.get(name, "").strip()
    if not value:
        return None
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError(f"{name} must use YYYY-MM-DD format.")
    try:
        return date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(f"{name} must use YYYY-MM-DD format.") from error


def _database_unavailable():
    return jsonify({
        "success": False,
        "message": "Reminder Log data is temporarily unavailable.",
    }), 503


def _database_error(error):
    current_app.logger.error(
        "Reminder Log request failed (%s).",
        type(error).__name__,
    )
    return jsonify({
        "success": False,
        "message": "Reminder Log data is temporarily unavailable.",
    }), 500


def _validated_filters(*, include_pagination):
    exclude_skipped_value = request.args.get(
        "exclude_skipped",
        "false",
    ).strip().lower()
    if exclude_skipped_value not in {"true", "false"}:
        raise ValueError("exclude_skipped must be true or false.")
    filters = {
        "search": request.args.get("search", "").strip(),
        "status": request.args.get("status", "").strip(),
        "channel": request.args.get("channel", "").strip().lower(),
        "exclude_skipped": exclude_skipped_value == "true",
        "reminder_date_from": _date_filter("reminder_date_from"),
        "reminder_date_to": _date_filter("reminder_date_to"),
        "expiry_date_from": _date_filter("expiry_date_from"),
        "expiry_date_to": _date_filter("expiry_date_to"),
    }
    if include_pagination:
        filters["page"] = _positive_integer(
            request.args.get("page", "1"),
            "page",
            1000000,
        )
        filters["page_size"] = _positive_integer(
            request.args.get("page_size", "20"),
            "page_size",
            100,
        )
    if len(filters["search"]) > 200:
        raise ValueError("search must be 200 characters or fewer.")
    if filters["status"] and filters["status"] not in STATUSES:
        raise ValueError("status is not supported.")
    if filters["channel"] and filters["channel"] not in CHANNELS:
        raise ValueError("channel must be email, sms, or slack.")
    for start_name, end_name in (
        ("reminder_date_from", "reminder_date_to"),
        ("expiry_date_from", "expiry_date_to"),
    ):
        start = filters[start_name]
        end = filters[end_name]
        if start and end and start > end:
            raise ValueError(f"{start_name} must not be after {end_name}.")
    return filters


@reminder_log_bp.get("")
@admin_required
def list_reminder_logs():
    try:
        filters = _validated_filters(include_pagination=True)
        result = get_reminder_logs(filters)
        return jsonify({"success": True, **result}), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except ReminderLogDatabaseUnavailableError:
        return _database_unavailable()
    except Exception as error:
        return _database_error(error)


@reminder_log_bp.get("/filters")
@admin_required
def reminder_log_filters():
    try:
        return jsonify({
            "success": True,
            "filters": get_reminder_log_filters(),
        }), 200
    except ReminderLogDatabaseUnavailableError:
        return _database_unavailable()
    except Exception as error:
        return _database_error(error)


@reminder_log_bp.get("/<record_id>/attempts")
@admin_required
def reminder_log_attempts(record_id):
    try:
        parsed_id = _positive_integer(record_id, "Reminder ID", MAX_RECORD_ID)
        attempts = get_reminder_log_attempts(parsed_id)
        if attempts is None:
            return jsonify({
                "success": False,
                "message": "Reminder record was not found.",
            }), 404
        return jsonify({"success": True, "attempts": attempts}), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except ReminderLogDatabaseUnavailableError:
        return _database_unavailable()
    except Exception as error:
        return _database_error(error)


@reminder_log_bp.get("/<record_id>")
@admin_required
def reminder_log_detail(record_id):
    try:
        parsed_id = _positive_integer(record_id, "Reminder ID", MAX_RECORD_ID)
        record = get_reminder_log(parsed_id)
        if record is None:
            return jsonify({
                "success": False,
                "message": "Reminder record was not found.",
            }), 404
        return jsonify({"success": True, "reminder": record}), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except ReminderLogDatabaseUnavailableError:
        return _database_unavailable()
    except Exception as error:
        return _database_error(error)
