import re
from datetime import datetime

import mysql.connector
from flask import Blueprint, current_app, jsonify, request, session

from models.settings_model import (
    SettingsConstraintError,
    SettingsDatabaseUnavailableError,
    SettingsRecordNotFoundError,
    SettingsRuleNotFoundError,
    create_reminder_rule,
    delete_reminder_rule,
    get_admin_preferences,
    get_general_settings,
    get_notification_settings,
    get_notification_template,
    get_notification_templates,
    get_reminder_settings,
    get_scheduler_settings,
    update_admin_preferences,
    update_general_settings,
    update_notification_settings,
    update_reminder_rule,
    update_notification_template,
    update_reminder_settings,
    update_scheduler_settings,
)
from routes.auth import admin_required


settings_bp = Blueprint("settings", __name__, url_prefix="/api/settings")
CHANNELS = {"email", "sms", "slack"}
GENERAL_FIELDS = {
    "organization_name",
    "timezone",
    "date_format",
    "language",
    "week_starts_on",
}
NOTIFICATION_FIELDS = {
    "email_enabled",
    "in_app_enabled",
    "browser_enabled",
    "daily_digest",
}
REMINDER_FIELDS = {
    "reminders_enabled",
    "include_expired",
    "default_reminder_days",
    "rules",
}
PREFERENCE_FIELDS = {"display_name", "theme", "compact_mode"}
SCHEDULER_FIELDS = {"enabled", "execution_time", "stop_all_messages"}
TEMPLATE_FIELDS = {"name", "subject", "body", "enabled"}
DATE_FORMATS = {"MM/DD/YYYY", "DD/MM/YYYY", "YYYY-MM-DD"}
THEMES = {"light", "dark", "system"}
TIMEZONES = {
    "UTC",
    "America/New_York",
    "America/Chicago",
    "America/Los_Angeles",
    "Europe/London",
    "Asia/Kolkata",
    "Asia/Tokyo",
}
RULE_CODE = re.compile(r"^[A-Z0-9_]{1,50}$")


def _payload(allowed_fields):
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("A JSON object is required.")
    unknown = set(data) - allowed_fields
    if unknown:
        raise ValueError(
            "Unsupported field(s): " + ", ".join(sorted(unknown)) + "."
        )
    if not data:
        raise ValueError("At least one field is required.")
    return data


def _string(data, field, max_length, *, required=True, allowed=None):
    value = data.get(field)
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string.")
    value = value.strip()
    if required and not value:
        raise ValueError(f"{field} is required.")
    if len(value) > max_length:
        raise ValueError(f"{field} must be {max_length} characters or fewer.")
    if allowed is not None and value not in allowed:
        raise ValueError(f"{field} has an unsupported value.")
    return value or None


def _boolean(data, field):
    value = data[field]
    if not isinstance(value, bool):
        raise ValueError(f"{field} must be a boolean value.")
    return value


def _validate_general(data):
    values = {}
    if "organization_name" in data:
        values["organization_name"] = _string(data, "organization_name", 100)
    if "timezone" in data:
        values["timezone"] = _string(
            data, "timezone", 64, allowed=TIMEZONES
        )
    if "date_format" in data:
        values["date_format"] = _string(
            data, "date_format", 20, allowed=DATE_FORMATS
        )
    if "language" in data:
        values["language"] = _string(data, "language", 30, allowed={"English"})
    if "week_starts_on" in data:
        values["week_starts_on"] = _string(
            data, "week_starts_on", 10, allowed={"Sunday", "Monday"}
        )
    return values


def _validate_rule_fields(data, *, creating=False):
    allowed = {"name", "interval_unit", "interval_value", "enabled"}
    unknown = set(data) - allowed
    if unknown:
        raise ValueError(
            "Unsupported field(s): " + ", ".join(sorted(unknown)) + "."
        )
    if set(data) != allowed:
        raise ValueError(
            "name, interval_unit, interval_value, and enabled are required."
        )
    if not data:
        raise ValueError("At least one supported field is required.")

    values = {}
    if "name" in data:
        values["name"] = _string(data, "name", 100)
    if "interval_unit" in data:
        values["interval_unit"] = _string(
            data,
            "interval_unit",
            10,
            allowed={"months", "days"},
        )
    if "interval_value" in data:
        value = data["interval_value"]
        if (
            isinstance(value, bool)
            or not isinstance(value, int)
            or not 0 <= value <= 65535
        ):
            raise ValueError("interval_value must be an integer from 0 to 65535.")
        values["interval_value"] = value
    if "enabled" in data:
        values["enabled"] = _boolean(data, "enabled")

    unit = values.get("interval_unit")
    interval = values.get("interval_value")
    if unit == "months" and interval == 0:
        raise ValueError("Month-based reminder rules must be at least one month.")
    return values


def _validate_booleans(data, fields):
    return {
        field: _boolean(data, field)
        for field in fields
        if field in data
    }


def _validate_reminder_days(value):
    if not isinstance(value, list):
        raise ValueError("default_reminder_days must be an array.")
    if len(value) > 100:
        raise ValueError("default_reminder_days has too many values.")
    parsed = []
    for day in value:
        if isinstance(day, bool) or not isinstance(day, int) or not 0 <= day <= 3650:
            raise ValueError("Reminder days must be integers between 0 and 3650.")
        if day in parsed:
            raise ValueError("Reminder days must not contain duplicates.")
        parsed.append(day)
    return parsed


def _validate_rules(value):
    supported_codes = {
        "3_MONTHS",
        "2_MONTHS",
        "1_MONTH",
        "DAILY",
        "EXPIRY_DAY",
    }
    if not isinstance(value, list):
        raise ValueError("rules must be an array of reminder rules.")
    parsed = []
    codes = set()
    for rule in value:
        if not isinstance(rule, dict) or set(rule) != {"rule_code", "enabled"}:
            raise ValueError("Each rule must contain rule_code and enabled.")
        code = rule["rule_code"]
        if not isinstance(code, str) or not RULE_CODE.fullmatch(code):
            raise ValueError("rule_code has an invalid format.")
        if code not in supported_codes:
            raise ValueError("Only the five supported reminder rules are allowed.")
        if code in codes:
            raise ValueError("Reminder rule codes must not be duplicated.")
        codes.add(code)
        parsed.append({"rule_code": code, "enabled": _boolean(rule, "enabled")})
    return parsed


def _validate_reminders(data):
    values = _validate_booleans(
        data,
        {"reminders_enabled", "include_expired"},
    )
    if "default_reminder_days" in data:
        values["default_reminder_days"] = _validate_reminder_days(
            data["default_reminder_days"]
        )
    if "rules" in data:
        values["rules"] = _validate_rules(data["rules"])
    return values


def _validate_preferences(data):
    values = {}
    if "display_name" in data:
        values["display_name"] = _string(
            data, "display_name", 100, required=False
        )
    if "theme" in data:
        values["theme"] = _string(
            data, "theme", 10, allowed=THEMES
        )
    if "compact_mode" in data:
        values["compact_mode"] = _boolean(data, "compact_mode")
    return values


def _validate_scheduler(data):
    values = _validate_booleans(
        data,
        {"enabled", "stop_all_messages"},
    )
    if "execution_time" in data:
        execution_time = _string(data, "execution_time", 8)
        if not re.fullmatch(r"\d{2}:\d{2}", execution_time):
            raise ValueError("execution_time must use HH:MM format.")
        try:
            datetime.strptime(execution_time, "%H:%M")
        except ValueError as error:
            raise ValueError("execution_time must be a valid time.") from error
        values["execution_time"] = execution_time
    return values


def _validate_template(channel, data):
    if channel not in CHANNELS:
        raise ValueError("channel must be email, sms, or slack.")
    values = {}
    if "name" in data:
        values["name"] = _string(data, "name", 100)
    if "body" in data:
        body = data["body"]
        if not isinstance(body, str) or not body.strip():
            raise ValueError("body must not be empty.")
        values["body"] = body
    if "enabled" in data:
        values["enabled"] = _boolean(data, "enabled")

    if channel == "email":
        if "subject" in data:
            values["subject"] = _string(data, "subject", 500)
        if "subject" not in values:
            raise ValueError("Email subject is required.")
    elif "subject" in data:
        raise ValueError("Only email templates can have a subject.")

    if not {"name", "body", "enabled"}.issubset(values):
        raise ValueError("Template name, body, and enabled status are required.")
    return values


def _database_error(operation, error):
    current_app.logger.error(
        "Settings %s failed (%s, database code %s).",
        operation,
        type(error).__name__,
        getattr(error, "errno", None),
    )
    return jsonify({
        "success": False,
        "message": "Settings are temporarily unavailable.",
    }), 500


def _get_response(operation, getter):
    try:
        result = getter()
        if result is None:
            return jsonify({
                "success": False,
                "message": "Settings data was not found.",
            }), 404
        return jsonify({"success": True, operation: result}), 200
    except SettingsDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Settings are temporarily unavailable.",
        }), 503
    except SettingsRecordNotFoundError:
        return jsonify({
            "success": False,
            "message": "Settings data was not found.",
        }), 404
    except Exception as error:
        return _database_error("retrieve", error)


def _update_response(operation, validator, updater):
    try:
        fields = validator(_payload(operation["fields"]))
        if not fields:
            raise ValueError("At least one supported field is required.")
        result = updater(session["admin_id"], fields)
        if result is None:
            return jsonify({
                "success": False,
                "message": "Settings data was not found.",
            }), 404
        return jsonify({
            "success": True,
            "message": operation["message"],
            operation["result_key"]: result,
        }), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except SettingsDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Settings are temporarily unavailable.",
        }), 503
    except SettingsRecordNotFoundError:
        return jsonify({
            "success": False,
            "message": "Settings data was not found.",
        }), 404
    except SettingsRuleNotFoundError:
        return jsonify({
            "success": False,
            "message": "One or more reminder rules no longer exist.",
        }), 404
    except (SettingsConstraintError, mysql.connector.IntegrityError) as error:
        return jsonify({
            "success": False,
            "message": "The requested Settings update conflicts with existing data.",
        }), 409
    except Exception as error:
        return _database_error("update", error)


@settings_bp.get("/general")
@admin_required
def read_general_settings():
    return _get_response("settings", get_general_settings)


@settings_bp.put("/general")
@admin_required
def save_general_settings():
    return _update_response(
        {
            "fields": GENERAL_FIELDS,
            "message": "General settings saved.",
            "result_key": "settings",
        },
        _validate_general,
        update_general_settings,
    )


@settings_bp.get("/notifications")
@admin_required
def read_notification_settings():
    return _get_response("settings", get_notification_settings)


@settings_bp.put("/notifications")
@admin_required
def save_notification_settings():
    return _update_response(
        {
            "fields": NOTIFICATION_FIELDS,
            "message": "Notification settings saved.",
            "result_key": "settings",
        },
        lambda data: _validate_booleans(data, NOTIFICATION_FIELDS),
        update_notification_settings,
    )


@settings_bp.get("/reminders")
@admin_required
def read_reminder_settings():
    return _get_response("settings", get_reminder_settings)


@settings_bp.put("/reminders")
@admin_required
def save_reminder_settings():
    return _update_response(
        {
            "fields": REMINDER_FIELDS,
            "message": "Reminder settings saved.",
            "result_key": "settings",
        },
        _validate_reminders,
        update_reminder_settings,
    )


@settings_bp.post("/reminder-rules")
@admin_required
def create_settings_reminder_rule():
    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValueError("A JSON object is required.")
        fields = _validate_rule_fields(data, creating=True)
        rule = create_reminder_rule(session["admin_id"], fields)
        return jsonify({
            "success": True,
            "message": "Reminder rule created.",
            "rule": rule,
        }), 201
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except SettingsDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Reminder rules are temporarily unavailable.",
        }), 503
    except SettingsConstraintError:
        return jsonify({
            "success": False,
            "message": "A reminder rule with this name or interval already exists.",
        }), 409
    except Exception as error:
        return _database_error("create reminder rule", error)


@settings_bp.put("/reminder-rules/<rule_code>")
@admin_required
def save_settings_reminder_rule(rule_code):
    if not RULE_CODE.fullmatch(rule_code):
        return jsonify({
            "success": False,
            "message": "rule_code has an invalid format.",
        }), 400
    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValueError("A JSON object is required.")
        fields = _validate_rule_fields(data)
        rule = update_reminder_rule(session["admin_id"], rule_code, fields)
        return jsonify({
            "success": True,
            "message": "Reminder rule saved.",
            "rule": rule,
        }), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except SettingsDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Reminder rules are temporarily unavailable.",
        }), 503
    except SettingsRuleNotFoundError:
        return jsonify({
            "success": False,
            "message": "Reminder rule was not found.",
        }), 404
    except SettingsConstraintError:
        return jsonify({
            "success": False,
            "message": "A reminder rule with this name or interval already exists.",
        }), 409
    except Exception as error:
        return _database_error("update reminder rule", error)


@settings_bp.delete("/reminder-rules/<rule_code>")
@admin_required
def remove_settings_reminder_rule(rule_code):
    if not RULE_CODE.fullmatch(rule_code):
        return jsonify({
            "success": False,
            "message": "rule_code has an invalid format.",
        }), 400
    try:
        delete_reminder_rule(session["admin_id"], rule_code)
        return jsonify({
            "success": True,
            "message": "Reminder rule deleted.",
        }), 200
    except SettingsDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Reminder rules are temporarily unavailable.",
        }), 503
    except SettingsRuleNotFoundError:
        return jsonify({
            "success": False,
            "message": "Reminder rule was not found.",
        }), 404
    except SettingsConstraintError:
        return jsonify({
            "success": False,
            "message": "This reminder rule is referenced by reminder history and cannot be deleted.",
        }), 409
    except Exception as error:
        return _database_error("delete reminder rule", error)


@settings_bp.get("/admin-preferences")
@admin_required
def read_admin_preferences():
    return _get_response(
        "preferences",
        lambda: get_admin_preferences(session["admin_id"]),
    )


@settings_bp.put("/admin-preferences")
@admin_required
def save_admin_preferences():
    return _update_response(
        {
            "fields": PREFERENCE_FIELDS,
            "message": "Admin preferences saved.",
            "result_key": "preferences",
        },
        _validate_preferences,
        update_admin_preferences,
    )


@settings_bp.get("/scheduler")
@admin_required
def read_scheduler_settings():
    return _get_response("settings", get_scheduler_settings)


@settings_bp.put("/scheduler")
@admin_required
def save_scheduler_settings():
    return _update_response(
        {
            "fields": SCHEDULER_FIELDS,
            "message": "Scheduler settings saved.",
            "result_key": "settings",
        },
        _validate_scheduler,
        update_scheduler_settings,
    )


@settings_bp.get("/notification-templates")
@admin_required
def read_notification_templates():
    return _get_response("templates", get_notification_templates)


@settings_bp.get("/notification-templates/<channel>")
@admin_required
def read_notification_template(channel):
    if channel not in CHANNELS:
        return jsonify({
            "success": False,
            "message": "channel must be email, sms, or slack.",
        }), 400
    return _get_response(
        "template",
        lambda: get_notification_template(channel),
    )


@settings_bp.put("/notification-templates/<channel>")
@admin_required
def save_notification_template(channel):
    try:
        if channel not in CHANNELS:
            raise ValueError("channel must be email, sms, or slack.")
        fields = _validate_template(channel, _payload(TEMPLATE_FIELDS))
        template = update_notification_template(
            session["admin_id"],
            channel,
            fields,
        )
        if template is None:
            return jsonify({
                "success": False,
                "message": "Notification template was not found.",
            }), 404
        return jsonify({
            "success": True,
            "message": "Notification template saved.",
            "template": template,
        }), 200
    except ValueError as error:
        return jsonify({"success": False, "message": str(error)}), 400
    except SettingsDatabaseUnavailableError:
        return jsonify({
            "success": False,
            "message": "Notification templates are temporarily unavailable.",
        }), 503
    except SettingsConstraintError:
        return jsonify({
            "success": False,
            "message": "The template update conflicts with existing data.",
        }), 409
    except mysql.connector.IntegrityError as error:
        if error.errno == mysql.connector.errorcode.ER_DUP_ENTRY:
            return jsonify({
                "success": False,
                "message": "The template update conflicts with an existing channel.",
            }), 409
        return _database_error("update template", error)
    except Exception as error:
        return _database_error("update template", error)
