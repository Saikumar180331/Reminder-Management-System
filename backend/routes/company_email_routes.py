from flask import Blueprint, current_app, jsonify, request, session

from models.company_email_model import (
    CompanyEmailAlreadyExistsError,
    CompanyEmailCompanyNotFoundError,
    CompanyEmailDatabaseUnavailableError,
    InactiveCompanyEmailExistsError,
    InactiveCompanyError,
    create_company_email,
    list_company_email_addresses,
    set_company_email_active,
    update_company_email,
)
from models.email_service import is_valid_email_address
from routes.auth import admin_required


company_email_bp = Blueprint("company_email", __name__)
COMPANY_ID_MAX = 2147483647
EMAIL_ID_MAX = 18446744073709551615
EMAIL_ADDRESS_MAX_LENGTH = 254
CREATE_FIELDS = {"company_id", "email_address"}
UPDATE_FIELDS = {"email_address"}


def _parse_positive_id(value, field_name, maximum):
    if (
        not isinstance(value, str)
        or not value
        or not value.isascii()
        or not value.isdecimal()
    ):
        raise ValueError(f"{field_name} must be a positive integer.")

    parsed_id = int(value)
    if not 1 <= parsed_id <= maximum:
        raise ValueError(f"{field_name} must be a positive integer.")
    return parsed_id


def _parse_company_id(value):
    if isinstance(value, bool):
        raise ValueError("company_id must be a positive integer.")
    if isinstance(value, int):
        value = str(value)
    return _parse_positive_id(value, "company_id", COMPANY_ID_MAX)


def _parse_include_inactive(value):
    if value is None:
        return False
    normalized = value.strip().lower()
    if normalized == "true":
        return True
    if normalized == "false":
        return False
    raise ValueError("include_inactive must be true or false.")


def _validate_payload(payload, *, create):
    if not isinstance(payload, dict):
        raise ValueError("A JSON object is required.")

    allowed_fields = CREATE_FIELDS if create else UPDATE_FIELDS
    unknown_fields = set(payload) - allowed_fields
    if unknown_fields:
        raise ValueError(
            "Unsupported field(s): " + ", ".join(sorted(unknown_fields)) + "."
        )
    if create and "company_id" not in payload:
        raise ValueError("company_id is required.")
    if "email_address" not in payload:
        raise ValueError("email_address is required.")

    email_address = payload["email_address"]
    if not isinstance(email_address, str):
        raise ValueError("email_address must be a string.")
    email_address = email_address.strip().lower()
    if not email_address:
        raise ValueError("email_address is required.")
    if len(email_address) > EMAIL_ADDRESS_MAX_LENGTH:
        raise ValueError(
            f"email_address must be {EMAIL_ADDRESS_MAX_LENGTH} characters or fewer."
        )
    if not is_valid_email_address(email_address):
        raise ValueError("email_address must be a valid email address.")

    values = {"email_address": email_address}
    if create:
        values["company_id"] = _parse_company_id(payload["company_id"])
    return values


def _database_error(operation, error):
    current_app.logger.error(
        "Company email %s failed (%s, database code %s).",
        operation,
        type(error).__name__,
        getattr(error, "errno", None),
    )
    return jsonify({
        "success": False,
        "message": f"Unable to {operation} company email address data.",
    }), 500


@company_email_bp.get("/api/company-emails")
@admin_required
def get_company_emails():
    try:
        company_id = _parse_company_id(request.args.get("company_id"))
        include_inactive = _parse_include_inactive(
            request.args.get("include_inactive")
        )
        records = list_company_email_addresses(
            company_id,
            include_inactive=include_inactive,
        )
        return jsonify({
            "success": True,
            "company_id": company_id,
            "email_addresses": records,
        }), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except CompanyEmailCompanyNotFoundError as error:
        return jsonify({"success": False, "message": str(error)}), 404
    except CompanyEmailDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Company email addresses are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("retrieve", error)


@company_email_bp.post("/api/company-emails")
@admin_required
def add_company_email():
    try:
        values = _validate_payload(request.get_json(silent=True), create=True)
        email_record = create_company_email(
            values["company_id"],
            values["email_address"],
            admin_id=session.get("admin_id"),
        )
        return jsonify({
            "success": True,
            "message": "Company email address added successfully.",
            "email_address": email_record,
        }), 201
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except CompanyEmailCompanyNotFoundError as error:
        return jsonify({"success": False, "message": str(error)}), 404
    except InactiveCompanyError as error:
        return jsonify({"success": False, "message": str(error)}), 409
    except InactiveCompanyEmailExistsError as error:
        return jsonify({
            "success": False,
            "code": "inactive_company_email_exists",
            "message": str(error),
        }), 409
    except CompanyEmailAlreadyExistsError as error:
        return jsonify({
            "success": False,
            "code": "duplicate_company_email",
            "message": str(error),
        }), 409
    except CompanyEmailDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Company email addresses are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("add", error)


@company_email_bp.put("/api/company-emails/<email_id>")
@admin_required
def edit_company_email(email_id):
    try:
        parsed_email_id = _parse_positive_id(
            email_id,
            "email_id",
            EMAIL_ID_MAX,
        )
        values = _validate_payload(request.get_json(silent=True), create=False)
        email_record = update_company_email(
            parsed_email_id,
            values["email_address"],
            admin_id=session.get("admin_id"),
        )
        if email_record is None:
            return jsonify({
                "success": False,
                "message": "Company email address not found.",
            }), 404
        return jsonify({
            "success": True,
            "message": "Company email address updated successfully.",
            "email_address": email_record,
        }), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except CompanyEmailAlreadyExistsError as error:
        return jsonify({
            "success": False,
            "code": "duplicate_company_email",
            "message": str(error),
        }), 409
    except CompanyEmailDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Company email addresses are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("update", error)


def _set_company_email_status(email_id, active):
    try:
        parsed_email_id = _parse_positive_id(
            email_id,
            "email_id",
            EMAIL_ID_MAX,
        )
        email_record = set_company_email_active(
            parsed_email_id,
            active,
            admin_id=session.get("admin_id"),
        )
        if email_record is None:
            return jsonify({
                "success": False,
                "message": "Company email address not found.",
            }), 404
        action = "reactivated" if active else "deactivated"
        return jsonify({
            "success": True,
            "message": f"Company email address {action} successfully.",
            "email_address": email_record,
        }), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except CompanyEmailDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Company email addresses are temporarily unavailable.",
        }), 503
    except Exception as error:
        operation = "reactivate" if active else "deactivate"
        return _database_error(operation, error)


@company_email_bp.patch("/api/company-emails/<email_id>/deactivate")
@admin_required
def deactivate_company_email(email_id):
    return _set_company_email_status(email_id, False)


@company_email_bp.patch("/api/company-emails/<email_id>/activate")
@admin_required
def activate_company_email(email_id):
    return _set_company_email_status(email_id, True)
