import re
from datetime import date

from flask import Blueprint, current_app, jsonify, request

from models.activity_log_model import (
    ActivityLogConfigurationError,
    ActivityLogDatabaseUnavailableError,
    ActivityLogExportTooLargeError,
    ActivityLogQueryError,
    export_activity_logs,
    get_activity_log_by_id,
    get_activity_log_filter_options,
    get_activity_log_page,
    reset_activity_logs,
)
from routes.auth import admin_required


activity_log_bp = Blueprint("activity_log", __name__)
MAX_PAGE_SIZE = 100


def _parse_filters(args):
    filters = {}
    for key, maximum in (("search", 200), ("category", 40), ("action", 100)):
        value = args.get(key, "").strip()
        if len(value) > maximum:
            raise ValueError(f"{key} must be {maximum} characters or fewer.")
        if value:
            filters[key] = value

    for key in ("start_date", "end_date"):
        value = args.get(key, "").strip()
        if not value:
            continue
        try:
            filters[key] = date.fromisoformat(value)
        except ValueError as error:
            raise ValueError(f"{key} must be a valid YYYY-MM-DD date.") from error

    if (
        filters.get("start_date") is not None
        and filters.get("end_date") is not None
        and filters["start_date"] > filters["end_date"]
    ):
        raise ValueError("start_date must be on or before end_date.")

    return filters


def _parse_positive_integer(value, field, default, maximum=None):
    if value is None:
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{field} must be a positive integer.") from error
    if parsed < 1 or (maximum is not None and parsed > maximum):
        if maximum is not None:
            raise ValueError(f"{field} must be between 1 and {maximum}.")
        raise ValueError(f"{field} must be a positive integer.")
    return parsed


def _database_error(operation, error):
    database_error = (
        error.database_error
        if isinstance(error, ActivityLogQueryError)
        else error
    )
    message = getattr(database_error, "msg", None)
    if isinstance(message, str):
        message = re.sub(r"'[^']*'|\"[^\"]*\"", "[redacted]", message)
        message = re.sub(
            r"(?i)\b(password|passphrase|secret|token|api[_-]?key)\b\s*[:=]\s*\S+",
            r"\1=[redacted]",
            message,
        )[:300]
    else:
        message = "No safe database error message available."
    current_app.logger.error(
        "Activity Log %s failed (%s, database code %s, SQL state %s, "
        "statement %s): %s",
        operation,
        type(database_error).__name__,
        getattr(database_error, "errno", None),
        getattr(database_error, "sqlstate", None),
        (
            error.operation
            if isinstance(error, ActivityLogQueryError)
            else "unknown"
        ),
        message,
    )
    return jsonify({
        "success": False,
        "message": "Activity Log data is temporarily unavailable.",
    }), 500


@activity_log_bp.get("/api/activity-logs")
@admin_required
def list_activity_logs():
    try:
        filters = _parse_filters(request.args)
        page = _parse_positive_integer(request.args.get("page"), "page", 1)
        page_size = _parse_positive_integer(
            request.args.get("page_size"),
            "page_size",
            10,
            MAX_PAGE_SIZE,
        )
        records, total, total_records = get_activity_log_page(
            filters,
            page,
            page_size,
        )
        return jsonify({
            "success": True,
            "records": records,
            "pagination": {
                "page": page,
                "page_size": page_size,
                "total": total,
                "total_records": total_records,
                "total_pages": max(1, (total + page_size - 1) // page_size),
            },
        }), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except ActivityLogDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Activity Log data is temporarily unavailable.",
        }), 503
    except ActivityLogConfigurationError as error:
        current_app.logger.error("Activity Log configuration error: %s", error)
        return jsonify({
            "success": False,
            "message": "Activity Log settings are unavailable.",
        }), 503
    except Exception as error:
        return _database_error("retrieval", error)


@activity_log_bp.get("/api/activity-logs/filters")
@admin_required
def activity_log_filters():
    try:
        return jsonify({
            "success": True,
            **get_activity_log_filter_options(),
        }), 200
    except ActivityLogDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Activity Log filters are temporarily unavailable.",
        }), 503
    except ActivityLogConfigurationError as error:
        current_app.logger.error("Activity Log configuration error: %s", error)
        return jsonify({
            "success": False,
            "message": "Activity Log settings are unavailable.",
        }), 503
    except Exception as error:
        return _database_error("filter retrieval", error)


@activity_log_bp.get("/api/activity-logs/export")
@admin_required
def export_activity_log_records():
    try:
        records = export_activity_logs(_parse_filters(request.args))
        return jsonify({
            "success": True,
            "records": records,
            "total": len(records),
        }), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except ActivityLogExportTooLargeError:
        return jsonify({
            "success": False,
            "message": (
                "CSV export is limited to 10,000 records. Narrow the filters "
                "and try again."
            ),
        }), 413
    except ActivityLogDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Activity Log data is temporarily unavailable.",
        }), 503
    except ActivityLogConfigurationError as error:
        current_app.logger.error("Activity Log configuration error: %s", error)
        return jsonify({
            "success": False,
            "message": "Activity Log settings are unavailable.",
        }), 503
    except Exception as error:
        return _database_error("export", error)


@activity_log_bp.delete("/api/activity-logs")
@admin_required
def reset_activity_log_records():
    try:
        deleted_count = reset_activity_logs()
        return jsonify({
            "success": True,
            "message": "Activity Log reset successfully.",
            "deleted_count": deleted_count,
        }), 200
    except ActivityLogDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Activity Log data is temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("reset", error)


@activity_log_bp.get("/api/activity-logs/<record_id>")
@admin_required
def activity_log_details(record_id):
    prefix, separator, numeric_id = record_id.partition("-")
    if (
        not separator
        or prefix not in {"A", "R"}
        or not numeric_id.isdigit()
        or int(numeric_id) < 1
    ):
        return jsonify({
            "success": False,
            "message": "Activity record not found.",
        }), 404

    try:
        record = get_activity_log_by_id(record_id)
        if record is None:
            return jsonify({
                "success": False,
                "message": "Activity record not found.",
            }), 404
        return jsonify({"success": True, "record": record}), 200
    except ActivityLogDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Activity Log data is temporarily unavailable.",
        }), 503
    except ActivityLogConfigurationError as error:
        current_app.logger.error("Activity Log configuration error: %s", error)
        return jsonify({
            "success": False,
            "message": "Activity Log settings are unavailable.",
        }), 503
    except Exception as error:
        return _database_error("detail retrieval", error)
