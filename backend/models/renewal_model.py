import calendar
import json
import uuid
from datetime import date, datetime
from zoneinfo import ZoneInfo

from database import get_db_connection
from models.activity_log_model import record_activity
from models.date_time_utils import (
    as_local_datetime,
    format_display_datetime,
    parse_local_datetime,
)


class RenewalDatabaseUnavailableError(Exception):
    pass


class RenewalValidationError(Exception):
    pass


class RenewalNotFoundError(Exception):
    pass


class RenewalAlreadyCompletedError(Exception):
    pass


def _get_connection():
    connection = get_db_connection()
    if connection is None:
        raise RenewalDatabaseUnavailableError
    return connection


def _parse_iso_datetime(value, field_name):
    try:
        return parse_local_datetime(value, field_name)
    except ValueError as error:
        raise RenewalValidationError(str(error)) from error


def _normalize_datetime(value, field_name):
    if isinstance(value, str):
        return _parse_iso_datetime(value, field_name)
    try:
        return as_local_datetime(value)
    except ValueError as error:
        raise RenewalValidationError(str(error)) from error


def _add_years(value, years):
    try:
        value = as_local_datetime(value)
        day = min(
            value.day,
            calendar.monthrange(value.year + years, value.month)[1],
        )
        return value.replace(year=value.year + years, day=day)
    except (OverflowError, ValueError) as error:
        raise RenewalValidationError("Renewal duration produces an invalid date.") from error


def _serialize_item(row):
    return {
        "id": row["id"],
        "item_id": row["item_id"],
        "item_name": row["item_name"],
        "employee_id": row["employee_id"],
        "employee_name": row["employee_name"],
        "issue_date": row["issue_date"].isoformat(),
        "expiry_date": row["expiry_date"].isoformat(),
        "renewal_duration_years": int(row["renewal_duration_years"]),
        "renewal_cycle_id": row["renewal_cycle_id"],
    }


def _fetch_item(cursor, item_id):
    cursor.execute(
        """
        SELECT
            i.id,
            i.item_id,
            i.item_name,
            i.employee_id,
            e.name AS employee_name,
            i.issue_date,
            i.expiry_date,
            i.renewal_duration_years,
            i.renewal_cycle_id
        FROM items AS i
        LEFT JOIN employees AS e ON e.id = i.employee_id
        WHERE i.id = %s
        """,
        (item_id,),
    )
    row = cursor.fetchone()
    if row is None:
        raise RenewalNotFoundError("Item or employee relationship was not found.")
    return row


def calculate_new_expiry(
    item_row,
    renewal_method,
    renewal_date=None,
    manual_expiry_date=None,
    renewal_duration_years=None,
):
    if renewal_method not in {
        "extend_existing_expiry",
        "renewal_date",
        "manual",
    }:
        raise RenewalValidationError("renewal_method is not supported.")

    duration = (
        renewal_duration_years
        if renewal_duration_years is not None
        else int(item_row["renewal_duration_years"])
    )
    if isinstance(duration, bool) or not isinstance(duration, int):
        raise RenewalValidationError(
            "renewal_duration_years must be a positive integer."
        )
    if not 1 <= duration <= 100:
        raise RenewalValidationError(
            "renewal_duration_years must be between 1 and 100."
        )

    if renewal_method == "extend_existing_expiry":
        return _add_years(item_row["expiry_date"], duration), duration

    if renewal_method == "renewal_date":
        if renewal_date is None:
            raise RenewalValidationError("renewal_date is required.")
        parsed_renewal_date = _normalize_datetime(renewal_date, "renewal_date")
        return _add_years(parsed_renewal_date, duration), duration

    if manual_expiry_date is None:
        raise RenewalValidationError("manual_expiry_date is required.")
    parsed_manual_expiry = _normalize_datetime(
        manual_expiry_date,
        "manual_expiry_date",
    )
    if parsed_manual_expiry < as_local_datetime(item_row["issue_date"]):
        raise RenewalValidationError(
            "new_expiry_date cannot be earlier than issue_date."
        )
    return parsed_manual_expiry, duration


def get_renewal_preview(item_id, payload):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        row = _fetch_item(cursor, item_id)
        renewal_method = payload.get("renewal_method")
        renewal_date_value = payload.get("renewal_date")
        renewal_date = (
            _parse_iso_datetime(renewal_date_value, "renewal_date")
            if renewal_date_value
            else None
        )
        duration_value = payload.get("renewal_duration_years")
        duration = None
        if duration_value is not None:
            if isinstance(duration_value, bool) or not isinstance(duration_value, int):
                raise RenewalValidationError(
                    "renewal_duration_years must be a positive integer."
                )
            duration = duration_value
        manual_expiry = payload.get("manual_expiry_date")
        new_expiry, duration = calculate_new_expiry(
            row,
            renewal_method,
            renewal_date=renewal_date,
            manual_expiry_date=manual_expiry,
            renewal_duration_years=duration,
        )
        return {
            "item": _serialize_item(row),
            "renewal_method": renewal_method,
            "renewal_date": renewal_date.isoformat() if renewal_date else None,
            "proposed_new_expiry_date": new_expiry.isoformat(),
            "renewal_duration_years": duration,
        }
    finally:
        cursor.close()
        connection.close()


def confirm_renewal(
    item_id,
    payload,
    admin_id=None,
    confirmed_via="web",
):
    if not isinstance(payload, dict):
        raise RenewalValidationError("A JSON object is required.")

    renewal_method = payload.get("renewal_method")
    renewal_date_value = payload.get("renewal_date")
    renewal_date = (
        _parse_iso_datetime(renewal_date_value, "renewal_date")
        if renewal_date_value
        else None
    )
    duration_value = payload.get("renewal_duration_years")
    duration = None
    if duration_value is not None:
        if isinstance(duration_value, bool) or not isinstance(duration_value, int):
            raise RenewalValidationError(
                "renewal_duration_years must be a positive integer."
            )
        duration = duration_value

    issue_date_value = payload.get("issue_date")
    issue_date = (
        _parse_iso_datetime(issue_date_value, "issue_date")
        if issue_date_value
        else None
    )

    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute("SELECT timezone FROM application_settings WHERE id = 1")
        app_settings = cursor.fetchone()
        if app_settings is None or not app_settings.get("timezone"):
            raise RenewalNotFoundError("Application timezone was not found.")
        timezone_name = app_settings["timezone"]
        if renewal_date is None:
            renewal_date = datetime.now(
                ZoneInfo(timezone_name)
            ).replace(tzinfo=None)

        cursor.execute("SELECT id FROM items WHERE id = %s FOR UPDATE", (item_id,))
        if cursor.fetchone() is None:
            raise RenewalNotFoundError("Item was not found.")
        row = _fetch_item(cursor, item_id)

        expected_expiry = payload.get("expected_expiry_date")
        if expected_expiry:
            expected = _parse_iso_datetime(
                expected_expiry,
                "expected_expiry_date",
            )
            if expected != as_local_datetime(row["expiry_date"]):
                raise RenewalValidationError(
                    "The certificate changed after this confirmation was opened."
                )

        cursor.execute(
            """
            SELECT id
            FROM certificate_renewals
            WHERE item_record_id = %s AND previous_cycle_id = %s
            """,
            (item_id, row["renewal_cycle_id"]),
        )
        if cursor.fetchone() is not None:
            raise RenewalAlreadyCompletedError(
                "This certificate expiry cycle has already been renewed."
            )

        new_expiry, duration = calculate_new_expiry(
            row,
            renewal_method,
            renewal_date=renewal_date if renewal_method == "renewal_date" else None,
            manual_expiry_date=payload.get("manual_expiry_date"),
            renewal_duration_years=duration,
        )

        if issue_date is not None and issue_date > new_expiry:
            raise RenewalValidationError(
                "issue_date cannot be later than the new expiry date."
            )
        preserved_issue_date = issue_date or row["issue_date"]
        previous_cycle_id = row["renewal_cycle_id"]
        if not previous_cycle_id:
            previous_cycle_id = str(uuid.uuid4())
        new_cycle_id = str(uuid.uuid4())
        confirmed_at = datetime.now(
            ZoneInfo(timezone_name)
        ).replace(tzinfo=None)

        cursor.execute(
            """
            UPDATE items
            SET
                issue_date = %s,
                expiry_date = %s,
                renewal_duration_years = %s,
                renewal_cycle_id = %s
            WHERE id = %s
            """,
            (
                preserved_issue_date,
                new_expiry,
                duration,
                new_cycle_id,
                item_id,
            ),
        )

        cursor.execute(
            """
            INSERT INTO certificate_renewals (
                item_record_id,
                employee_id,
                previous_issue_date,
                previous_expiry_date,
                new_issue_date,
                new_expiry_date,
                renewal_method,
                renewal_duration_years,
                previous_cycle_id,
                new_cycle_id,
                confirmed_by_admin_id,
                confirmed_via,
                confirmed_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                item_id,
                row["employee_id"],
                row["issue_date"],
                row["expiry_date"],
                preserved_issue_date,
                new_expiry,
                renewal_method,
                duration,
                previous_cycle_id,
                new_cycle_id,
                admin_id,
                confirmed_via,
                confirmed_at,
            ),
        )

        employee_description = (
            f" for {row['employee_name']}"
            if row["employee_name"]
            else ""
        )
        record_activity(
            cursor,
            admin_id,
            "Certificates",
            "Certificate Renewed",
            (
                f"Renewed {row['item_name']}{employee_description}: "
                f"{format_display_datetime(row['expiry_date'])} to "
                f"{format_display_datetime(new_expiry)}."
            ),
            entity_type="certificate_renewal",
            entity_id=new_cycle_id,
            employee_id=row["employee_id"],
            item_record_id=item_id,
            details={
                "previous_issue_date": row["issue_date"].isoformat(),
                "previous_expiry_date": row["expiry_date"].isoformat(),
                "renewal_date": renewal_date.isoformat(),
                "new_expiry_date": new_expiry.isoformat(),
                "renewal_method": renewal_method,
                "renewal_duration_years": duration,
                "previous_cycle_id": previous_cycle_id,
                "new_cycle_id": new_cycle_id,
                "confirmed_via": confirmed_via,
            },
        )
        connection.commit()
        return {
            "item": {
                **_serialize_item(
                    {
                        **row,
                        "issue_date": preserved_issue_date,
                        "expiry_date": new_expiry,
                        "renewal_duration_years": duration,
                        "renewal_cycle_id": new_cycle_id,
                    }
                )
            },
            "previous_expiry_date": row["expiry_date"].isoformat(),
            "new_expiry_date": new_expiry.isoformat(),
            "renewal_method": renewal_method,
            "renewal_cycle_id": new_cycle_id,
        }
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()
