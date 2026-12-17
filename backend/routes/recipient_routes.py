from email.errors import HeaderParseError
from email.headerregistry import Address

from flask import Blueprint, current_app, jsonify, request, session

from models.recipient_model import (
    CompanyNotFoundError,
    DatabaseUnavailableError,
    DuplicateRecipientError,
    InactiveCompanyError,
    InvalidCompanyEmailSelectionError,
    EmployeeNotFoundError,
    ItemCompanyMismatchError,
    ItemNotFoundError,
    RecipientInUseError,
    create_recipient,
    delete_recipient,
    get_all_recipients,
    get_available_employees,
    get_recipient_by_id,
    update_recipient,
)
from routes.auth import admin_required


recipient_bp = Blueprint("recipient", __name__)
BOOLEAN_FIELDS = ("email_enabled", "sms_enabled", "slack_enabled")
TEXT_FIELDS = {
    "email": 254,
    "slack_user_id": 100,
    "slack_channel": 100,
}
UPDATE_FIELDS = set(BOOLEAN_FIELDS) | set(TEXT_FIELDS) | {"status"}
ASSOCIATION_FIELDS = {"company_id", "item_record_id"}
COMPANY_EMAIL_IDS_FIELD = "company_email_ids"
UPDATE_FIELDS |= ASSOCIATION_FIELDS | {"employee_id", COMPANY_EMAIL_IDS_FIELD}
CREATE_FIELDS = UPDATE_FIELDS
COMPANY_EMAIL_ID_MAX = 18446744073709551615
CHANNELS = {
    "email": "Email",
    "sms": "SMS",
    "slack": "Slack",
}


def _reject_unknown_fields(payload, allowed_fields):
    unknown_fields = set(payload) - allowed_fields
    if unknown_fields:
        field_names = ", ".join(sorted(unknown_fields))
        raise ValueError(f"Unsupported field(s): {field_names}.")


def _parse_id(value, field_name, *, optional=False):
    if optional and value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"{field_name} must be a positive integer.")

    if isinstance(value, int):
        parsed_id = value
    elif isinstance(value, str) and value.strip().isascii() and value.strip().isdecimal():
        parsed_id = int(value.strip())
    else:
        raise ValueError(f"{field_name} must be a positive integer.")

    if not 1 <= parsed_id <= 2147483647:
        raise ValueError(f"{field_name} must be a positive integer.")
    return parsed_id


def _parse_company_email_ids(value):
    if not isinstance(value, list):
        raise ValueError("company_email_ids must be a list.")

    parsed_ids = []
    seen_ids = set()
    for value_id in value:
        if isinstance(value_id, bool):
            raise ValueError("company_email_ids must contain positive integer IDs.")
        if isinstance(value_id, int):
            normalized_id = str(value_id)
        elif (
            isinstance(value_id, str)
            and value_id
            and value_id.isascii()
            and value_id.isdecimal()
        ):
            normalized_id = value_id
        else:
            raise ValueError("company_email_ids must contain positive integer IDs.")

        parsed_id = int(normalized_id)
        if not 1 <= parsed_id <= COMPANY_EMAIL_ID_MAX:
            raise ValueError("company_email_ids must contain positive integer IDs.")
        normalized_id = str(parsed_id)
        if normalized_id in seen_ids:
            raise ValueError("company_email_ids must not contain duplicates.")
        seen_ids.add(normalized_id)
        parsed_ids.append(normalized_id)
    return parsed_ids


def _parse_boolean_fields(payload, fields):
    parsed = {}
    for field in BOOLEAN_FIELDS:
        if field in fields:
            value = payload[field]
            if not isinstance(value, bool):
                raise ValueError(f"{field} must be a boolean value.")
            parsed[field] = value
    return parsed


def _parse_text_fields(payload, fields):
    parsed = {}
    for field, max_length in TEXT_FIELDS.items():
        if field not in fields:
            continue

        value = payload[field]
        if value is not None and not isinstance(value, str):
            raise ValueError(f"{field} must be a string or null.")
        value = value.strip() if isinstance(value, str) else None
        if value == "":
            value = None
        if value is not None and len(value) > max_length:
            raise ValueError(f"{field} must be {max_length} characters or fewer.")
        if field == "email" and value is not None:
            try:
                parsed_address = Address(addr_spec=value)
            except (HeaderParseError, ValueError):
                raise ValueError("email must be a valid email address.") from None
            if parsed_address.addr_spec != value:
                raise ValueError("email must be a valid email address.")
        parsed[field] = value
    return parsed


def _validate_email_channel(
    email_enabled,
    company_email_ids=None,
    existing_company_email_ids=None,
):
    effective_ids = (
        company_email_ids
        if company_email_ids is not None
        else existing_company_email_ids
    )
    if email_enabled and not effective_ids:
        raise ValueError(
            "At least one company email address is required when "
            "the email channel is enabled."
        )


def _parse_status(payload, fields):
    if "status" not in fields:
        return {}

    status = payload["status"]
    if not isinstance(status, str) or status.strip().lower() not in {
        "active",
        "inactive",
    }:
        raise ValueError("status must be either 'active' or 'inactive'.")
    return {"status": status.strip().lower()}


def _validate_create_payload(payload):
    if not isinstance(payload, dict):
        raise ValueError("A JSON object is required.")
    _reject_unknown_fields(payload, CREATE_FIELDS)

    for field in ("company_id", "item_record_id"):
        if field not in payload:
            raise ValueError(f"{field} is required.")

    fields = set(payload)
    values = {}
    values.update(_parse_boolean_fields(payload, fields))
    values.update(_parse_text_fields(payload, fields))
    values.update(_parse_status(payload, fields))
    values["company_id"] = _parse_id(payload["company_id"], "company_id")
    values["item_record_id"] = _parse_id(
        payload["item_record_id"],
        "item_record_id",
    )
    if COMPANY_EMAIL_IDS_FIELD in fields:
        values[COMPANY_EMAIL_IDS_FIELD] = _parse_company_email_ids(
            payload[COMPANY_EMAIL_IDS_FIELD]
        )
    _validate_email_channel(
        values.get("email_enabled", True),
        values.get(COMPANY_EMAIL_IDS_FIELD),
    )
    employee_id = _parse_id(
        payload.get("employee_id"),
        "employee_id",
        optional=True,
    )
    return values, employee_id


def _validate_update_payload(payload):
    if not isinstance(payload, dict):
        raise ValueError("A JSON object is required.")
    _reject_unknown_fields(payload, UPDATE_FIELDS)
    if not payload:
        raise ValueError("At least one recipient field must be provided.")

    fields = set(payload)
    has_company = "company_id" in fields
    has_item = "item_record_id" in fields
    if has_company != has_item:
        raise ValueError("company_id and item_record_id must be provided together.")

    values = {}
    values.update(_parse_boolean_fields(payload, fields))
    values.update(_parse_text_fields(payload, fields))
    values.update(_parse_status(payload, fields))
    if has_company:
        values["company_id"] = _parse_id(payload["company_id"], "company_id")
        values["item_record_id"] = _parse_id(
            payload["item_record_id"],
            "item_record_id",
        )
    if "employee_id" in fields:
        values["employee_id"] = _parse_id(
            payload["employee_id"],
            "employee_id",
            optional=True,
        )
    if COMPANY_EMAIL_IDS_FIELD in fields:
        values[COMPANY_EMAIL_IDS_FIELD] = _parse_company_email_ids(
            payload[COMPANY_EMAIL_IDS_FIELD]
        )
    return values


def _parse_filters(args):
    filters = {}
    search = args.get("search", "").strip()
    if search:
        if len(search) > 200:
            raise ValueError("search must be 200 characters or fewer.")
        filters["search"] = search

    channel = args.get("channel", "").strip().lower()
    if channel:
        if channel not in CHANNELS:
            raise ValueError("channel must be email, sms, or slack.")
        filters["channel"] = channel

    status = args.get("status", "").strip().lower()
    if status:
        if status not in {"active", "inactive"}:
            raise ValueError("status must be active or inactive.")
        filters["status"] = status

    return filters


def _database_error(operation, error):
    current_app.logger.error(
        "Recipient %s failed (%s, database code %s).",
        operation,
        type(error).__name__,
        getattr(error, "errno", None),
    )
    return jsonify({
        "success": False,
        "message": f"Unable to {operation} recipient data.",
    }), 500


@recipient_bp.get("/api/recipients")
@admin_required
def list_recipients():
    try:
        return jsonify(get_all_recipients(_parse_filters(request.args))), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except DatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Recipients are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("retrieve", error)


@recipient_bp.get("/api/recipients/available-employees")
@admin_required
def list_available_employees():
    try:
        return jsonify(get_available_employees()), 200
    except DatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Employees are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("retrieve available employee", error)


@recipient_bp.post("/api/recipients")
@admin_required
def create_recipient_route():
    try:
        fields, employee_id = _validate_create_payload(
            request.get_json(silent=True)
        )
        recipient = create_recipient(
            fields["company_id"],
            fields["item_record_id"],
            employee_id,
            fields,
            admin_id=session.get("admin_id"),
        )
        return jsonify({
            "success": True,
            "message": "Recipient added successfully.",
            "recipient": recipient,
        }), 201
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except EmployeeNotFoundError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except (
        CompanyNotFoundError,
        InactiveCompanyError,
        InvalidCompanyEmailSelectionError,
        ItemCompanyMismatchError,
        ItemNotFoundError,
    ) as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except DuplicateRecipientError as error:
        return jsonify({"success": False, "message": str(error)}), 409
    except DatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Recipients are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("add", error)


@recipient_bp.get("/api/recipients/<int:recipient_id>")
@admin_required
def get_recipient(recipient_id):
    try:
        recipient = get_recipient_by_id(recipient_id)
        if recipient is None:
            return jsonify({
                "success": False,
                "message": "Recipient not found.",
            }), 404
        return jsonify(recipient), 200
    except DatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Recipients are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("retrieve", error)


@recipient_bp.put("/api/recipients/<int:recipient_id>")
@admin_required
def edit_recipient(recipient_id):
    try:
        fields = _validate_update_payload(request.get_json(silent=True))
        if (
            {
                "email",
                "email_enabled",
                "company_id",
                "item_record_id",
                COMPANY_EMAIL_IDS_FIELD,
            }
            & fields.keys()
        ):
            existing_recipient = get_recipient_by_id(recipient_id)
            if existing_recipient is None:
                return jsonify({
                    "success": False,
                    "message": "Recipient not found.",
                }), 404
            effective_company_email_ids = fields.get(
                COMPANY_EMAIL_IDS_FIELD,
                existing_recipient.get("company_email_ids"),
            )
            if (
                "company_id" in fields
                and int(fields["company_id"])
                != int(existing_recipient["company_id"])
                and COMPANY_EMAIL_IDS_FIELD not in fields
            ):
                effective_company_email_ids = []
            _validate_email_channel(
                fields.get("email_enabled", existing_recipient["email_enabled"]),
                effective_company_email_ids,
                existing_recipient.get("company_email_ids"),
            )
        recipient = update_recipient(
            recipient_id,
            fields,
            admin_id=session.get("admin_id"),
        )
        if recipient is None:
            return jsonify({
                "success": False,
                "message": "Recipient not found.",
            }), 404
        return jsonify({
            "success": True,
            "message": "Recipient updated successfully.",
            "recipient": recipient,
        }), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except EmployeeNotFoundError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except (
        CompanyNotFoundError,
        InactiveCompanyError,
        InvalidCompanyEmailSelectionError,
        ItemCompanyMismatchError,
        ItemNotFoundError,
    ) as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except DuplicateRecipientError as error:
        return jsonify({"success": False, "message": str(error)}), 409
    except DatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Recipients are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("update", error)


@recipient_bp.delete("/api/recipients/<int:recipient_id>")
@admin_required
def remove_recipient(recipient_id):
    try:
        if not delete_recipient(
            recipient_id,
            admin_id=session.get("admin_id"),
        ):
            return jsonify({
                "success": False,
                "message": "Recipient not found.",
            }), 404
        return jsonify({
            "success": True,
            "message": "Recipient deleted successfully.",
        }), 200
    except RecipientInUseError as error:
        return jsonify({"success": False, "message": str(error)}), 409
    except DatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Recipients are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("delete", error)
