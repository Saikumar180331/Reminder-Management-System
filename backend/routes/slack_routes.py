from flask import Blueprint, current_app, jsonify, request

from models.slack_service import (
    SlackConfigurationError,
    get_slack_status,
    send_slack_test_message,
    verify_slack_auth,
)
from routes.auth import admin_required


slack_bp = Blueprint("slack", __name__)


@slack_bp.get("/api/slack/status")
@admin_required
def slack_status():
    try:
        return jsonify({"success": True, "slack": get_slack_status()}), 200
    except SlackConfigurationError as error:
        return jsonify({
            "success": False,
            "message": str(error),
        }), 503


@slack_bp.post("/api/slack/test-connection")
@admin_required
def test_slack_connection():
    result = verify_slack_auth()
    status_code = 200 if result["success"] else (
        400
        if result["error"]["code"] == "configuration_error"
        else 502
    )
    if not result["success"]:
        current_app.logger.warning(
            "Slack authentication check failed (%s).",
            result["error"]["code"],
        )
    return jsonify({
        "success": result["success"],
        "authentication": result,
    }), status_code


@slack_bp.post("/api/slack/send-test-message")
@admin_required
def send_test_message():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or payload != {"confirm": True}:
        return jsonify({
            "success": False,
            "message": "Explicit confirmation is required to send one test message.",
        }), 400

    result = send_slack_test_message()
    status_code = 200 if result["success"] else (
        409
        if result["error"]["code"] == "slack_disabled"
        else 503
        if result["error"]["code"] == "configuration_error"
        else 502
    )
    if not result["success"]:
        current_app.logger.warning(
            "Slack test message failed (%s).",
            result["error"]["code"],
        )
    return jsonify({
        "success": result["success"],
        "test_message": True,
        "result": result,
    }), status_code
