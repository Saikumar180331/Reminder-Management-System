import mysql.connector

from database import get_db_connection
from models.activity_log_model import record_activity


class CompanyDatabaseUnavailableError(Exception):
    pass


class CompanyNotFoundError(Exception):
    pass


class DuplicateCompanyError(Exception):
    pass


class CompanyInUseError(Exception):
    pass


def _get_connection():
    connection = get_db_connection()
    if connection is None:
        raise CompanyDatabaseUnavailableError
    return connection


def _serialize_company(row):
    if row is None:
        return None
    return {
        **row,
        "active": bool(row["is_active"]),
    }


def _fetch_company(cursor, company_id):
    cursor.execute(
        """
        SELECT id, company_name, slack_channel, is_active
        FROM companies
        WHERE id = %s
        """,
        (company_id,),
    )
    return _serialize_company(cursor.fetchone())


def get_all_companies(active_only=False):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        cursor.execute("SHOW COLUMNS FROM companies")
        available_columns = {
            column["Field"]
            for column in cursor.fetchall()
        }
        slack_channel_column = (
            "slack_channel"
            if "slack_channel" in available_columns
            else "NULL"
        )
        active_column = (
            "is_active"
            if "is_active" in available_columns
            else "1"
        )
        active_filter = (
            "WHERE is_active = 1"
            if active_only and "is_active" in available_columns
            else ""
        )
        cursor.execute(
            f"""
            SELECT
                id,
                company_name,
                {slack_channel_column} AS slack_channel,
                {active_column} AS is_active
            FROM companies
            {active_filter}
            ORDER BY company_name, id
            """
        )
        return [_serialize_company(row) for row in cursor.fetchall()]
    finally:
        cursor.close()
        connection.close()


def get_company_by_id(company_id):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        return _fetch_company(cursor, company_id)
    finally:
        cursor.close()
        connection.close()


def _ensure_unique_name(cursor, company_name, excluded_id=None):
    query = """
        SELECT id
        FROM companies
        WHERE LOWER(TRIM(company_name)) = LOWER(%s)
    """
    values = [company_name]
    if excluded_id is not None:
        query += " AND id <> %s"
        values.append(excluded_id)
    query += " LIMIT 1"
    cursor.execute(query, tuple(values))
    if cursor.fetchone() is not None:
        raise DuplicateCompanyError("A company with this name already exists.")


def create_company(company_name, slack_channel=None, is_active=True, admin_id=None):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        _ensure_unique_name(cursor, company_name)
        cursor.execute(
            """
            INSERT INTO companies (company_name, slack_channel, is_active)
            VALUES (%s, %s, %s)
            """,
            (company_name, slack_channel, is_active),
        )
        company_id = cursor.lastrowid
        company = _fetch_company(cursor, company_id)
        record_activity(
            cursor,
            admin_id,
            "Companies",
            "Company Added",
            "Added a company.",
            entity_type="company",
            entity_id=company_id,
            details={"changed_fields": ["company_name"]},
        )
        connection.commit()
        return company
    except mysql.connector.IntegrityError as error:
        connection.rollback()
        if error.errno == mysql.connector.errorcode.ER_DUP_ENTRY:
            raise DuplicateCompanyError(
                "A company with this name already exists."
            ) from error
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def update_company(company_id, fields, admin_id=None):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        existing_company = _fetch_company(cursor, company_id)
        if existing_company is None:
            return None

        if "company_name" in fields:
            _ensure_unique_name(
                cursor,
                fields["company_name"],
                excluded_id=company_id,
            )

        changed_fields = [
            field
            for field, value in fields.items()
            if existing_company[
                "active" if field == "is_active" else field
            ] != value
        ]
        if changed_fields:
            assignments = ", ".join(f"{field} = %s" for field in fields)
            values = [fields[field] for field in fields]
            values.append(company_id)
            cursor.execute(
                f"UPDATE companies SET {assignments} WHERE id = %s",
                tuple(values),
            )

        company = _fetch_company(cursor, company_id)
        if changed_fields:
            record_activity(
                cursor,
                admin_id,
                "Companies",
                "Company Updated",
                "Updated a company.",
                entity_type="company",
                entity_id=company_id,
                details={"changed_fields": changed_fields},
            )
        connection.commit()
        return company
    except mysql.connector.IntegrityError as error:
        connection.rollback()
        if error.errno == mysql.connector.errorcode.ER_DUP_ENTRY:
            raise DuplicateCompanyError(
                "A company with this name already exists."
            ) from error
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()


def delete_company(company_id, admin_id=None):
    connection = _get_connection()
    cursor = connection.cursor(dictionary=True)
    try:
        company = _fetch_company(cursor, company_id)
        if company is None:
            return False

        cursor.execute(
            "SELECT COUNT(*) AS item_count FROM items WHERE company_id = %s",
            (company_id,),
        )
        if int(cursor.fetchone()["item_count"]):
            raise CompanyInUseError(
                "This company is assigned to one or more items and cannot be deleted."
            )

        record_activity(
            cursor,
            admin_id,
            "Companies",
            "Company Deleted",
            "Deleted a company.",
            entity_type="company",
            entity_id=company_id,
        )
        cursor.execute("DELETE FROM companies WHERE id = %s", (company_id,))
        deleted = cursor.rowcount > 0
        connection.commit()
        return deleted
    except mysql.connector.IntegrityError as error:
        connection.rollback()
        if error.errno == mysql.connector.errorcode.ER_ROW_IS_REFERENCED_2:
            raise CompanyInUseError(
                "This company is assigned to one or more items and cannot be deleted."
            ) from error
        raise
    except Exception:
        connection.rollback()
        raise
    finally:
        cursor.close()
        connection.close()
