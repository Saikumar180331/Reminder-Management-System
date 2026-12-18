import json
from datetime import date, datetime, time, timedelta

import mysql.connector

from database import get_db_connection
from models.activity_log_model import record_activity


class SettingsDatabaseUnavailableError(Exception):
    pass


class SettingsRecordNotFoundError(Exception):
    pass


class SettingsRuleNotFoundError(Exception):
    pass


class SettingsConstraintError(Exception):
    pass


SUPPORTED_REMINDER_RULES = {
    "3_MONTHS": ("3 Months Before", "months", 3),
    "2_MONTHS": ("2 Months Before", "months", 2),
    "1_MONTH": ("1 Month Before", "months", 1),
    "DAILY": ("Daily Reminder", "days", 1),
    "EXPIRY_DAY": ("On Expiry Date", "days", 0),
}


def _get_connection():
    connection = get_db_connection()
    if connection is None:
        raise SettingsDatabaseUnavailableError
    return connection


def _serialize_row(row, boolean_fields=()):
    if row is None:
        return None

    serialized = {}
    for key, value in row.items():
        if isinstance(value, timedelta):
            seconds = int(value.total_seconds())
            sign = "-" if seconds < 0 else ""
            hours, remainder = divmod(abs(seconds), 3600)
            minutes, seconds = divmod(remainder, 60)
            value = f"{sign}{hours:02d}:{minutes:02d}:{seconds:02d}"
        elif isinstance(value, (date, datetime, time)):
            value = value.isoformat()
        serialized[key] = value
    for field in boolean_fields:
        serialized[field] = bool(serialized[field])
    return serialized


def _decode_json_array(value):
    if value is None:
        return []
    decoded = json.loads(value) if isinstance(value, (str, bytes)) else value
    if not isinstance(decoded, list):
        raise RuntimeError("Stored reminder days are not a JSON array.")
    return decoded


def _record_activity(cursor, admin_id, action, description, details):
    record_activity(
        cursor,
        admin_id,
        "Settings",
        action,
        description,
        entity_type="settings",
        details=details,
    )


def _get_application_row(cursor):
    cursor.execute(
        """
        SELECT
            organization_name,
            timezone,
            date_format,
            language,
            week_starts_on,
            email_enabled,
            in_app_enabled,
            browser_notifications_enabled AS browser_enabled,
            daily_digest_enabled AS daily_digest,
            reminders_enabled,
            include_expired,
            default_reminder_days
        FROM application_settings
        WHERE id = 1
        """
    )
    return cursor.fetchone()


def get_general_settings():
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        row = _get_application_row(cursor)
        if row is None:
            return None
        return _serialize_row(row)
    finally:
        cursor.close()
        connection.close()


def update_general_settings(admin_id, fields):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        assignments = ", ".join(f"{field} = %s" for field in fields)
        values = [fields[field] for field in fields]
        values.extend((admin_id,))
        cursor.execute(
            f"""
            UPDATE application_settings
            SET {assignments}, updated_by = %s
            WHERE id = 1
            """,
            tuple(values),
        )
        row = _get_application_row(cursor)
        if row is None:
            raise SettingsRecordNotFoundError
        _record_activity(
            cursor,
            admin_id,
            "General Settings Updated",
            "Updated general application settings.",
            {"fields": sorted(fields)},
        )
        connection.commit()
        return _serialize_row(row)
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def get_notification_settings():
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        row = _get_application_row(cursor)
        if row is None:
            return None
        settings = _serialize_row(
            row,
            (
                "email_enabled",
                "in_app_enabled",
                "browser_enabled",
                "daily_digest",
                "reminders_enabled",
                "include_expired",
            ),
        )
        return {
            field: settings[field]
            for field in (
                "email_enabled",
                "in_app_enabled",
                "browser_enabled",
                "daily_digest",
                "reminders_enabled",
                "include_expired",
            )
        }
    finally:
        cursor.close()
        connection.close()


def update_notification_settings(admin_id, fields):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        database_columns = {
            "browser_enabled": "browser_notifications_enabled",
            "daily_digest": "daily_digest_enabled",
        }
        assignments = ", ".join(
            f"{database_columns.get(field, field)} = %s"
            for field in fields
        )
        values = [fields[field] for field in fields]
        values.append(admin_id)
        cursor.execute(
            f"""
            UPDATE application_settings
            SET {assignments}, updated_by = %s
            WHERE id = 1
            """,
            tuple(values),
        )
        row = _get_application_row(cursor)
        if row is None:
            raise SettingsRecordNotFoundError
        _record_activity(
            cursor,
            admin_id,
            "Notification Preferences Updated",
            "Updated application notification preferences.",
            {"fields": sorted(fields)},
        )
        connection.commit()
        settings = _serialize_row(
            row,
            (
                "email_enabled",
                "in_app_enabled",
                "browser_enabled",
                "daily_digest",
                "reminders_enabled",
                "include_expired",
            ),
        )
        return {
            field: settings[field]
            for field in (
                "email_enabled",
                "in_app_enabled",
                "browser_enabled",
                "daily_digest",
                "reminders_enabled",
                "include_expired",
            )
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def _fetch_reminder_settings(cursor):
    app_row = _get_application_row(cursor)
    if app_row is None:
        return None

    cursor.execute(
        """
        SELECT rule_code, name, interval_unit, interval_value, enabled
        FROM reminder_rules
        WHERE rule_code IN ('3_MONTHS', '2_MONTHS', '1_MONTH', 'DAILY', 'EXPIRY_DAY')
        ORDER BY
            CASE interval_unit WHEN 'months' THEN 0 ELSE 1 END,
            interval_value DESC
        """
    )
    settings = _serialize_row(
        app_row,
        ("reminders_enabled", "include_expired"),
    )
    settings["default_reminder_days"] = _decode_json_array(
        app_row["default_reminder_days"]
    )
    settings["rules"] = [
        _serialize_row(row, ("enabled",))
        for row in cursor.fetchall()
    ]
    return settings


def get_reminder_settings():
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        return _fetch_reminder_settings(cursor)
    finally:
        cursor.close()
        connection.close()


def update_reminder_settings(admin_id, fields):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        app_fields = {
            "reminders_enabled": fields.get("reminders_enabled"),
            "include_expired": fields.get("include_expired"),
        }
        app_fields = {
            field: value
            for field, value in app_fields.items()
            if field in fields
        }
        if "default_reminder_days" in fields:
            app_fields["default_reminder_days"] = json.dumps(
                fields["default_reminder_days"]
            )

        if app_fields:
            assignments = ", ".join(f"{field} = %s" for field in app_fields)
            values = [app_fields[field] for field in app_fields]
            values.append(admin_id)
            cursor.execute(
                f"""
                UPDATE application_settings
                SET {assignments}, updated_by = %s
                WHERE id = 1
                """,
                tuple(values),
            )

        if "rules" in fields:
            cursor.execute("SELECT rule_code FROM reminder_rules")
            existing_codes = {row["rule_code"] for row in cursor.fetchall()}
            requested_codes = {
                rule["rule_code"] for rule in fields["rules"]
            }
            missing_codes = requested_codes - existing_codes
            if missing_codes:
                raise SettingsRuleNotFoundError

            for rule in fields["rules"]:
                cursor.execute(
                    """
                    UPDATE reminder_rules
                    SET enabled = %s
                    WHERE rule_code = %s
                    """,
                    (rule["enabled"], rule["rule_code"]),
                )

        result = _fetch_reminder_settings(cursor)
        if result is None:
            raise SettingsRecordNotFoundError

        changed_fields = sorted(fields)
        _record_activity(
            cursor,
            admin_id,
            "Reminder Settings Updated",
            "Updated reminder settings and rules.",
            {"fields": changed_fields},
        )
        connection.commit()
        return result
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def create_reminder_rule(admin_id, fields):
    raise SettingsConstraintError(
        "New reminder rules are not allowed. Use the five supported reminder rules."
    )
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    rule_code = (
        f"CUSTOM_{fields['interval_unit'].upper()}_{fields['interval_value']}"
    )
    try:
        cursor.execute(
            "SELECT id FROM reminder_rules WHERE LOWER(name) = LOWER(%s)",
            (fields["name"],),
        )
        if cursor.fetchone() is not None:
            raise SettingsConstraintError
        cursor.execute(
            """
            INSERT INTO reminder_rules (
                rule_code, name, interval_unit, interval_value, enabled
            )
            VALUES (%s, %s, %s, %s, %s)
            """,
            (
                rule_code,
                fields["name"],
                fields["interval_unit"],
                fields["interval_value"],
                fields["enabled"],
            ),
        )
        _record_activity(
            cursor,
            admin_id,
            "Reminder Rule Created",
            f"Created the reminder rule {fields['name']}.",
            {"rule_code": rule_code},
        )
        connection.commit()
        return {
            "rule_code": rule_code,
            "name": fields["name"],
            "interval_unit": fields["interval_unit"],
            "interval_value": fields["interval_value"],
            "enabled": fields["enabled"],
        }
    except mysql.connector.IntegrityError as error:
        connection.rollback()
        if error.errno in {
            mysql.connector.errorcode.ER_DUP_ENTRY,
            mysql.connector.errorcode.ER_ROW_IS_REFERENCED_2,
        }:
            raise SettingsConstraintError from error
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def update_reminder_rule(admin_id, rule_code, fields):
    if rule_code not in SUPPORTED_REMINDER_RULES:
        raise SettingsRuleNotFoundError
    expected = SUPPORTED_REMINDER_RULES[rule_code]
    if "name" in fields and fields["name"] != expected[0]:
        raise SettingsConstraintError
    if "interval_unit" in fields and fields["interval_unit"] != expected[1]:
        raise SettingsConstraintError
    if "interval_value" in fields and fields["interval_value"] != expected[2]:
        raise SettingsConstraintError
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            "SELECT id, name FROM reminder_rules WHERE rule_code = %s",
            (rule_code,),
        )
        existing = cursor.fetchone()
        if existing is None:
            raise SettingsRuleNotFoundError

        if "name" in fields:
            cursor.execute(
                """
                SELECT id
                FROM reminder_rules
                WHERE LOWER(name) = LOWER(%s) AND rule_code <> %s
                """,
                (fields["name"], rule_code),
            )
            if cursor.fetchone() is not None:
                raise SettingsConstraintError

        assignments = ", ".join(f"{field} = %s" for field in fields)
        values = [fields[field] for field in fields]
        values.append(rule_code)
        cursor.execute(
            f"UPDATE reminder_rules SET {assignments} WHERE rule_code = %s",
            tuple(values),
        )
        cursor.execute(
            """
            SELECT rule_code, name, interval_unit, interval_value, enabled
            FROM reminder_rules
            WHERE rule_code = %s
            """,
            (rule_code,),
        )
        row = cursor.fetchone()
        _record_activity(
            cursor,
            admin_id,
            "Reminder Rule Updated",
            f"Updated the reminder rule {row['name']}.",
            {"fields": sorted(fields), "rule_code": rule_code},
        )
        connection.commit()
        return _serialize_row(row, ("enabled",))
    except mysql.connector.IntegrityError as error:
        connection.rollback()
        if error.errno in {
            mysql.connector.errorcode.ER_DUP_ENTRY,
            mysql.connector.errorcode.ER_ROW_IS_REFERENCED_2,
        }:
            raise SettingsConstraintError from error
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def delete_reminder_rule(admin_id, rule_code):
    if rule_code not in SUPPORTED_REMINDER_RULES:
        raise SettingsRuleNotFoundError
    raise SettingsConstraintError(
        "The five supported reminder rules cannot be deleted."
    )
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            "SELECT id, name FROM reminder_rules WHERE rule_code = %s",
            (rule_code,),
        )
        existing = cursor.fetchone()
        if existing is None:
            raise SettingsRuleNotFoundError
        cursor.execute(
            "DELETE FROM reminder_rules WHERE rule_code = %s",
            (rule_code,),
        )
        _record_activity(
            cursor,
            admin_id,
            "Reminder Rule Deleted",
            f"Deleted the reminder rule {existing['name']}.",
            {"rule_code": rule_code},
        )
        connection.commit()
    except mysql.connector.IntegrityError as error:
        connection.rollback()
        if error.errno == mysql.connector.errorcode.ER_ROW_IS_REFERENCED_2:
            raise SettingsConstraintError from error
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def _fetch_admin_preferences(cursor, admin_id):
    cursor.execute(
        """
        SELECT display_name, theme, compact_mode
        FROM admin_preferences
        WHERE admin_id = %s
        """,
        (admin_id,),
    )
    row = cursor.fetchone()
    return _serialize_row(row, ("compact_mode",)) if row else None


def get_admin_preferences(admin_id):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute("SELECT id FROM admins WHERE id = %s", (admin_id,))
        if cursor.fetchone() is None:
            raise SettingsRecordNotFoundError
        preferences = _fetch_admin_preferences(cursor, admin_id)
        if preferences is not None:
            return preferences
        return {
            "display_name": None,
            "theme": "system",
            "compact_mode": False,
        }
    finally:
        cursor.close()
        connection.close()


def update_admin_preferences(admin_id, fields):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute("SELECT id FROM admins WHERE id = %s", (admin_id,))
        if cursor.fetchone() is None:
            raise SettingsRecordNotFoundError
        cursor.execute(
            "INSERT IGNORE INTO admin_preferences (admin_id) VALUES (%s)",
            (admin_id,),
        )
        assignments = ", ".join(f"{field} = %s" for field in fields)
        values = [fields[field] for field in fields]
        values.append(admin_id)
        cursor.execute(
            f"""
            UPDATE admin_preferences
            SET {assignments}
            WHERE admin_id = %s
            """,
            tuple(values),
        )
        preferences = _fetch_admin_preferences(cursor, admin_id)
        if preferences is None:
            raise SettingsRecordNotFoundError
        _record_activity(
            cursor,
            admin_id,
            "Admin Preferences Updated",
            "Updated administrator display or appearance preferences.",
            {"fields": sorted(fields)},
        )
        connection.commit()
        return preferences
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def get_scheduler_settings():
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT
                enabled,
                execution_time,
                stop_all_messages,
                last_execution_at,
                next_execution_at
            FROM scheduler_settings
            WHERE id = 1
            """
        )
        return _serialize_row(
            cursor.fetchone(),
            ("enabled", "stop_all_messages"),
        )
    finally:
        cursor.close()
        connection.close()


def update_scheduler_settings(admin_id, fields):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        assignments = ", ".join(f"{field} = %s" for field in fields)
        values = [fields[field] for field in fields]
        values.append(admin_id)
        cursor.execute(
            f"""
            UPDATE scheduler_settings
            SET {assignments}, updated_by = %s
            WHERE id = 1
            """,
            tuple(values),
        )
        cursor.execute(
            """
            SELECT
                enabled,
                execution_time,
                stop_all_messages,
                last_execution_at,
                next_execution_at
            FROM scheduler_settings
            WHERE id = 1
            """
        )
        settings = _serialize_row(
            cursor.fetchone(),
            ("enabled", "stop_all_messages"),
        )
        if settings is None:
            raise SettingsRecordNotFoundError
        _record_activity(
            cursor,
            admin_id,
            "Scheduler Settings Updated",
            "Updated scheduler configuration.",
            {"fields": sorted(fields)},
        )
        connection.commit()
        return settings
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def _serialize_template(row):
    if row is None:
        return None
    template = _serialize_row(row, ("enabled",))
    template["subject"] = template["subject"] or ""
    return template


def get_notification_templates():
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT id, channel, name, subject, body, enabled, updated_at
            FROM notification_templates
            ORDER BY FIELD(channel, 'email', 'sms', 'slack')
            """
        )
        return [_serialize_template(row) for row in cursor.fetchall()]
    finally:
        cursor.close()
        connection.close()


def get_notification_template(channel):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT id, channel, name, subject, body, enabled, updated_at
            FROM notification_templates
            WHERE channel = %s
            """,
            (channel,),
        )
        return _serialize_template(cursor.fetchone())
    finally:
        cursor.close()
        connection.close()


def update_notification_template(admin_id, channel, fields):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT id
            FROM notification_templates
            WHERE channel = %s
            """,
            (channel,),
        )
        if cursor.fetchone() is None:
            return None

        assignments = ", ".join(f"{field} = %s" for field in fields)
        values = [fields[field] for field in fields]
        values.extend((admin_id, channel))
        cursor.execute(
            f"""
            UPDATE notification_templates
            SET {assignments}, updated_by = %s
            WHERE channel = %s
            """,
            tuple(values),
        )
        cursor.execute(
            """
            SELECT id, channel, name, subject, body, enabled, updated_at
            FROM notification_templates
            WHERE channel = %s
            """,
            (channel,),
        )
        template = _serialize_template(cursor.fetchone())
        _record_activity(
            cursor,
            admin_id,
            f"{channel.title()} Template Updated",
            f"Updated the {channel} notification template.",
            {"channel": channel, "fields": sorted(fields)},
        )
        connection.commit()
        return template
    except mysql.connector.IntegrityError as error:
        connection.rollback()
        if error.errno == mysql.connector.errorcode.ER_DUP_ENTRY:
            raise SettingsConstraintError from error
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()
