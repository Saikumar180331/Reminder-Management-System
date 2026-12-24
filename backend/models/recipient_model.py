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


class InactiveCompanyError(Exception):
    pass


class ItemNotFoundError(Exception):
    pass


class ItemCompanyMismatchError(Exception):
    pass


class InvalidCompanyEmailSelectionError(Exception):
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


def _attach_company_email_addresses(cursor, recipients):
    if not recipients:
        return recipients

    recipient_ids = [recipient["id"] for recipient in recipients]
    placeholders = ", ".join(["%s"] * len(recipient_ids))
    cursor.execute(
        f"""
        SELECT
            rea.recipient_id,
            cea.id,
            cea.email_address,
            cea.is_active
        FROM recipient_email_addresses AS rea
        JOIN company_email_addresses AS cea
            ON cea.id = rea.company_email_id
        WHERE rea.recipient_id IN ({placeholders})
        ORDER BY rea.recipient_id, cea.email_address, cea.id
        """,
        tuple(recipient_ids),
    )

    addresses_by_recipient = {recipient_id: [] for recipient_id in recipient_ids}
    for row in cursor.fetchall():
        addresses_by_recipient[str(row["recipient_id"])].append({
            "id": str(row["id"]),
            "email_address": row["email_address"],
            "is_active": bool(row["is_active"]),
        })

    for recipient in recipients:
        addresses = addresses_by_recipient[recipient["id"]]
        recipient["company_email_addresses"] = addresses
        recipient["company_email_ids"] = [
            address["id"] for address in addresses
        ]
    return recipients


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
    recipient = _serialize_recipient(cursor.fetchone())
    if recipient is None:
        return None
    return _attach_company_email_addresses(cursor, [recipient])[0]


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
        recipients = [_serialize_recipient(row) for row in cursor.fetchall()]
        return _attach_company_email_addresses(cursor, recipients)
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


def _validate_active_company(cursor, company_id):
    cursor.execute(
        "SELECT is_active FROM companies WHERE id = %s FOR UPDATE",
        (company_id,),
    )
    company = cursor.fetchone()
    if company is None:
        raise CompanyNotFoundError("Selected company does not exist.")
    if not bool(company["is_active"]):
        raise InactiveCompanyError("Selected company is inactive.")


def _validate_company_email_ids(
    cursor,
    company_id,
    company_email_ids,
    *,
    existing_ids=(),
    email_enabled=False,
    recipient_status="active",
):
    if not isinstance(company_email_ids, (list, tuple)):
        raise InvalidCompanyEmailSelectionError(
            "company_email_ids must be a list of email address IDs."
        )

    normalized_ids = [str(email_id) for email_id in company_email_ids]
    existing_ids = {str(email_id) for email_id in existing_ids}
    if len(set(normalized_ids)) != len(normalized_ids):
        raise InvalidCompanyEmailSelectionError(
            "Duplicate company email address IDs are not allowed."
        )
    if not normalized_ids:
        return []

    placeholders = ", ".join(["%s"] * len(normalized_ids))
    cursor.execute(
        f"""
        SELECT id, company_id, is_active
        FROM company_email_addresses
        WHERE id IN ({placeholders})
        FOR UPDATE
        """,
        tuple(normalized_ids),
    )
    records = {
        str(row["id"]): row
        for row in cursor.fetchall()
    }

    for email_id in normalized_ids:
        record = records.get(email_id)
        if record is None:
            raise InvalidCompanyEmailSelectionError(
                "One or more selected company email addresses no longer exist."
            )
        if int(record["company_id"]) != company_id:
            raise InvalidCompanyEmailSelectionError(
                "Every selected email address must belong to the recipient's company."
            )
        if not bool(record["is_active"]) and email_id not in existing_ids:
            raise InvalidCompanyEmailSelectionError(
                "Inactive company email addresses cannot be selected."
            )

    if email_enabled and recipient_status != "inactive" and not any(
        bool(records[email_id]["is_active"])
        for email_id in normalized_ids
        if email_id in records
    ):
        raise InvalidCompanyEmailSelectionError(
            "At least one active company email address is required "
            "when Email is enabled."
        )

    return normalized_ids


def _lock_recipient(cursor, recipient_id):
    cursor.execute(
        "SELECT id FROM recipients WHERE id = %s FOR UPDATE",
        (recipient_id,),
    )
    return cursor.fetchone()


def _get_recipient_company_email_ids(cursor, recipient_id):
    cursor.execute(
        """
        SELECT company_email_id
        FROM recipient_email_addresses
        WHERE recipient_id = %s
        FOR UPDATE
        """,
        (recipient_id,),
    )
    return [
        str(row["company_email_id"])
        for row in cursor.fetchall()
    ]


def _replace_recipient_company_emails(cursor, recipient_id, company_email_ids):
    cursor.execute(
        "DELETE FROM recipient_email_addresses WHERE recipient_id = %s",
        (recipient_id,),
    )
    for email_id in company_email_ids:
        try:
            cursor.execute(
                """
                INSERT INTO recipient_email_addresses (
                    recipient_id, company_email_id
                )
                VALUES (%s, %s)
                """,
                (recipient_id, email_id),
            )
        except mysql.connector.IntegrityError as error:
            raise InvalidCompanyEmailSelectionError(
                "A selected company email address is no longer available."
            ) from error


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
        _validate_active_company(cursor, company_id)
        _validate_employee(cursor, employee_id)
        company_email_ids = _validate_company_email_ids(
            cursor,
            company_id,
            fields.get("company_email_ids", []),
            email_enabled=bool(fields.get("email_enabled", True)),
            recipient_status=fields.get("status", "active"),
        )

        placeholders = ", ".join(["%s"] * len(columns))
        column_list = ", ".join(columns)
        try:
            cursor.execute(
                f"""
                INSERT INTO recipients ({column_list})
                VALUES ({placeholders})
                """,
                tuple(values),
            )
        except mysql.connector.IntegrityError as error:
            _raise_integrity_error(error)

        recipient_id = cursor.lastrowid
        cursor.execute(
            """
            INSERT IGNORE INTO item_reminder_recipients (
                item_record_id,
                recipient_id
            )
            VALUES (%s, %s)
            """,
            (item_record_id, recipient_id),
        )
        _replace_recipient_company_emails(
            cursor,
            recipient_id,
            company_email_ids,
        )
        recipient = _fetch_recipient(cursor, recipient_id)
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
                        "company_email_ids",
                    }
                )
            },
        )
        connection.commit()
        return recipient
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
        if _lock_recipient(cursor, recipient_id) is None:
            return None

        existing_recipient = _fetch_recipient(cursor, recipient_id)
        if existing_recipient is None:
            return None

        company_changed = (
            "company_id" in fields
            and int(fields["company_id"]) != int(existing_recipient["company_id"])
        )
        if "company_id" in fields:
            _validate_company_item(
                cursor,
                fields["company_id"],
                fields["item_record_id"],
            )
            if company_changed:
                _validate_active_company(cursor, fields["company_id"])
        if "employee_id" in fields:
            _validate_employee(cursor, fields["employee_id"])

        selected_email_ids = None
        existing_email_ids = None
        if "company_email_ids" in fields:
            selected_email_ids = fields["company_email_ids"]
            existing_email_ids = _get_recipient_company_email_ids(
                cursor,
                recipient_id,
            )
            if selected_email_ids:
                target_company_id = fields.get(
                    "company_id",
                    existing_recipient["company_id"],
                )
                if not company_changed:
                    _validate_active_company(cursor, target_company_id)
                selected_email_ids = _validate_company_email_ids(
                    cursor,
                    target_company_id,
                    selected_email_ids,
                    existing_ids=existing_email_ids,
                    email_enabled=bool(
                        fields.get(
                            "email_enabled",
                            existing_recipient["email_enabled"],
                        )
                    ),
                    recipient_status=fields.get(
                        "status",
                        existing_recipient["status"],
                    ),
                )
        elif company_changed:
            selected_email_ids = []

        association_changed = False
        if selected_email_ids is not None:
            if existing_email_ids is None:
                existing_email_ids = _get_recipient_company_email_ids(
                    cursor,
                    recipient_id,
                )
            association_changed = (
                set(existing_email_ids) != set(selected_email_ids)
            )

        recipient_fields = {
            field: value
            for field, value in fields.items()
            if field != "company_email_ids"
        }
        changed_fields = [
            field
            for field, value in recipient_fields.items()
            if existing_recipient[field] != value
        ]
        if recipient_fields:
            assignments = ", ".join(
                f"{field} = %s"
                for field in recipient_fields
            )
            values = [recipient_fields[field] for field in recipient_fields]
            values.append(recipient_id)
            try:
                cursor.execute(
                    f"UPDATE recipients SET {assignments} WHERE id = %s",
                    tuple(values),
                )
            except mysql.connector.IntegrityError as error:
                _raise_integrity_error(error)
        if (
            "item_record_id" in recipient_fields
            and recipient_fields["item_record_id"]
            != existing_recipient["item_record_id"]
        ):
            if existing_recipient["item_record_id"] is not None:
                cursor.execute(
                    """
                    DELETE FROM item_reminder_recipients
                    WHERE item_record_id = %s AND recipient_id = %s
                    """,
                    (existing_recipient["item_record_id"], recipient_id),
                )
            if recipient_fields["item_record_id"] is not None:
                cursor.execute(
                    """
                    INSERT IGNORE INTO item_reminder_recipients (
                        item_record_id,
                        recipient_id
                    )
                    VALUES (%s, %s)
                    """,
                    (recipient_fields["item_record_id"], recipient_id),
                )
        if association_changed:
            _replace_recipient_company_emails(
                cursor,
                recipient_id,
                selected_email_ids,
            )

        if association_changed:
            changed_fields.append("company_email_ids")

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
