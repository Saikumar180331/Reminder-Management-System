from datetime import date, datetime

import mysql.connector

from database import get_db_connection
from models.activity_log_model import record_activity


class DatabaseUnavailableError(Exception):
    pass


class EmployeeNotFoundError(Exception):
    pass


class CompanyNotFoundError(Exception):
    pass


class ItemNotFoundError(Exception):
    pass


class ItemCompanyMismatchError(Exception):
    pass


class DuplicateRecipientError(Exception):
    pass


class RecipientInUseError(Exception):
    pass


def _get_connection():
    connection = get_db_connection()
    if connection is None:
        raise DatabaseUnavailableError("Unable to connect to MySQL database.")
    return connection


def _serialize_recipient(row):
    if row is None:
        return None

    recipient = {
        key: value.isoformat() if isinstance(value, (date, datetime)) else value
        for key, value in row.items()
    }
    recipient["id"] = str(recipient["id"])
    for field in ("email_enabled", "sms_enabled", "slack_enabled"):
        recipient[field] = bool(recipient[field])
    return recipient


def _fetch_recipient(cursor, recipient_id):
    cursor.execute(
        """
        SELECT
            r.id,
            r.employee_id,
            e.name AS employee_name,
            e.email AS employee_email,
            e.phone AS employee_phone,
            r.company_id,
            r.email,
            c.company_name,
            r.item_record_id,
            i.item_id,
            i.item_name,
            r.email_enabled,
            r.sms_enabled,
            r.slack_enabled,
            r.slack_user_id,
            r.slack_channel,
            r.status,
            r.created_at,
            CAST(ROUND(UNIX_TIMESTAMP(r.created_at) * 1000) AS UNSIGNED)
                AS created_at_ms,
            r.updated_at
        FROM recipients AS r
        LEFT JOIN employees AS e ON e.id = r.employee_id
        LEFT JOIN companies AS c ON c.id = r.company_id
        LEFT JOIN items AS i ON i.id = r.item_record_id
        WHERE r.id = %s
        """,
        (recipient_id,),
    )
    return _serialize_recipient(cursor.fetchone())


def get_all_recipients(filters=None):
    filters = filters or {}
    conditions = []
    values = []

    search = filters.get("search")
    if search:
        search_value = f"%{search.lower()}%"
        conditions.append(
            """
            (
                LOWER(CAST(r.id AS CHAR)) LIKE %s
                OR LOWER(CAST(r.employee_id AS CHAR)) LIKE %s
                OR LOWER(COALESCE(e.name, '')) LIKE %s
                OR LOWER(COALESCE(e.email, '')) LIKE %s
                OR LOWER(COALESCE(r.email, '')) LIKE %s
                OR LOWER(COALESCE(e.phone, '')) LIKE %s
                OR LOWER(COALESCE(r.slack_user_id, '')) LIKE %s
                OR LOWER(COALESCE(r.slack_channel, '')) LIKE %s
                OR LOWER(COALESCE(c.company_name, '')) LIKE %s
                OR LOWER(COALESCE(i.item_name, '')) LIKE %s
            )
            """
        )
        values.extend([search_value] * 10)

    channel_columns = {
        "email": "r.email_enabled",
        "sms": "r.sms_enabled",
        "slack": "r.slack_enabled",
    }
    channel = filters.get("channel")
    if channel:
        conditions.append(f"{channel_columns[channel]} = 1")

    status = filters.get("status")
    if status:
        conditions.append("r.status = %s")
        values.append(status)

    where_clause = (
        f"WHERE {' AND '.join(conditions)}"
        if conditions
        else ""
    )
    query = f"""
        SELECT
            r.id,
            r.employee_id,
            e.name AS employee_name,
            e.email AS employee_email,
            e.phone AS employee_phone,
            r.company_id,
            r.email,
            c.company_name,
            r.item_record_id,
            i.item_id,
            i.item_name,
            r.email_enabled,
            r.sms_enabled,
            r.slack_enabled,
            r.slack_user_id,
            r.slack_channel,
            r.status,
            r.created_at,
            CAST(ROUND(UNIX_TIMESTAMP(r.created_at) * 1000) AS UNSIGNED)
                AS created_at_ms,
            r.updated_at
        FROM recipients AS r
        LEFT JOIN employees AS e ON e.id = r.employee_id
        LEFT JOIN companies AS c ON c.id = r.company_id
        LEFT JOIN items AS i ON i.id = r.item_record_id
        {where_clause}
        ORDER BY r.created_at DESC, r.id DESC
    """

    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(query, tuple(values))
        return [_serialize_recipient(row) for row in cursor.fetchall()]
    finally:
        cursor.close()
        connection.close()


def get_available_employees():
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute(
            """
            SELECT e.id, e.name, e.email, e.phone
            FROM employees AS e
            WHERE NOT EXISTS (
                SELECT 1
                FROM recipients AS r
                WHERE r.employee_id = e.id
            )
            ORDER BY e.id DESC
            """
        )
        return cursor.fetchall()
    finally:
        cursor.close()
        connection.close()


def get_recipient_by_id(recipient_id):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        return _fetch_recipient(cursor, recipient_id)
    finally:
        cursor.close()
        connection.close()


def _raise_integrity_error(error):
    if error.errno == mysql.connector.errorcode.ER_DUP_ENTRY:
        raise DuplicateRecipientError(
            "This employee already has a recipient assignment."
        ) from error

    if error.errno == mysql.connector.errorcode.ER_NO_REFERENCED_ROW_2:
        raise ItemCompanyMismatchError(
            "The selected company, item, or employee no longer exists."
        ) from error

    raise error


def _validate_company_item(cursor, company_id, item_record_id):
    cursor.execute(
        "SELECT id FROM companies WHERE id = %s",
        (company_id,),
    )
    if cursor.fetchone() is None:
        raise CompanyNotFoundError("Selected company does not exist.")

    cursor.execute(
        "SELECT company_id FROM items WHERE id = %s",
        (item_record_id,),
    )
    item = cursor.fetchone()
    if item is None:
        raise ItemNotFoundError("Selected item does not exist.")
    if item["company_id"] is None or int(item["company_id"]) != company_id:
        raise ItemCompanyMismatchError(
            "Selected item does not belong to the selected company."
        )


def _validate_employee(cursor, employee_id):
    if employee_id is None:
        return
    cursor.execute(
        "SELECT id FROM employees WHERE id = %s",
        (employee_id,),
    )
    if cursor.fetchone() is None:
        raise EmployeeNotFoundError("Selected employee does not exist.")


def create_recipient(company_id, item_record_id, employee_id, fields, admin_id=None):
    allowed_fields = (
        "email",
        "email_enabled",
        "sms_enabled",
        "slack_enabled",
        "slack_user_id",
        "slack_channel",
        "status",
    )
    columns = ["company_id", "item_record_id", "employee_id"]
    values = [company_id, item_record_id, employee_id]
    for field in allowed_fields:
        if field in fields:
            columns.append(field)
            values.append(fields[field])

    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        _validate_company_item(cursor, company_id, item_record_id)
        _validate_employee(cursor, employee_id)

        placeholders = ", ".join(["%s"] * len(columns))
        column_list = ", ".join(columns)
        cursor.execute(
            f"""
            INSERT INTO recipients ({column_list})
            VALUES ({placeholders})
            """,
            tuple(values),
        )
        recipient = _fetch_recipient(cursor, cursor.lastrowid)
        record_activity(
            cursor,
            admin_id,
            "Recipients",
            "Recipient Added",
            "Added a reminder recipient.",
            entity_type="recipient",
            entity_id=recipient["id"],
            employee_id=employee_id,
            details={
                "changed_fields": sorted(
                    field
                    for field in fields
                    if field in {
                        "company_id",
                        "item_record_id",
                        "email",
                        "email_enabled",
                        "sms_enabled",
                        "slack_enabled",
                        "status",
                    }
                )
            },
        )
        connection.commit()
        return recipient
    except mysql.connector.IntegrityError as error:
        connection.rollback()
        _raise_integrity_error(error)
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def update_recipient(recipient_id, fields, admin_id=None):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        existing_recipient = _fetch_recipient(cursor, recipient_id)
        if existing_recipient is None:
            return None

        if "company_id" in fields:
            _validate_company_item(
                cursor,
                fields["company_id"],
                fields["item_record_id"],
            )
        if "employee_id" in fields:
            _validate_employee(cursor, fields["employee_id"])

        changed_fields = [
            field
            for field, value in fields.items()
            if existing_recipient[field] != value
        ]
        assignments = ", ".join(f"{field} = %s" for field in fields)
        values = [fields[field] for field in fields]
        values.append(recipient_id)
        cursor.execute(
            f"UPDATE recipients SET {assignments} WHERE id = %s",
            tuple(values),
        )
        recipient = _fetch_recipient(cursor, recipient_id)
        if changed_fields:
            record_activity(
                cursor,
                admin_id,
                "Recipients",
                "Recipient Updated",
                "Updated a reminder recipient.",
                entity_type="recipient",
                entity_id=recipient_id,
                employee_id=recipient["employee_id"],
                details={"changed_fields": changed_fields},
            )
        connection.commit()
        return recipient
    except mysql.connector.IntegrityError as error:
        connection.rollback()
        _raise_integrity_error(error)
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def delete_recipient(recipient_id, admin_id=None):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        recipient = _fetch_recipient(cursor, recipient_id)
        if recipient is None:
            return False

        record_activity(
            cursor,
            admin_id,
            "Recipients",
            "Recipient Deleted",
            "Deleted a reminder recipient.",
            entity_type="recipient",
            entity_id=recipient_id,
            employee_id=recipient["employee_id"],
        )
        cursor.execute(
            "DELETE FROM recipients WHERE id = %s",
            (recipient_id,),
        )
        deleted = cursor.rowcount > 0
        connection.commit()
        return deleted
    except mysql.connector.IntegrityError as error:
        connection.rollback()
        if error.errno == mysql.connector.errorcode.ER_ROW_IS_REFERENCED_2:
            raise RecipientInUseError(
                "Recipient is referenced by reminder history and cannot be deleted."
            ) from error
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()
