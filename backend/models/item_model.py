from datetime import date, datetime, time as datetime_time, timedelta
import time
from zoneinfo import ZoneInfo

import uuid

import mysql.connector

from database import get_db_connection
from models.activity_log_model import record_activity
from models.date_time_utils import as_local_datetime


class DatabaseUnavailableError(Exception):
    pass


class EmployeeNotFoundError(Exception):
    pass


class CompanyNotFoundError(Exception):
    pass


class DuplicateItemIdError(Exception):
    pass


SUPPORTED_REMINDER_RULE_CODES = (
    "6_MONTHS",
    "5_MONTHS",
    "4_MONTHS",
    "3_MONTHS",
    "2_MONTHS",
    "1_MONTH",
    "DAILY",
    "EXPIRY_DAY",
)


def _get_connection():
    connection = get_db_connection()

    if connection is None:
        raise DatabaseUnavailableError("Unable to connect to MySQL database.")

    return connection


def _serialize_item(row):
    if row is None:
        return None

    return {
        key: value.isoformat()
        if isinstance(value, (date, datetime, datetime_time))
        else value
        for key, value in row.items()
    }


def _time_as_iso(value):
    if isinstance(value, datetime_time):
        return value.isoformat()
    if isinstance(value, timedelta):
        seconds = int(value.total_seconds()) % (24 * 60 * 60)
        hours, remainder = divmod(seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        return datetime_time(hours, minutes, seconds).isoformat()
    return value


def _fetch_item_reminder_configuration(cursor, item_record_id):
    cursor.execute(
        """
        SELECT reminder_time, email_enabled, slack_enabled
        FROM item_reminder_settings
        WHERE item_record_id = %s
        """,
        (item_record_id,),
    )
    settings = cursor.fetchone() or {}
    cursor.execute(
        """
        SELECT rules.rule_code
        FROM item_reminder_rules AS selected
        JOIN reminder_rules AS rules
            ON rules.id = selected.reminder_rule_id
        WHERE selected.item_record_id = %s
        ORDER BY rules.interval_unit, rules.interval_value DESC
        """,
        (item_record_id,),
    )
    rule_codes = [
        row["rule_code"]
        for row in (cursor.fetchall() or [])
    ]
    cursor.execute(
        """
        SELECT recipient_id
        FROM item_reminder_recipients
        WHERE item_record_id = %s
        ORDER BY recipient_id
        """,
        (item_record_id,),
    )
    recipient_ids = [
        str(row["recipient_id"])
        for row in (cursor.fetchall() or [])
    ]
    reminder_time = _time_as_iso(settings.get("reminder_time"))
    return {
        "reminder_rule_codes": rule_codes,
        "reminder_time": reminder_time,
        "notification_channels": [
            channel
            for channel in ("email", "slack")
            if settings.get(f"{channel}_enabled", False) in (True, 1, "1")
        ],
        "recipient_ids": recipient_ids,
    }


def _fetch_item(cursor, item_id):
    cursor.execute(
        """
        SELECT
            i.id,
            i.item_id,
            i.item_name,
            i.category,
            i.company_id,
            c.company_name,
            i.employee_id,
            e.name AS employee_name,
            e.email AS employee_email,
            e.phone AS employee_phone,
            i.issue_date,
            i.expiry_date,
            i.renewal_duration_years,
            i.renewal_cycle_id,
            i.created_at,
            i.updated_at
        FROM items AS i
        LEFT JOIN employees AS e ON e.id = i.employee_id
        LEFT JOIN companies AS c ON c.id = i.company_id
        WHERE i.id = %s
        """,
        (item_id,),
    )

    item = _serialize_item(cursor.fetchone())
    if item is not None:
        item.update(_fetch_item_reminder_configuration(cursor, item_id))
    return item


def _save_item_reminder_configuration(
    cursor,
    item_record_id,
    company_id,
    configuration,
    existing=None,
):
    is_new = existing is None
    existing = existing or {}
    reminder_time = configuration.get(
        "reminder_time",
        existing.get("reminder_time"),
    )
    reminder_time = (
        datetime_time.fromisoformat(reminder_time)
        if isinstance(reminder_time, str) and reminder_time
        else reminder_time
    )
    selected_channels = configuration.get(
        "notification_channels",
        existing.get("notification_channels", []),
    )
    channel_set = set(selected_channels)
    if channel_set - {"email", "slack"}:
        raise ValueError("Only Email and Slack notification channels are supported.")
    rule_codes = configuration.get(
        "reminder_rule_codes",
        existing.get("reminder_rule_codes", []),
    )
    if set(rule_codes) - set(SUPPORTED_REMINDER_RULE_CODES):
        raise ValueError("One or more reminder rules are unsupported.")

    cursor.execute(
        """
        INSERT INTO item_reminder_settings (
            item_record_id,
            reminder_time,
            email_enabled,
            slack_enabled
        )
        VALUES (%s, %s, %s, %s)
        ON DUPLICATE KEY UPDATE
            reminder_time = VALUES(reminder_time),
            email_enabled = VALUES(email_enabled),
            slack_enabled = VALUES(slack_enabled)
        """,
        (
            item_record_id,
            reminder_time,
            int("email" in channel_set),
            int("slack" in channel_set),
        ),
    )

    if "reminder_rule_codes" in configuration or is_new:
        cursor.execute(
            "DELETE FROM item_reminder_rules WHERE item_record_id = %s",
            (item_record_id,),
        )
        if rule_codes:
            placeholders = ", ".join(["%s"] * len(rule_codes))
            cursor.execute(
                f"""
                SELECT id, rule_code
                FROM reminder_rules
                WHERE rule_code IN ({placeholders})
                """,
                tuple(rule_codes),
            )
            rules_by_code = {
                row["rule_code"]: row["id"]
                for row in (cursor.fetchall() or [])
            }
            if set(rules_by_code) != set(rule_codes):
                raise ValueError("One or more reminder rules are unavailable.")
            for rule_code in rule_codes:
                cursor.execute(
                    """
                    INSERT INTO item_reminder_rules (
                        item_record_id,
                        reminder_rule_id
                    )
                    VALUES (%s, %s)
                    """,
                    (item_record_id, rules_by_code[rule_code]),
                )

    if "recipient_ids" in configuration or is_new:
        recipient_ids = configuration.get(
            "recipient_ids",
            existing.get("recipient_ids", []),
        )
        cursor.execute(
            "DELETE FROM item_reminder_recipients WHERE item_record_id = %s",
            (item_record_id,),
        )
        if recipient_ids:
            placeholders = ", ".join(["%s"] * len(recipient_ids))
            cursor.execute(
                f"""
                SELECT id, company_id, status
                FROM recipients
                WHERE id IN ({placeholders})
                """,
                tuple(recipient_ids),
            )
            valid_recipients = {
                str(row["id"])
                for row in (cursor.fetchall() or [])
                if (
                    row["company_id"] == company_id
                    and row["status"] == "active"
                )
            }
            if valid_recipients != {str(value) for value in recipient_ids}:
                raise ValueError(
                    "Selected recipients must be active and belong to the item's company."
                )
            for recipient_id in recipient_ids:
                cursor.execute(
                    """
                    INSERT INTO item_reminder_recipients (
                        item_record_id,
                        recipient_id
                    )
                    VALUES (%s, %s)
                    """,
                    (item_record_id, recipient_id),
                )


def _require_employee(cursor, employee_id):
    if employee_id is None:
        return
    cursor.execute(
        "SELECT id FROM employees WHERE id = %s",
        (employee_id,),
    )

    if cursor.fetchone() is None:
        raise EmployeeNotFoundError("Selected employee does not exist.")


def _require_company(cursor, company_id, active_only=False):
    query = "SELECT id FROM companies WHERE id = %s"
    if active_only:
        cursor.execute("SHOW COLUMNS FROM companies")
        available_columns = {
            column["Field"]
            for column in cursor.fetchall()
        }
        if "is_active" in available_columns:
            query += " AND is_active = 1"
    cursor.execute(query, (company_id,))
    if cursor.fetchone() is None:
        raise CompanyNotFoundError("Selected company does not exist or is inactive.")


def _raise_integrity_error(error):
    if error.errno == mysql.connector.errorcode.ER_NO_REFERENCED_ROW_2:
        if "company" in str(getattr(error, "msg", "")).lower():
            raise CompanyNotFoundError(
                "Selected company does not exist."
            ) from error
        raise EmployeeNotFoundError(
            "Selected employee does not exist."
        ) from error

    if error.errno == mysql.connector.errorcode.ER_DUP_ENTRY:
        raise DuplicateItemIdError("Item ID already exists.") from error

    raise error


def get_all_items(filters=None):
    filters = filters or {}
    status_now = None
    if filters.get("expiry_status"):
        settings_connection = _get_connection()
        settings_cursor = settings_connection.cursor(dictionary=True)
        try:
            settings_cursor.execute(
                "SELECT timezone FROM application_settings WHERE id = 1"
            )
            settings = settings_cursor.fetchone()
            if settings is None or not settings.get("timezone"):
                raise RuntimeError("The application timezone is not configured.")
            status_now = datetime.now(
                ZoneInfo(settings["timezone"])
            ).replace(tzinfo=None)
        finally:
            settings_cursor.close()
            settings_connection.close()

    conditions = []
    values = []

    search = filters.get("search")
    if search:
        search_value = f"%{search.lower()}%"
        conditions.append(
            """
            (
                LOWER(i.item_id) LIKE %s
                OR LOWER(i.item_name) LIKE %s
                OR LOWER(i.category) LIKE %s
                OR LOWER(e.name) LIKE %s
                OR LOWER(e.email) LIKE %s
                OR LOWER(c.company_name) LIKE %s
            )
            """
        )
        values.extend([search_value] * 6)

    for field, column in (
        ("item_id", "i.item_id"),
        ("item_name", "i.item_name"),
    ):
        value = filters.get(field)
        if value:
            conditions.append(f"LOWER({column}) LIKE %s")
            values.append(f"%{value.lower()}%")

    category = filters.get("category")
    if category:
        conditions.append("LOWER(i.category) = %s")
        values.append(category.lower())

    employee = filters.get("employee")
    if employee:
        employee_value = f"%{employee.lower()}%"
        conditions.append(
            "(LOWER(e.name) LIKE %s OR LOWER(e.email) LIKE %s)"
        )
        values.extend((employee_value, employee_value))

    employee_id = filters.get("employee_id")
    if employee_id is not None:
        conditions.append("i.employee_id = %s")
        values.append(employee_id)

    company_id = filters.get("company_id")
    if company_id is not None:
        conditions.append("i.company_id = %s")
        values.append(company_id)

    expiry_date = filters.get("expiry_date")
    if expiry_date:
        day_start = datetime.combine(expiry_date, datetime_time.min)
        conditions.append("i.expiry_date >= %s AND i.expiry_date < %s")
        values.extend((day_start, day_start + timedelta(days=1)))

    expiry_from = filters.get("expiry_from")
    if expiry_from:
        conditions.append("i.expiry_date >= %s")
        values.append(datetime.combine(expiry_from, datetime_time.min))

    expiry_to = filters.get("expiry_to")
    if expiry_to:
        conditions.append("i.expiry_date < %s")
        values.append(
            datetime.combine(expiry_to + timedelta(days=1), datetime_time.min)
        )

    expiry_status = filters.get("expiry_status")
    if expiry_status:
        soon_end = status_now + timedelta(days=7)
        upcoming_end = status_now + timedelta(days=30)
        status_conditions = {
            "expired": ("i.expiry_date < %s", (status_now,)),
            "expiring soon": (
                "i.expiry_date >= %s AND i.expiry_date <= %s",
                (status_now, soon_end),
            ),
            "upcoming": (
                "i.expiry_date > %s AND i.expiry_date <= %s",
                (soon_end, upcoming_end),
            ),
            "active": ("i.expiry_date > %s", (upcoming_end,)),
        }
        condition, status_values = status_conditions[expiry_status.lower()]
        conditions.append(condition)
        values.extend(status_values)

    where_clause = (
        f"WHERE {' AND '.join(conditions)}"
        if conditions
        else ""
    )
    query = f"""
        SELECT
            i.id,
            i.item_id,
            i.item_name,
            i.category,
            i.company_id,
            c.company_name,
            i.employee_id,
            e.name AS employee_name,
            e.email AS employee_email,
            e.phone AS employee_phone,
            i.issue_date,
            i.expiry_date,
            i.renewal_duration_years,
            i.renewal_cycle_id,
            i.created_at,
            i.updated_at
        FROM items AS i
        LEFT JOIN employees AS e ON e.id = i.employee_id
        LEFT JOIN companies AS c ON c.id = i.company_id
        {where_clause}
        ORDER BY i.id DESC
    """

    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(query, tuple(values))
        return [_serialize_item(row) for row in cursor.fetchall()]
    finally:
        cursor.close()
        connection.close()


def get_item_by_id(item_id):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        return _fetch_item(cursor, item_id)
    finally:
        cursor.close()
        connection.close()


def add_item(
    item_name,
    category,
    company_id,
    employee_id,
    issue_date,
    expiry_date,
    item_code=None,
    admin_id=None,
    reminder_configuration=None,
):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        _require_company(cursor, company_id, active_only=True)
        _require_employee(cursor, employee_id)

        if item_code is not None:
            item_codes = [item_code]
        else:
            generated_prefix = f"ITEM-{time.time_ns() // 1_000_000}"
            item_codes = [
                generated_prefix if suffix == 0
                else f"{generated_prefix}-{suffix}"
                for suffix in range(10)
            ]
        renewal_cycle_id = str(uuid.uuid4())

        for attempt, candidate_code in enumerate(item_codes):
            try:
                cursor.execute(
                    """
                    INSERT INTO items (
                        item_id,
                        item_name,
                        category,
                        company_id,
                        employee_id,
                        issue_date,
                        expiry_date,
                        renewal_cycle_id
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        candidate_code,
                        item_name,
                        category,
                        company_id,
                        employee_id,
                        issue_date,
                        expiry_date,
                        renewal_cycle_id,
                    ),
                )
                created_id = cursor.lastrowid
                _save_item_reminder_configuration(
                    cursor,
                    created_id,
                    company_id,
                    reminder_configuration or {},
                )
                created_item = _fetch_item(cursor, created_id)
                record_activity(
                    cursor,
                    admin_id,
                    "Items",
                    "Item Added",
                    "Added an item.",
                    entity_type="item",
                    entity_id=created_item["item_id"],
                    employee_id=employee_id,
                    item_record_id=created_id,
                    details={"changed_fields": [
                        "item_name",
                        "category",
                        "company_id",
                        "employee_id",
                        "issue_date",
                        "expiry_date",
                    ]},
                )
                connection.commit()
                return created_item
            except mysql.connector.IntegrityError as error:
                connection.rollback()
                if (
                    item_code is not None
                    and error.errno == mysql.connector.errorcode.ER_DUP_ENTRY
                ):
                    raise DuplicateItemIdError(
                        "Item ID already exists."
                    ) from error
                if (
                    item_code is None
                    and error.errno == mysql.connector.errorcode.ER_DUP_ENTRY
                ):
                    if attempt < len(item_codes) - 1:
                        continue
                    raise DuplicateItemIdError(
                        "Unable to generate a unique item ID."
                    ) from error
                _raise_integrity_error(error)

        raise DuplicateItemIdError("Unable to generate a unique item ID.")
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def update_item(
    item_id,
    item_name,
    category,
    company_id,
    employee_id,
    issue_date,
    expiry_date,
    admin_id=None,
    reminder_configuration=None,
):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        existing_item = _fetch_item(cursor, item_id)
        if existing_item is None:
            return None

        updated_fields = {
            "item_name": item_name,
            "category": category,
            "company_id": company_id,
            "employee_id": employee_id,
            "issue_date": issue_date,
            "expiry_date": expiry_date,
        }

        def field_changed(field, new_value):
            old_value = existing_item.get(field)
            if field in {"issue_date", "expiry_date"}:
                return as_local_datetime(old_value) != as_local_datetime(new_value)
            return old_value != new_value

        changed_fields = [
            field
            for field, value in updated_fields.items()
            if field_changed(field, value)
        ]
        expiry_schedule_changed = "expiry_date" in changed_fields

        _require_company(cursor, company_id)
        _require_employee(cursor, employee_id)
        if reminder_configuration is not None:
            reminder_configuration = dict(reminder_configuration)
            if (
                company_id != existing_item["company_id"]
                and "recipient_ids" not in reminder_configuration
            ):
                reminder_configuration["recipient_ids"] = []
            _save_item_reminder_configuration(
                cursor,
                item_id,
                company_id,
                reminder_configuration,
                existing=existing_item,
            )
        renewal_cycle_id = existing_item["renewal_cycle_id"]

        cursor.execute(
            """
            UPDATE items
            SET item_name = %s,
                category = %s,
                company_id = %s,
                employee_id = %s,
                issue_date = %s,
                expiry_date = %s,
                renewal_cycle_id = %s
            WHERE id = %s
            """,
            (
                item_name,
                category,
                company_id,
                employee_id,
                issue_date,
                expiry_date,
                renewal_cycle_id,
                item_id,
            ),
        )
        updated_item = _fetch_item(cursor, item_id)
        if changed_fields:
            activity_details = {"changed_fields": changed_fields}
            if expiry_schedule_changed:
                activity_details["expiry_schedule_changed"] = True
            record_activity(
                cursor,
                admin_id,
                "Items",
                "Item Updated",
                "Updated an item.",
                entity_type="item",
                entity_id=updated_item["item_id"],
                employee_id=employee_id,
                item_record_id=item_id,
                details=activity_details,
            )
        connection.commit()
        return updated_item
    except mysql.connector.IntegrityError as error:
        connection.rollback()
        _raise_integrity_error(error)
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def delete_item(item_id, admin_id=None):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        item = _fetch_item(cursor, item_id)
        if item is None:
            return False

        record_activity(
            cursor,
            admin_id,
            "Items",
            "Item Deleted",
            "Deleted an item.",
            entity_type="item",
            entity_id=item["item_id"],
            employee_id=item["employee_id"],
            item_record_id=item_id,
        )
        cursor.execute("DELETE FROM items WHERE id = %s", (item_id,))
        deleted = cursor.rowcount > 0
        connection.commit()
        return deleted
    except mysql.connector.Error:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()
