from datetime import date

from flask import Blueprint, current_app, jsonify, request

from models.calendar_model import (
    CalendarDatabaseUnavailableError,
    get_calendar_categories,
    get_calendar_events,
    get_upcoming_calendar_events,
)
from routes.auth import admin_required


calendar_bp = Blueprint("calendar", __name__)


def _parse_date(value, field_name):
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a date in YYYY-MM-DD format.")

    try:
        parsed_date = date.fromisoformat(value)
    except ValueError as error:
        raise ValueError(
            f"{field_name} must be a date in YYYY-MM-DD format."
        ) from error

    if parsed_date.isoformat() != value:
        raise ValueError(f"{field_name} must be a date in YYYY-MM-DD format.")

    return parsed_date.isoformat()


def _parse_event_filters(args):
    filters = {}
    employee_id = args.get("employee_id")
    if employee_id:
        if (
            not employee_id.isdigit()
            or len(employee_id) > 10
            or not 1 <= int(employee_id) <= 2147483647
        ):
            raise ValueError("employee_id must be a positive integer.")
        filters["employee_id"] = int(employee_id)

    category = args.get("category", "").strip()
    if category:
        if len(category) > 100:
            raise ValueError("category must be 100 characters or fewer.")
        filters["category"] = category

    return filters


@calendar_bp.get("/api/calendar/events")
@admin_required
def list_calendar_events():
    try:
        start_date = _parse_date(request.args.get("start_date"), "start_date")
        end_date = _parse_date(request.args.get("end_date"), "end_date")
        if start_date > end_date:
            raise ValueError("start_date cannot be later than end_date.")

        filters = _parse_event_filters(request.args)
        events = get_calendar_events(start_date, end_date, filters)
        return jsonify({"success": True, "events": events}), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except CalendarDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Calendar events are temporarily unavailable.",
        }), 503
    except Exception as error:
        current_app.logger.error(
            "Calendar event retrieval failed (%s).",
            type(error).__name__,
        )
        return jsonify({
            "success": False,
            "message": "Unable to retrieve calendar events.",
        }), 500


@calendar_bp.get("/api/calendar/upcoming")
@admin_required
def list_upcoming_calendar_events():
    try:
        start_date = _parse_date(
            request.args.get("start_date"),
            "start_date",
        )
        events = get_upcoming_calendar_events(start_date)
        return jsonify({"success": True, "events": events}), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except CalendarDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Upcoming calendar events are temporarily unavailable.",
        }), 503
    except Exception as error:
        current_app.logger.error(
            "Upcoming calendar event retrieval failed (%s).",
            type(error).__name__,
        )
        return jsonify({
            "success": False,
            "message": "Unable to retrieve upcoming calendar events.",
        }), 500


@calendar_bp.get("/api/calendar/filters")
@admin_required
def list_calendar_filters():
    try:
        categories = get_calendar_categories()
        return jsonify({"success": True, "categories": categories}), 200
    except CalendarDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Calendar filters are temporarily unavailable.",
        }), 503
    except Exception as error:
        current_app.logger.error(
            "Calendar filter retrieval failed (%s).",
            type(error).__name__,
        )
        return jsonify({
            "success": False,
            "message": "Unable to retrieve calendar filters.",
        }), 500
