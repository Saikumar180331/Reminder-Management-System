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


def _get_connection():
    connection = get_db_connection()

    if connection is None:
        raise DatabaseUnavailableError("Unable to connect to MySQL database.")

    return connection


def _serialize_item(row):
    if row is None:
        return None

    return {
        key: value.isoformat() if isinstance(value, (date, datetime)) else value
        for key, value in row.items()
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

    return _serialize_item(cursor.fetchone())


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
                        expiry_date
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        candidate_code,
                        item_name,
                        category,
                        company_id,
                        employee_id,
                        issue_date,
                        expiry_date,
                    ),
                )
                created_id = cursor.lastrowid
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
        renewal_cycle_id = existing_item["renewal_cycle_id"]
        if (
            employee_id != existing_item["employee_id"]
            or company_id != existing_item.get("company_id")
            or expiry_schedule_changed
        ):
            renewal_cycle_id = str(uuid.uuid4())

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
