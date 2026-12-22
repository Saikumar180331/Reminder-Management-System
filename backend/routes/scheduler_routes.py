import re
from datetime import date

from flask import Blueprint, current_app, jsonify, request, session

from models.scheduler_model import (
    SchedulerDatabaseUnavailableError,
    SchedulerRecordNotFoundError,
    SCHEDULER_POLL_INTERVAL_SECONDS,
    SlackDeliveryDisabledError,
    get_scheduler_history,
    get_scheduler_run,
    get_scheduler_status,
    get_upcoming_reminders,
    run_safe_scheduler,
    run_slack_scheduler,
)
from models.slack_service import get_slack_configuration
from routes.auth import admin_required


scheduler_bp = Blueprint("scheduler", __name__, url_prefix="/api/scheduler")
POSITIVE_INTEGER = re.compile(r"^[1-9]\d*$")
SCHEDULER_STATUSES = {
    "running",
    "completed",
    "completed_with_failures",
    "failed",
    "paused",
}
CHANNELS = {"email", "sms", "slack"}


def _pagination():
    page_text = request.args.get("page", "1")
    page_size_text = request.args.get("page_size", "10")
    if not POSITIVE_INTEGER.fullmatch(page_text):
        raise ValueError("page must be a positive integer.")
    if not POSITIVE_INTEGER.fullmatch(page_size_text):
        raise ValueError("page_size must be a positive integer.")
    page = int(page_text)
    page_size = int(page_size_text)
    if page > 1000000:
        raise ValueError("page is out of range.")
    if page_size > 100:
        raise ValueError("page_size must not exceed 100.")
    return page, page_size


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


def _error_response(error):
    current_app.logger.exception(
        "Scheduler request failed (%s).",
        type(error).__name__,
    )
    return jsonify({
        "success": False,
        "message": "Scheduler data is temporarily unavailable.",
    }), 500


@scheduler_bp.get("")
@scheduler_bp.get("/status")
@admin_required
def scheduler_status():
    try:
        status = dict(get_scheduler_status())
        status.update({
            "execution_mode": "continuous",
            "poll_interval_seconds": SCHEDULER_POLL_INTERVAL_SECONDS,
            "background_scheduler_enabled": bool(
                current_app.config["BACKGROUND_SCHEDULER_ENABLED"]
            ),
            "slack_delivery_enabled": get_slack_configuration().enabled,
        })
        return jsonify({"success": True, "status": status}), 200
    except SchedulerDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Scheduler data is temporarily unavailable.",
        }), 503
    except SchedulerRecordNotFoundError:
        return jsonify({
            "success": False,
            "message": "Scheduler settings were not found.",
        }), 404
    except Exception as error:
        return _error_response(error)


@scheduler_bp.get("/history")
@admin_required
def scheduler_history():
    try:
        page, page_size = _pagination()
        start_date = _date_filter("start_date")
        end_date = _date_filter("end_date")
        if start_date and end_date and start_date > end_date:
            raise ValueError("start_date must not be after end_date.")
        status = request.args.get("status", "").strip()
        search = request.args.get("search", "").strip()
        if status and status not in SCHEDULER_STATUSES:
            raise ValueError("status is not supported.")
        if len(search) > 200:
            raise ValueError("search must be 200 characters or fewer.")

        result = get_scheduler_history({
            "page": page,
            "page_size": page_size,
            "start_date": start_date,
            "end_date": end_date,
            "status": status or None,
            "search": search,
        })
        return jsonify({"success": True, **result}), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except SchedulerDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Scheduler history is temporarily unavailable.",
        }), 503
    except Exception as error:
        return _error_response(error)


@scheduler_bp.get("/history/<run_id>")
@admin_required
def scheduler_run_detail(run_id):
    if not POSITIVE_INTEGER.fullmatch(run_id):
        return jsonify({
            "success": False,
            "message": "Execution ID must be a positive integer.",
        }), 400
    try:
        run = get_scheduler_run(int(run_id))
        if run is None:
            return jsonify({
                "success": False,
                "message": "Scheduler execution was not found.",
            }), 404
        return jsonify({"success": True, "execution": run}), 200
    except SchedulerDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Scheduler history is temporarily unavailable.",
        }), 503
    except Exception as error:
        return _error_response(error)


@scheduler_bp.get("/upcoming")
@admin_required
def upcoming_reminders():
    try:
        page, page_size = _pagination()
        start_date = _date_filter("start_date")
        end_date = _date_filter("end_date")
        if start_date and end_date and start_date > end_date:
            raise ValueError("start_date must not be after end_date.")
        channel = request.args.get("channel", "").strip().lower()
        if channel and channel not in CHANNELS:
            raise ValueError("channel must be email, sms, or slack.")
        search = request.args.get("search", "").strip()
        if len(search) > 200:
            raise ValueError("search must be 200 characters or fewer.")

        result = get_upcoming_reminders({
            "page": page,
            "page_size": page_size,
            "start_date": start_date,
            "end_date": end_date,
            "channel": channel or None,
            "search": search,
        })
        return jsonify({"success": True, **result}), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except SchedulerDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Upcoming reminders are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _error_response(error)


@scheduler_bp.get("/upcoming/<int:item_record_id>/<rule_code>")
@admin_required
def upcoming_reminder_detail(item_record_id, rule_code):
    if not 1 <= item_record_id <= 2147483647:
        return jsonify({
            "success": False,
            "message": "Item ID is out of range.",
        }), 400
    if len(rule_code) > 50 or not re.fullmatch(r"[A-Z0-9_]{1,50}", rule_code):
        return jsonify({
            "success": False,
            "message": "Reminder rule ID is invalid.",
        }), 400
    try:
        result = get_upcoming_reminders({
            "page": 1,
            "page_size": 1,
            "start_date": None,
            "end_date": None,
            "channel": None,
            "search": "",
            "item_record_id": item_record_id,
            "rule_code": rule_code,
        })
        reminder = result["records"][0] if result["records"] else None
        if reminder is None:
            return jsonify({
                "success": False,
                "message": "Upcoming reminder was not found.",
            }), 404
        return jsonify({"success": True, "reminder": reminder}), 200
    except SchedulerDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Upcoming reminders are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _error_response(error)


@scheduler_bp.post("/run")
@admin_required
def run_scheduler():
    try:
        execution = run_safe_scheduler(
            session["admin_id"],
            startup_at=current_app.config.get("SCHEDULER_STARTUP_AT_UTC"),
        )
        return jsonify({
            "success": True,
            "message": execution["message"],
            "execution": execution,
        }), 200
    except SchedulerDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Scheduler execution is temporarily unavailable.",
        }), 503
    except SchedulerRecordNotFoundError:
        return jsonify({
            "success": False,
            "message": "Scheduler settings were not found.",
        }), 404
    except Exception as error:
        return _error_response(error)


@scheduler_bp.post("/run-slack")
@admin_required
def run_slack_reminders():
    if request.get_json(silent=True) != {"confirm": True}:
        return jsonify({
            "success": False,
            "message": "Explicit confirmation is required to send Slack reminders.",
        }), 400
    try:
        execution = run_slack_scheduler(
            session["admin_id"],
            startup_at=current_app.config.get("SCHEDULER_STARTUP_AT_UTC"),
        )
        return jsonify({
            "success": True,
            "message": execution["message"],
            "execution": execution,
        }), 200
    except SlackDeliveryDisabledError as error:
        return jsonify({
            "success": False,
            "message": str(error),
        }), 409
    except SchedulerDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Scheduler execution is temporarily unavailable.",
        }), 503
    except SchedulerRecordNotFoundError:
        return jsonify({
            "success": False,
            "message": "Scheduler settings were not found.",
        }), 404
    except Exception as error:
        return _error_response(error)
