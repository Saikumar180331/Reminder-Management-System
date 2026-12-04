from flask import Blueprint, current_app, jsonify, request, session

from models.company_model import (
    CompanyDatabaseUnavailableError,
    CompanyInUseError,
    CompanyNotFoundError,
    DuplicateCompanyError,
    create_company,
    delete_company,
    get_all_companies,
    get_company_by_id,
    update_company,
)
from routes.auth import admin_required


company_bp = Blueprint("company", __name__)
COMPANY_FIELDS = {"company_name", "slack_channel", "active"}


def _validate_payload(payload, *, create=False):
    if not isinstance(payload, dict):
        raise ValueError("A JSON object is required.")
    unknown = set(payload) - COMPANY_FIELDS
    if unknown:
        raise ValueError(
            "Unsupported field(s): " + ", ".join(sorted(unknown)) + "."
        )
    if create and "company_name" not in payload:
        raise ValueError("company_name is required.")
    if not payload:
        raise ValueError("At least one company field must be provided.")

    fields = {}
    if "company_name" in payload:
        name = payload["company_name"]
        if not isinstance(name, str) or not name.strip():
            raise ValueError("company_name is required.")
        name = name.strip()
        if len(name) > 255 or not name.isprintable():
            raise ValueError(
                "company_name must be 255 printable characters or fewer."
            )
        fields["company_name"] = name

    if "slack_channel" in payload:
        channel = payload["slack_channel"]
        if channel is not None and not isinstance(channel, str):
            raise ValueError("slack_channel must be a string or null.")
        channel = channel.strip() if isinstance(channel, str) else None
        if channel == "":
            channel = None
        if channel is not None and len(channel) > 100:
            raise ValueError("slack_channel must be 100 characters or fewer.")
        fields["slack_channel"] = channel

    if "active" in payload:
        if not isinstance(payload["active"], bool):
            raise ValueError("active must be a boolean value.")
        fields["is_active"] = payload["active"]

    if create:
        fields.setdefault("slack_channel", None)
        fields.setdefault("is_active", True)
    return fields


def _database_error(operation, error):
    current_app.logger.error(
        "Company %s failed (%s, database code %s).",
        operation,
        type(error).__name__,
        getattr(error, "errno", None),
    )
    return jsonify({
        "success": False,
        "message": f"Unable to {operation} company data.",
    }), 500


@company_bp.get("/api/companies")
@admin_required
def list_companies():
    try:
        return jsonify(get_all_companies()), 200
    except CompanyDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Companies are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("retrieve", error)


@company_bp.get("/api/companies/active")
@admin_required
def list_active_companies():
    try:
        return jsonify(get_all_companies(active_only=True)), 200
    except CompanyDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Companies are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("retrieve", error)


@company_bp.get("/api/companies/<int:company_id>")
@admin_required
def get_company(company_id):
    try:
        company = get_company_by_id(company_id)
        if company is None:
            return jsonify({"success": False, "message": "Company not found."}), 404
        return jsonify(company), 200
    except CompanyDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Companies are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("retrieve", error)


@company_bp.post("/api/companies")
@admin_required
def add_company():
    try:
        fields = _validate_payload(request.get_json(silent=True), create=True)
        company = create_company(
            fields["company_name"],
            fields["slack_channel"],
            fields["is_active"],
            admin_id=session.get("admin_id"),
        )
        return jsonify({
            "success": True,
            "message": "Company added successfully.",
            "company": company,
        }), 201
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except DuplicateCompanyError as error:
        return jsonify({"success": False, "message": str(error)}), 409
    except CompanyDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Companies are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("add", error)


@company_bp.put("/api/companies/<int:company_id>")
@admin_required
def edit_company(company_id):
    try:
        fields = _validate_payload(request.get_json(silent=True))
        company = update_company(
            company_id,
            fields,
            admin_id=session.get("admin_id"),
        )
        if company is None:
            return jsonify({"success": False, "message": "Company not found."}), 404
        return jsonify({
            "success": True,
            "message": "Company updated successfully.",
            "company": company,
        }), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except DuplicateCompanyError as error:
        return jsonify({"success": False, "message": str(error)}), 409
    except CompanyDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Companies are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("update", error)


@company_bp.delete("/api/companies/<int:company_id>")
@admin_required
def remove_company(company_id):
    try:
        if not delete_company(
            company_id,
            admin_id=session.get("admin_id"),
        ):
            return jsonify({"success": False, "message": "Company not found."}), 404
        return jsonify({
            "success": True,
            "message": "Company deleted successfully.",
        }), 200
    except CompanyInUseError as error:
        return jsonify({"success": False, "message": str(error)}), 409
    except CompanyDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Companies are temporarily unavailable.",
        }), 503
    except Exception as error:
        return _database_error("delete", error)
