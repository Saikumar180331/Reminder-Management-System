from datetime import date, time

from flask import Blueprint, current_app, jsonify, request, session

from models.date_time_utils import parse_local_datetime
from models.item_model import (
    CompanyNotFoundError,
    DatabaseUnavailableError,
    DuplicateItemIdError,
    EmployeeNotFoundError,
    add_item,
    delete_item,
    get_all_items,
    get_item_by_id,
    update_item,
)
from routes.auth import admin_required


item_bp = Blueprint("item", __name__)
VALID_EXPIRY_STATUSES = {
    "active": "Active",
    "upcoming": "Upcoming",
    "expiring soon": "Expiring Soon",
    "expired": "Expired",
}
VALID_REMINDER_RULE_CODES = {
    "6_MONTHS",
    "5_MONTHS",
    "4_MONTHS",
    "3_MONTHS",
    "2_MONTHS",
    "1_MONTH",
    "DAILY",
    "EXPIRY_DAY",
}
VALID_REMINDER_CHANNELS = {"email", "slack"}
MAX_RECIPIENT_ID = 18446744073709551615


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

    return parsed_date


def _parse_employee_id(value):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError("employee_id must be a positive integer.")

    if isinstance(value, int):
        employee_id = value
    elif isinstance(value, str) and value.strip().isdigit():
        employee_id = int(value.strip())
    else:
        raise ValueError("employee_id must be a positive integer.")

    if not 1 <= employee_id <= 2147483647:
        raise ValueError("employee_id must be a positive integer.")

    return employee_id


def _parse_company_id(value):
    if isinstance(value, bool):
        raise ValueError("company_id must be a positive integer.")

    if isinstance(value, int):
        company_id = value
    elif isinstance(value, str) and value.strip().isdigit():
        company_id = int(value.strip())
    else:
        raise ValueError("company_id must be a positive integer.")

    if not 1 <= company_id <= 2147483647:
        raise ValueError("company_id must be a positive integer.")
    return company_id


def _parse_reminder_configuration(payload):
    fields = {
        "reminder_rule_codes",
        "reminder_time",
        "notification_channels",
        "recipient_ids",
    }
    provided = fields & payload.keys()
    if not provided:
        return None

    configuration = {}
    if "reminder_rule_codes" in provided:
        value = payload["reminder_rule_codes"]
        if not isinstance(value, list) or any(
            not isinstance(code, str) or code not in VALID_REMINDER_RULE_CODES
            for code in value
        ):
            raise ValueError(
                "reminder_rule_codes must contain supported reminder rule codes."
            )
        if len(value) != len(set(value)):
            raise ValueError("reminder_rule_codes must not contain duplicates.")
        configuration["reminder_rule_codes"] = value

    if "reminder_time" in provided:
        value = payload["reminder_time"]
        if value in (None, ""):
            configuration["reminder_time"] = None
        elif not isinstance(value, str):
            raise ValueError("reminder_time must be a time in HH:MM format.")
        else:
            try:
                parsed_time = time.fromisoformat(value)
            except ValueError as error:
                raise ValueError(
                    "reminder_time must be a time in HH:MM or HH:MM:SS format."
                ) from error
            if parsed_time.tzinfo is not None:
                raise ValueError("reminder_time cannot include a timezone.")
            configuration["reminder_time"] = parsed_time.isoformat()

    if "notification_channels" in provided:
        value = payload["notification_channels"]
        if not isinstance(value, list) or any(
            not isinstance(channel, str)
            or channel not in VALID_REMINDER_CHANNELS
            for channel in value
        ):
            raise ValueError(
                "notification_channels may contain only email and slack."
            )
        if len(value) != len(set(value)):
            raise ValueError("notification_channels must not contain duplicates.")
        configuration["notification_channels"] = value

    if "recipient_ids" in provided:
        value = payload["recipient_ids"]
        if not isinstance(value, list):
            raise ValueError("recipient_ids must be an array.")
        parsed_ids = []
        seen_ids = set()
        for recipient_id in value:
            if isinstance(recipient_id, bool):
                raise ValueError("recipient_ids must contain positive integer IDs.")
            if isinstance(recipient_id, int):
                parsed_id = recipient_id
            elif (
                isinstance(recipient_id, str)
                and recipient_id.strip().isascii()
                and recipient_id.strip().isdecimal()
            ):
                parsed_id = int(recipient_id.strip())
            else:
                raise ValueError("recipient_ids must contain positive integer IDs.")
            if not 1 <= parsed_id <= MAX_RECIPIENT_ID:
                raise ValueError("recipient_ids must contain positive integer IDs.")
            if parsed_id in seen_ids:
                raise ValueError("recipient_ids must not contain duplicates.")
            seen_ids.add(parsed_id)
            parsed_ids.append(parsed_id)
        configuration["recipient_ids"] = parsed_ids
    return configuration


def _validate_item_payload(payload, allow_item_code=False):
    if not isinstance(payload, dict):
        raise ValueError("A JSON object is required.")

    item_name = payload.get("item_name")
    category = payload.get("category")
    if not isinstance(item_name, str) or not item_name.strip():
        raise ValueError("item_name is required.")
    if len(item_name.strip()) > 150:
        raise ValueError("item_name must be 150 characters or fewer.")
    if not isinstance(category, str) or not category.strip():
        raise ValueError("category is required.")
    if len(category.strip()) > 100:
        raise ValueError("category must be 100 characters or fewer.")

    company_id = _parse_company_id(payload.get("company_id"))
    employee_id = _parse_employee_id(payload.get("employee_id"))
    issue_date = parse_local_datetime(payload.get("issue_date"), "issue_date")
    expiry_date = parse_local_datetime(payload.get("expiry_date"), "expiry_date")
    if expiry_date < issue_date:
        raise ValueError("expiry_date cannot be earlier than issue_date.")

    item_data = {
        "item_name": item_name.strip(),
        "category": category.strip(),
        "company_id": company_id,
        "employee_id": employee_id,
        "issue_date": issue_date,
        "expiry_date": expiry_date,
    }
    reminder_configuration = _parse_reminder_configuration(payload)
    if reminder_configuration is not None:
        item_data["reminder_configuration"] = reminder_configuration

    if allow_item_code and "item_id" in payload:
        item_code = payload.get("item_id")
        if not isinstance(item_code, str) or not item_code.strip():
            raise ValueError("item_id must be a non-empty string.")
        if len(item_code.strip()) > 50:
            raise ValueError("item_id must be 50 characters or fewer.")
        item_data["item_code"] = item_code.strip()

    return item_data


def _parse_filters(args):
    filters = {}
    length_limits = {
        "search": 200,
        "item_id": 50,
        "item_name": 150,
        "category": 100,
        "employee": 150,
    }

    for field, max_length in length_limits.items():
        value = args.get(field, "").strip()
        if value:
            if len(value) > max_length:
                raise ValueError(
                    f"{field} must be {max_length} characters or fewer."
                )
            filters[field] = value

    employee_id = args.get("employee_id")
    if employee_id:
        filters["employee_id"] = _parse_employee_id(employee_id)

    company_id = args.get("company_id")
    if company_id:
        filters["company_id"] = _parse_company_id(company_id)

    for field in ("expiry_date", "expiry_from", "expiry_to"):
        value = args.get(field)
        if value:
            filters[field] = _parse_date(value, field)

    if (
        filters.get("expiry_from")
        and filters.get("expiry_to")
        and filters["expiry_from"] > filters["expiry_to"]
    ):
        raise ValueError("expiry_from cannot be later than expiry_to.")

    raw_status = (
        args.get("expiry_status") or args.get("status", "")
    ).strip()
    if raw_status:
        status = VALID_EXPIRY_STATUSES.get(raw_status.lower())
        if status is None:
            raise ValueError(
                "expiry_status must be Active, Upcoming, Expiring Soon, or Expired."
            )
        filters["expiry_status"] = status

    return filters


def _database_error(operation, error):
    current_app.logger.error(
        "Item %s failed (%s, database code %s).",
        operation,
        type(error).__name__,
        getattr(error, "errno", None),
    )
    return jsonify({
        "success": False,
        "message": f"Unable to {operation} item data.",
    }), 500


@item_bp.get("/api/items")
@admin_required
def list_items():
    try:
        return jsonify(get_all_items(_parse_filters(request.args))), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except DatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Items are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("retrieve", error)


@item_bp.get("/api/items/<item_id>")
@admin_required
def get_item(item_id):
    if not item_id.isascii() or not item_id.isdecimal():
        return jsonify({
            "success": False,
            "message": "Item ID must be a positive integer.",
        }), 400

    item_id = int(item_id)
    if not 1 <= item_id <= 2147483647:
        return jsonify({
            "success": False,
            "message": "Item ID must be a positive integer.",
        }), 400

    try:
        item = get_item_by_id(item_id)
        if item is None:
            return jsonify({
                "success": False,
                "message": "Item not found.",
            }), 404
        return jsonify(item), 200
    except DatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Items are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("retrieve", error)


@item_bp.post("/api/items")
@admin_required
def create_item():
    try:
        item_data = _validate_item_payload(
            request.get_json(silent=True),
            allow_item_code=True,
        )
        item = add_item(
            **item_data,
            admin_id=session.get("admin_id"),
        )
        return jsonify({
            "success": True,
            "message": "Item added successfully.",
            "item": item,
        }), 201
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except EmployeeNotFoundError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except CompanyNotFoundError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except DuplicateItemIdError as error:
        return jsonify({"success": False, "message": str(error)}), 409
    except DatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Items are temporarily unavailable.",
        }), 503
    except Exception as error:
        current_app.logger.error(
            "Item add failed (%s, database code %s): %s.",
            type(error).__name__,
            getattr(error, "errno", None),
            str(error),
        )
        return jsonify({
            "success": False,
            "message": "Unable to add item data.",
        }), 500


@item_bp.put("/api/items/<int:item_id>")
@admin_required
def edit_item(item_id):
    try:
        item_data = _validate_item_payload(request.get_json(silent=True))
        item = update_item(
            item_id,
            **item_data,
            admin_id=session.get("admin_id"),
        )
        if item is None:
            return jsonify({
                "success": False,
                "message": "Item not found.",
            }), 404
        return jsonify({
            "success": True,
            "message": "Item updated successfully.",
            "item": item,
        }), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except EmployeeNotFoundError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except CompanyNotFoundError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except DatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Items are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("update", error)


@item_bp.delete("/api/items/<int:item_id>")
@admin_required
def remove_item(item_id):
    try:
        if not delete_item(
            item_id,
            admin_id=session.get("admin_id"),
        ):
            return jsonify({
                "success": False,
                "message": "Item not found.",
            }), 404
        return jsonify({
            "success": True,
            "message": "Item deleted successfully.",
        }), 200
    except DatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Items are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("delete", error)