from datetime import date, datetime

import mysql.connector

from database import get_db_connection
from models.activity_log_model import record_activity


class CompanyEmailDatabaseUnavailableError(Exception):
    pass


class CompanyEmailCompanyNotFoundError(Exception):
    pass


class InactiveCompanyError(Exception):
    pass


class CompanyEmailAlreadyExistsError(Exception):
    pass


class InactiveCompanyEmailExistsError(CompanyEmailAlreadyExistsError):
    pass


def _get_connection():
    connection = get_db_connection()
    if connection is None:
        raise CompanyEmailDatabaseUnavailableError
    return connection


def _serialize_timestamp(value):
    return value.isoformat() if isinstance(value, (date, datetime)) else value


def _serialize_company_email(row):
    if row is None:
        return None
    return {
        "id": str(row["id"]),
        "company_id": int(row["company_id"]),
        "email_address": row["email_address"],
        "is_active": bool(row["is_active"]),
        "created_at": _serialize_timestamp(row.get("created_at")),
        "updated_at": _serialize_timestamp(row.get("updated_at")),
    }


def _fetch_company(cursor, company_id, *, for_update=False):
    query = "SELECT id, is_active FROM companies WHERE id = %s"
    if for_update:
        query += " FOR UPDATE"
    cursor.execute(query, (company_id,))
    return cursor.fetchone()


def _fetch_company_email(cursor, email_id, *, for_update=False):
    query = """
        SELECT id, company_id, email_address, is_active, created_at, updated_at
        FROM company_email_addresses
        WHERE id = %s
    """
    if for_update:
        query += " FOR UPDATE"
    cursor.execute(query, (email_id,))
    return cursor.fetchone()


def _find_company_email(cursor, company_id, email_address, *, exclude_id=None):
    query = """
        SELECT id, is_active
        FROM company_email_addresses
        WHERE company_id = %s AND email_address = %s
    """
    values = [company_id, email_address]
    if exclude_id is not None:
        query += " AND id <> %s"
        values.append(exclude_id)
    query += " LIMIT 1 FOR UPDATE"
    cursor.execute(query, tuple(values))
    return cursor.fetchone()


def _duplicate_error(existing):
    email_id = str(existing["id"]) if existing else None
    if existing is not None and not bool(existing["is_active"]):
        return InactiveCompanyEmailExistsError(
            "This address already exists as an inactive record. "
            f"Reactivate it using /api/company-emails/{email_id}/activate."
        )
    return CompanyEmailAlreadyExistsError(
        "This email address already exists for the selected company."
    )


def list_company_email_addresses(company_id, *, include_inactive=False):
    connection = _get_connection()
    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        if _fetch_company(cursor, company_id) is None:
            raise CompanyEmailCompanyNotFoundError(
                "Selected company does not exist."
            )

        query = """
            SELECT id, company_id, email_address, is_active, created_at, updated_at
            FROM company_email_addresses
            WHERE company_id = %s
        """
        values = [company_id]
        if not include_inactive:
            query += " AND is_active = 1"
        query += " ORDER BY email_address, id"
        cursor.execute(query, tuple(values))
        return [
            _serialize_company_email(row)
            for row in cursor.fetchall()
        ]
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def create_company_email(company_id, email_address, admin_id=None):
    connection = _get_connection()
    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        company = _fetch_company(cursor, company_id, for_update=True)
        if company is None:
            raise CompanyEmailCompanyNotFoundError(
                "Selected company does not exist."
            )
        if not bool(company["is_active"]):
            raise InactiveCompanyError(
                "Email addresses can only be added to an active company."
            )

        existing = _find_company_email(cursor, company_id, email_address)
        if existing is not None:
            raise _duplicate_error(existing)

        try:
            cursor.execute(
                """
                INSERT INTO company_email_addresses (
                    company_id, email_address, is_active
                )
                VALUES (%s, %s, 1)
                """,
                (company_id, email_address),
            )
        except mysql.connector.IntegrityError as error:
            if error.errno != mysql.connector.errorcode.ER_DUP_ENTRY:
                raise
            existing = _find_company_email(cursor, company_id, email_address)
            if existing is None:
                raise
            raise _duplicate_error(existing) from error

        email_id = cursor.lastrowid
        email_record = _fetch_company_email(cursor, email_id)
        if email_record is None:
            raise RuntimeError("Created company email address could not be retrieved.")
        record_activity(
            cursor,
            admin_id,
            "Companies",
            "Company Email Address Added",
            "Added a company email address.",
            entity_type="company_email_address",
            entity_id=email_id,
            details={
                "company_id": company_id,
                "changed_fields": ["email_address", "is_active"],
            },
        )
        connection.commit()
        return _serialize_company_email(email_record)
    except Exception:
        connection.rollback()
        raise
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def update_company_email(email_id, email_address, admin_id=None):
    connection = _get_connection()
    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        existing = _fetch_company_email(cursor, email_id, for_update=True)
        if existing is None:
            return None

        duplicate = _find_company_email(
            cursor,
            existing["company_id"],
            email_address,
            exclude_id=email_id,
        )
        if duplicate is not None:
            raise _duplicate_error(duplicate)

        changed = existing["email_address"] != email_address
        if changed:
            try:
                cursor.execute(
                    """
                    UPDATE company_email_addresses
                    SET email_address = %s
                    WHERE id = %s
                    """,
                    (email_address, email_id),
                )
            except mysql.connector.IntegrityError as error:
                if error.errno == mysql.connector.errorcode.ER_DUP_ENTRY:
                    raise CompanyEmailAlreadyExistsError(
                        "This email address already exists for the selected company."
                    ) from error
                raise

            email_record = _fetch_company_email(cursor, email_id)
            if email_record is None:
                raise RuntimeError("Updated company email address could not be retrieved.")
            record_activity(
                cursor,
                admin_id,
                "Companies",
                "Company Email Address Updated",
                "Updated a company email address.",
                entity_type="company_email_address",
                entity_id=email_id,
                details={
                    "company_id": existing["company_id"],
                    "changed_fields": ["email_address"],
                },
            )
        else:
            email_record = existing

        connection.commit()
        return _serialize_company_email(email_record)
    except Exception:
        connection.rollback()
        raise
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()


def set_company_email_active(email_id, active, admin_id=None):
    connection = _get_connection()
    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        existing = _fetch_company_email(cursor, email_id, for_update=True)
        if existing is None:
            return None

        if bool(existing["is_active"]) != active:
            cursor.execute(
                """
                UPDATE company_email_addresses
                SET is_active = %s
                WHERE id = %s
                """,
                (int(active), email_id),
            )
            email_record = _fetch_company_email(cursor, email_id)
            if email_record is None:
                raise RuntimeError("Company email address status could not be retrieved.")
            action = (
                "Company Email Address Reactivated"
                if active
                else "Company Email Address Deactivated"
            )
            description = (
                "Reactivated a company email address."
                if active
                else "Deactivated a company email address."
            )
            record_activity(
                cursor,
                admin_id,
                "Companies",
                action,
                description,
                entity_type="company_email_address",
                entity_id=email_id,
                details={
                    "company_id": existing["company_id"],
                    "changed_fields": ["is_active"],
                },
            )
        else:
            email_record = existing

        connection.commit()
        return _serialize_company_email(email_record)
    except Exception:
        connection.rollback()
        raise
    finally:
        if cursor is not None:
            cursor.close()
        connection.close()
