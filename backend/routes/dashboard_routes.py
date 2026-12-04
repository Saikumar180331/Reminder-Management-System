from flask import Blueprint, current_app, jsonify

from models.dashboard_model import (
    DashboardDatabaseUnavailableError,
    DashboardRecordNotFoundError,
    get_dashboard_summary,
)
from routes.auth import admin_required


dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/api/dashboard")


@dashboard_bp.get("/summary")
@admin_required
def dashboard_summary():
    try:
        return jsonify({
            "success": True,
            "summary": get_dashboard_summary(),
        }), 200
    except DashboardDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Dashboard data is temporarily unavailable.",
        }), 503
    except DashboardRecordNotFoundError:
        return jsonify({
            "success": False,
            "message": "Dashboard settings were not found.",
        }), 404
    except Exception as error:
        current_app.logger.error(
            "Dashboard summary request failed (%s).",
            type(error).__name__,
        )
        return jsonify({
            "success": False,
            "message": "Dashboard data is temporarily unavailable.",
        }), 500
