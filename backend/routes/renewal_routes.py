from flask import Blueprint, current_app, jsonify, request

from models.renewal_model import (
    RenewalAlreadyCompletedError,
    RenewalDatabaseUnavailableError,
    RenewalNotFoundError,
    RenewalValidationError,
    confirm_renewal,
    get_renewal_preview,
)
from routes.auth import admin_required


renewal_bp = Blueprint("renewal", __name__)


@renewal_bp.post("/api/items/<int:item_id>/renewal/preview")
@admin_required
def renewal_preview(item_id):
    try:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            raise RenewalValidationError("A JSON object is required.")
        return jsonify({
            "success": True,
            "preview": get_renewal_preview(item_id, payload),
        }), 200
    except RenewalValidationError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except RenewalNotFoundError as error:
        return jsonify({"success": False, "message": str(error)}), 404
    except RenewalDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Renewal data is temporarily unavailable.",
        }), 503
    except Exception as error:
        current_app.logger.error(
            "Renewal preview failed (%s).",
            type(error).__name__,
        )
        return jsonify({
            "success": False,
            "message": "Unable to calculate renewal date.",
        }), 500


@renewal_bp.post("/api/items/<int:item_id>/renewal/confirm")
@admin_required
def renewal_confirm(item_id):
    try:
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            raise RenewalValidationError("A JSON object is required.")
        from flask import session
        result = confirm_renewal(
            item_id,
            payload,
            admin_id=session.get("admin_id"),
            confirmed_via="web",
        )
        return jsonify({
            "success": True,
            "message": "Certificate renewed successfully.",
            **result,
        }), 200
    except RenewalValidationError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except RenewalNotFoundError as error:
        return jsonify({"success": False, "message": str(error)}), 404
    except RenewalAlreadyCompletedError as error:
        return jsonify({"success": False, "message": str(error)}), 409
    except RenewalDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Renewal data is temporarily unavailable.",
        }), 503
    except Exception as error:
        current_app.logger.error(
            "Renewal confirmation failed (%s).",
            type(error).__name__,
        )
        return jsonify({
            "success": False,
            "message": "Unable to confirm renewal.",
        }), 500
