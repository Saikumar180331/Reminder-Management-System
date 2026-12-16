import os
import unittest
from datetime import datetime
from unittest.mock import Mock, patch

import mysql.connector

os.environ.update({
    "APP_ENV": "development",
    "FLASK_DEBUG": "false",
    "BACKGROUND_SCHEDULER_ENABLED": "false",
    "SECRET_KEY": "test-only-secret-key-with-at-least-32-bytes",
    "MYSQL_HOST": "127.0.0.1",
    "MYSQL_PORT": "3306",
    "MYSQL_DATABASE": "reminder_management_test",
    "MYSQL_USER": "test_user",
    "MYSQL_PASSWORD": "test_password",
    "CORS_ORIGINS": "http://127.0.0.1:5173",
})

import app as backend_app
import models.company_email_model as company_email_model
import routes.company_email_routes as company_email_routes
from models.company_email_model import (
    CompanyEmailAlreadyExistsError,
    CompanyEmailCompanyNotFoundError,
    CompanyEmailDatabaseUnavailableError,
    InactiveCompanyEmailExistsError,
    InactiveCompanyError,
)


def company_email_record(
    email_id=12,
    company_id=3,
    email_address="admin@example.com",
    is_active=1,
):
    return {
        "id": email_id,
        "company_id": company_id,
        "email_address": email_address,
        "is_active": is_active,
        "created_at": datetime(2026, 12, 1, 10, 0),
        "updated_at": datetime(2026, 12, 1, 10, 0),
    }


class FakeCursor:
    def __init__(self, *, fetchone_values=(), fetchall_value=None):
        self.fetchone_values = list(fetchone_values)
        self.fetchall_value = fetchall_value or []
        self.executed = []
        self.lastrowid = 12
        self.fail_query = None
        self.fail_error = RuntimeError("simulated database failure")
        self.close = Mock()

    def execute(self, query, values=None):
        self.executed.append((query, values))
        if self.fail_query and self.fail_query in query:
            raise self.fail_error

    def fetchone(self):
        if not self.fetchone_values:
            return None
        return self.fetchone_values.pop(0)

    def fetchall(self):
        return self.fetchall_value


class FakeConnection:
    def __init__(self, cursor):
        self.cursor_instance = cursor
        self.commit = Mock()
        self.rollback = Mock()
        self.close = Mock()

    def cursor(self, dictionary=False):
        return self.cursor_instance


class CompanyEmailRouteTests(unittest.TestCase):
    def setUp(self):
        self.application = backend_app.create_app()
        self.application.config.update(TESTING=True)
        self.client = self.application.test_client()

    def authenticate(self):
        with self.client.session_transaction() as flask_session:
            flask_session["admin_id"] = 1
            flask_session["admin_email"] = "admin@example.test"

    def csrf_token(self):
        response = self.client.get("/api/csrf-token")
        self.assertEqual(response.status_code, 200)
        return response.get_json()["csrf_token"]

    def post_headers(self):
        return {"X-CSRFToken": self.csrf_token()}

    def test_all_endpoints_require_admin_session(self):
        csrf = self.csrf_token()
        requests = (
            ("GET", "/api/company-emails?company_id=3", None),
            ("POST", "/api/company-emails", {
                "company_id": 3,
                "email_address": "admin@example.com",
            }),
            ("PUT", "/api/company-emails/12", {
                "email_address": "new@example.com",
            }),
            ("PATCH", "/api/company-emails/12/deactivate", None),
            ("PATCH", "/api/company-emails/12/activate", None),
        )

        for method, path, body in requests:
            headers = {"X-CSRFToken": csrf} if method != "GET" else {}
            response = self.client.open(
                path,
                method=method,
                json=body,
                headers=headers,
            )
            self.assertEqual(response.status_code, 401, (method, path))

    def test_all_write_endpoints_require_csrf(self):
        self.authenticate()
        requests = (
            ("POST", "/api/company-emails", {
                "company_id": 3,
                "email_address": "admin@example.com",
            }),
            ("PUT", "/api/company-emails/12", {
                "email_address": "new@example.com",
            }),
            ("PATCH", "/api/company-emails/12/deactivate", None),
            ("PATCH", "/api/company-emails/12/activate", None),
        )

        for method, path, body in requests:
            response = self.client.open(path, method=method, json=body)
            self.assertEqual(response.status_code, 400, (method, path))
            self.assertEqual(response.get_json()["code"], "csrf_failed")

    def test_get_requires_valid_company_id_and_existing_company(self):
        self.authenticate()
        with patch.object(company_email_routes, "list_company_email_addresses") as get:
            self.assertEqual(
                self.client.get("/api/company-emails").status_code,
                400,
            )
            self.assertEqual(
                self.client.get("/api/company-emails?company_id=0").status_code,
                400,
            )
            self.assertEqual(
                self.client.get("/api/company-emails?company_id=abc").status_code,
                400,
            )
            get.assert_not_called()

        with patch.object(
            company_email_routes,
            "list_company_email_addresses",
            side_effect=CompanyEmailCompanyNotFoundError(
                "Selected company does not exist."
            ),
        ):
            response = self.client.get(
                "/api/company-emails?company_id=55"
            )
        self.assertEqual(response.status_code, 404)

    def test_get_returns_only_company_addresses_and_can_include_inactive(self):
        self.authenticate()
        records = [company_email_record()]
        with patch.object(
            company_email_routes,
            "list_company_email_addresses",
            return_value=records,
        ) as get:
            response = self.client.get(
                "/api/company-emails?company_id=3&include_inactive=true"
            )

        self.assertEqual(response.status_code, 200)
        returned_record = response.get_json()["email_addresses"][0]
        self.assertEqual(returned_record["id"], 12)
        self.assertEqual(returned_record["company_id"], 3)
        self.assertEqual(returned_record["email_address"], "admin@example.com")
        get.assert_called_once_with(3, include_inactive=True)

    def test_get_rejects_invalid_include_inactive_value(self):
        self.authenticate()
        with patch.object(company_email_routes, "list_company_email_addresses") as get:
            response = self.client.get(
                "/api/company-emails?company_id=3&include_inactive=yes"
            )
        self.assertEqual(response.status_code, 400)
        get.assert_not_called()

    def test_create_normalizes_and_returns_new_address(self):
        self.authenticate()
        record = company_email_record()
        with patch.object(
            company_email_routes,
            "create_company_email",
            return_value=record,
        ) as create:
            response = self.client.post(
                "/api/company-emails",
                json={
                    "company_id": 3,
                    "email_address": "  Admin@Example.com ",
                },
                headers=self.post_headers(),
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.get_json()["email_address"]["email_address"],
            "admin@example.com",
        )
        create.assert_called_once_with(
            3,
            "admin@example.com",
            admin_id=1,
        )

    def test_create_rejects_missing_company_and_unknown_fields(self):
        self.authenticate()
        with patch.object(company_email_routes, "create_company_email") as create:
            missing = self.client.post(
                "/api/company-emails",
                json={"email_address": "admin@example.com"},
                headers=self.post_headers(),
            )
            unknown = self.client.post(
                "/api/company-emails",
                json={
                    "company_id": 3,
                    "email_address": "admin@example.com",
                    "is_active": False,
                },
                headers=self.post_headers(),
            )
        self.assertEqual(missing.status_code, 400)
        self.assertEqual(unknown.status_code, 400)
        create.assert_not_called()

    def test_create_rejects_invalid_email(self):
        self.authenticate()
        with patch.object(company_email_routes, "create_company_email") as create:
            response = self.client.post(
                "/api/company-emails",
                json={"company_id": 3, "email_address": "not-an-email"},
                headers=self.post_headers(),
            )
        self.assertEqual(response.status_code, 400)
        create.assert_not_called()

    def test_create_maps_nonexistent_and_inactive_companies(self):
        self.authenticate()
        cases = (
            (CompanyEmailCompanyNotFoundError("Selected company does not exist."), 404),
            (InactiveCompanyError("Company is inactive."), 409),
        )
        for error, expected_status in cases:
            with self.subTest(expected_status=expected_status):
                with patch.object(
                    company_email_routes,
                    "create_company_email",
                    side_effect=error,
                ):
                    response = self.client.post(
                        "/api/company-emails",
                        json={
                            "company_id": 3,
                            "email_address": "admin@example.com",
                        },
                        headers=self.post_headers(),
                    )
                self.assertEqual(response.status_code, expected_status)

    def test_create_distinguishes_active_and_inactive_duplicates(self):
        self.authenticate()
        cases = (
            (CompanyEmailAlreadyExistsError("Duplicate."), "duplicate_company_email"),
            (
                InactiveCompanyEmailExistsError("Reactivate existing address."),
                "inactive_company_email_exists",
            ),
        )
        for error, expected_code in cases:
            with self.subTest(expected_code=expected_code):
                with patch.object(
                    company_email_routes,
                    "create_company_email",
                    side_effect=error,
                ):
                    response = self.client.post(
                        "/api/company-emails",
                        json={
                            "company_id": 3,
                            "email_address": "admin@example.com",
                        },
                        headers=self.post_headers(),
                    )
                self.assertEqual(response.status_code, 409)
                self.assertEqual(response.get_json()["code"], expected_code)

    def test_update_changes_email_without_accepting_company_id(self):
        self.authenticate()
        record = company_email_record(email_address="new@example.com")
        with patch.object(
            company_email_routes,
            "update_company_email",
            return_value=record,
        ) as update:
            response = self.client.put(
                "/api/company-emails/12",
                json={"email_address": " New@Example.com "},
                headers=self.post_headers(),
            )
        self.assertEqual(response.status_code, 200)
        update.assert_called_once_with(
            12,
            "new@example.com",
            admin_id=1,
        )

        with patch.object(company_email_routes, "update_company_email") as update:
            response = self.client.put(
                "/api/company-emails/12",
                json={
                    "company_id": 4,
                    "email_address": "new@example.com",
                },
                headers=self.post_headers(),
            )
        self.assertEqual(response.status_code, 400)
        update.assert_not_called()

    def test_update_reports_duplicate_and_missing_records(self):
        self.authenticate()
        with patch.object(
            company_email_routes,
            "update_company_email",
            side_effect=CompanyEmailAlreadyExistsError("Duplicate."),
        ):
            duplicate = self.client.put(
                "/api/company-emails/12",
                json={"email_address": "same@example.com"},
                headers=self.post_headers(),
            )
        self.assertEqual(duplicate.status_code, 409)

        with patch.object(
            company_email_routes,
            "update_company_email",
            return_value=None,
        ):
            missing = self.client.put(
                "/api/company-emails/99",
                json={"email_address": "new@example.com"},
                headers=self.post_headers(),
            )
        self.assertEqual(missing.status_code, 404)

    def test_status_endpoints_are_idempotent_and_preserve_record(self):
        self.authenticate()
        active_record = company_email_record(is_active=1)
        inactive_record = company_email_record(is_active=0)

        with patch.object(
            company_email_routes,
            "set_company_email_active",
            return_value=inactive_record,
        ) as set_active:
            deactivated = self.client.patch(
                "/api/company-emails/12/deactivate",
                headers=self.post_headers(),
            )
            repeated_deactivation = self.client.patch(
                "/api/company-emails/12/deactivate",
                headers=self.post_headers(),
            )
        self.assertEqual(deactivated.status_code, 200)
        self.assertEqual(repeated_deactivation.status_code, 200)
        self.assertEqual(
            set_active.call_args.args,
            (12, False),
        )

        with patch.object(
            company_email_routes,
            "set_company_email_active",
            return_value=active_record,
        ) as set_active:
            reactivated = self.client.patch(
                "/api/company-emails/12/activate",
                headers=self.post_headers(),
            )
            repeated_activation = self.client.patch(
                "/api/company-emails/12/activate",
                headers=self.post_headers(),
            )
        self.assertEqual(reactivated.status_code, 200)
        self.assertEqual(repeated_activation.status_code, 200)
        self.assertEqual(set_active.call_args.args, (12, True))

    def test_invalid_or_nonexistent_email_id(self):
        self.authenticate()
        with patch.object(company_email_routes, "update_company_email") as update:
            invalid = self.client.put(
                "/api/company-emails/not-an-id",
                json={"email_address": "new@example.com"},
                headers=self.post_headers(),
            )
        self.assertEqual(invalid.status_code, 400)
        update.assert_not_called()

        with patch.object(
            company_email_routes,
            "set_company_email_active",
            return_value=None,
        ):
            missing = self.client.patch(
                "/api/company-emails/999/deactivate",
                headers=self.post_headers(),
            )
        self.assertEqual(missing.status_code, 404)

    def test_all_endpoints_return_503_when_database_is_unavailable(self):
        self.authenticate()
        csrf = self.csrf_token()
        requests = (
            ("GET", "/api/company-emails?company_id=3", None, "list_company_email_addresses"),
            (
                "POST",
                "/api/company-emails",
                {"company_id": 3, "email_address": "admin@example.com"},
                "create_company_email",
            ),
            (
                "PUT",
                "/api/company-emails/12",
                {"email_address": "new@example.com"},
                "update_company_email",
            ),
            (
                "PATCH",
                "/api/company-emails/12/deactivate",
                None,
                "set_company_email_active",
            ),
            (
                "PATCH",
                "/api/company-emails/12/activate",
                None,
                "set_company_email_active",
            ),
        )

        for method, path, body, function_name in requests:
            with self.subTest(method=method, path=path):
                with patch.object(
                    company_email_routes,
                    function_name,
                    side_effect=CompanyEmailDatabaseUnavailableError(),
                ):
                    response = self.client.open(
                        path,
                        method=method,
                        json=body,
                        headers={"X-CSRFToken": csrf} if method != "GET" else {},
                    )
                self.assertEqual(response.status_code, 503)

    def test_all_endpoints_hide_unexpected_database_errors(self):
        self.authenticate()
        csrf = self.csrf_token()
        requests = (
            (
                "GET",
                "/api/company-emails?company_id=3",
                None,
                "list_company_email_addresses",
                "retrieve",
            ),
            (
                "POST",
                "/api/company-emails",
                {"company_id": 3, "email_address": "admin@example.com"},
                "create_company_email",
                "add",
            ),
            (
                "PUT",
                "/api/company-emails/12",
                {"email_address": "new@example.com"},
                "update_company_email",
                "update",
            ),
            (
                "PATCH",
                "/api/company-emails/12/deactivate",
                None,
                "set_company_email_active",
                "deactivate",
            ),
            (
                "PATCH",
                "/api/company-emails/12/activate",
                None,
                "set_company_email_active",
                "reactivate",
            ),
        )

        for method, path, body, function_name, operation in requests:
            with self.subTest(method=method, path=path):
                with patch.object(
                    company_email_routes,
                    function_name,
                    side_effect=RuntimeError("private database detail"),
                ):
                    response = self.client.open(
                        path,
                        method=method,
                        json=body,
                        headers={"X-CSRFToken": csrf} if method != "GET" else {},
                    )
                self.assertEqual(response.status_code, 500)
                self.assertNotIn(
                    "private database detail",
                    response.get_data(as_text=True),
                )
                self.assertEqual(
                    response.get_json()["message"],
                    f"Unable to {operation} company email address data.",
                )


class CompanyEmailModelTests(unittest.TestCase):
    def company(self, *, active=1):
        return {"id": 3, "is_active": active}

    def record(self, *, email_id=12, address="admin@example.com", active=1):
        return company_email_record(
            email_id=email_id,
            email_address=address,
            is_active=active,
        )

    def model_connection(self, cursor):
        return FakeConnection(cursor)

    def test_list_filters_by_company_and_active_status(self):
        cursor = FakeCursor(
            fetchone_values=[self.company()],
            fetchall_value=[self.record()],
        )
        connection = self.model_connection(cursor)
        with patch.object(company_email_model, "_get_connection", return_value=connection):
            records = company_email_model.list_company_email_addresses(3)

        self.assertEqual(records[0]["id"], "12")
        self.assertEqual(records[0]["company_id"], 3)
        query, values = cursor.executed[-1]
        self.assertIn("WHERE company_id = %s", query)
        self.assertIn("AND is_active = 1", query)
        self.assertEqual(values, (3,))

    def test_list_can_include_inactive_addresses_without_company_leakage(self):
        cursor = FakeCursor(
            fetchone_values=[self.company()],
            fetchall_value=[self.record(active=0)],
        )
        connection = self.model_connection(cursor)
        with patch.object(company_email_model, "_get_connection", return_value=connection):
            records = company_email_model.list_company_email_addresses(
                3,
                include_inactive=True,
            )

        query, values = cursor.executed[-1]
        self.assertIn("WHERE company_id = %s", query)
        self.assertNotIn("is_active = 1", query)
        self.assertEqual(values, (3,))
        self.assertEqual([record["company_id"] for record in records], [3])

    def test_list_returns_not_found_for_missing_company(self):
        cursor = FakeCursor(fetchone_values=[None])
        connection = self.model_connection(cursor)
        with patch.object(company_email_model, "_get_connection", return_value=connection):
            with self.assertRaises(CompanyEmailCompanyNotFoundError):
                company_email_model.list_company_email_addresses(999)

    def test_create_inserts_and_logs_with_one_commit(self):
        cursor = FakeCursor(fetchone_values=[
            self.company(),
            None,
            self.record(),
        ])
        connection = self.model_connection(cursor)
        with (
            patch.object(company_email_model, "_get_connection", return_value=connection),
            patch.object(company_email_model, "record_activity") as activity,
        ):
            result = company_email_model.create_company_email(
                3,
                "admin@example.com",
                admin_id=1,
            )

        insert = next(
            (query, values)
            for query, values in cursor.executed
            if "INSERT INTO company_email_addresses" in query
        )
        self.assertEqual(insert[1], (3, "admin@example.com"))
        self.assertEqual(result["id"], "12")
        connection.commit.assert_called_once_with()
        connection.rollback.assert_not_called()
        activity.assert_called_once()

    def test_create_rejects_missing_or_inactive_company(self):
        cases = (
            (None, CompanyEmailCompanyNotFoundError),
            (self.company(active=0), InactiveCompanyError),
        )
        for company, expected_error in cases:
            with self.subTest(expected_error=expected_error):
                cursor = FakeCursor(fetchone_values=[company])
                connection = self.model_connection(cursor)
                with patch.object(
                    company_email_model,
                    "_get_connection",
                    return_value=connection,
                ):
                    with self.assertRaises(expected_error):
                        company_email_model.create_company_email(
                            3,
                            "admin@example.com",
                        )
                connection.rollback.assert_called_once_with()
                self.assertFalse(any(
                    "INSERT INTO company_email_addresses" in query
                    for query, _ in cursor.executed
                ))

    def test_create_rejects_active_and_inactive_duplicates(self):
        cases = (
            (1, CompanyEmailAlreadyExistsError),
            (0, InactiveCompanyEmailExistsError),
        )
        for active, expected_error in cases:
            with self.subTest(active=active):
                cursor = FakeCursor(fetchone_values=[
                    self.company(),
                    {"id": 15, "is_active": active},
                ])
                connection = self.model_connection(cursor)
                with patch.object(
                    company_email_model,
                    "_get_connection",
                    return_value=connection,
                ):
                    with self.assertRaises(expected_error):
                        company_email_model.create_company_email(
                            3,
                            "admin@example.com",
                        )
                connection.rollback.assert_called_once_with()

    def test_create_handles_duplicate_insert_race(self):
        cursor = FakeCursor(fetchone_values=[
            self.company(),
            None,
            {"id": 15, "is_active": 0},
        ])
        cursor.fail_query = "INSERT INTO company_email_addresses"
        cursor.fail_error = mysql.connector.IntegrityError(
            "Duplicate entry",
            errno=mysql.connector.errorcode.ER_DUP_ENTRY,
        )
        connection = self.model_connection(cursor)
        with patch.object(
            company_email_model,
            "_get_connection",
            return_value=connection,
        ):
            with self.assertRaises(InactiveCompanyEmailExistsError):
                company_email_model.create_company_email(
                    3,
                    "admin@example.com",
                )
        connection.rollback.assert_called_once_with()

    def test_update_changes_address_without_changing_company(self):
        cursor = FakeCursor(fetchone_values=[
            self.record(address="old@example.com"),
            None,
            self.record(address="new@example.com"),
        ])
        connection = self.model_connection(cursor)
        with (
            patch.object(company_email_model, "_get_connection", return_value=connection),
            patch.object(company_email_model, "record_activity") as activity,
        ):
            result = company_email_model.update_company_email(
                12,
                "new@example.com",
                admin_id=1,
            )

        update = next(
            (query, values)
            for query, values in cursor.executed
            if "UPDATE company_email_addresses" in query
        )
        self.assertEqual(update[1], ("new@example.com", 12))
        self.assertEqual(result["company_id"], 3)
        connection.commit.assert_called_once_with()
        activity.assert_called_once()

    def test_update_rejects_duplicate_and_returns_none_for_missing_id(self):
        cursor = FakeCursor(fetchone_values=[
            self.record(address="old@example.com"),
            {"id": 14, "is_active": 1},
        ])
        connection = self.model_connection(cursor)
        with patch.object(
            company_email_model,
            "_get_connection",
            return_value=connection,
        ):
            with self.assertRaises(CompanyEmailAlreadyExistsError):
                company_email_model.update_company_email(12, "used@example.com")
        connection.rollback.assert_called_once_with()

        missing_cursor = FakeCursor(fetchone_values=[None])
        missing_connection = self.model_connection(missing_cursor)
        with patch.object(
            company_email_model,
            "_get_connection",
            return_value=missing_connection,
        ):
            self.assertIsNone(
                company_email_model.update_company_email(999, "new@example.com")
            )

    def test_update_maps_unique_key_error_from_update_to_duplicate(self):
        cursor = FakeCursor(fetchone_values=[
            self.record(address="old@example.com"),
            None,
        ])
        cursor.fail_query = "UPDATE company_email_addresses"
        cursor.fail_error = mysql.connector.IntegrityError(
            "Duplicate entry",
            errno=mysql.connector.errorcode.ER_DUP_ENTRY,
        )
        connection = self.model_connection(cursor)
        with patch.object(
            company_email_model,
            "_get_connection",
            return_value=connection,
        ):
            with self.assertRaises(CompanyEmailAlreadyExistsError):
                company_email_model.update_company_email(
                    12,
                    "used@example.com",
                )

        connection.rollback.assert_called_once_with()
        connection.commit.assert_not_called()

    def test_deactivate_and_reactivate_are_idempotent(self):
        for desired_active, initial_active, updated_active in (
            (False, 1, 0),
            (False, 0, None),
            (True, 0, 1),
            (True, 1, None),
        ):
            with self.subTest(desired_active=desired_active, initial=initial_active):
                rows = [self.record(active=initial_active)]
                if updated_active is not None:
                    rows.append(self.record(active=updated_active))
                cursor = FakeCursor(fetchone_values=rows)
                connection = self.model_connection(cursor)
                with (
                    patch.object(
                        company_email_model,
                        "_get_connection",
                        return_value=connection,
                    ),
                    patch.object(company_email_model, "record_activity") as activity,
                ):
                    result = company_email_model.set_company_email_active(
                        12,
                        desired_active,
                        admin_id=1,
                    )

                self.assertEqual(result["is_active"], desired_active)
                connection.commit.assert_called_once_with()
                self.assertEqual(
                    activity.call_count,
                    int(updated_active is not None),
                )
                self.assertEqual(
                    sum(
                        "UPDATE company_email_addresses" in query
                        for query, _ in cursor.executed
                    ),
                    int(updated_active is not None),
                )

    def test_status_update_returns_none_for_missing_id(self):
        cursor = FakeCursor(fetchone_values=[None])
        connection = self.model_connection(cursor)
        with patch.object(
            company_email_model,
            "_get_connection",
            return_value=connection,
        ):
            self.assertIsNone(
                company_email_model.set_company_email_active(999, False)
            )
        connection.commit.assert_not_called()

    def test_create_rolls_back_when_activity_logging_fails(self):
        cursor = FakeCursor(fetchone_values=[
            self.company(),
            None,
            self.record(),
        ])
        connection = self.model_connection(cursor)
        with (
            patch.object(company_email_model, "_get_connection", return_value=connection),
            patch.object(
                company_email_model,
                "record_activity",
                side_effect=RuntimeError("activity logging failed"),
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "activity logging failed"):
                company_email_model.create_company_email(
                    3,
                    "admin@example.com",
                    admin_id=1,
                )

        connection.rollback.assert_called_once_with()
        connection.commit.assert_not_called()

    def test_create_activity_integrity_error_is_not_classified_as_duplicate(self):
        cursor = FakeCursor(fetchone_values=[
            self.company(),
            None,
            self.record(),
        ])
        connection = self.model_connection(cursor)
        activity_error = mysql.connector.IntegrityError(
            "Audit log constraint detail",
            errno=mysql.connector.errorcode.ER_DUP_ENTRY,
        )
        with (
            patch.object(company_email_model, "_get_connection", return_value=connection),
            patch.object(
                company_email_model,
                "record_activity",
                side_effect=activity_error,
            ),
        ):
            with self.assertRaises(mysql.connector.IntegrityError):
                company_email_model.create_company_email(
                    3,
                    "admin@example.com",
                )

        connection.rollback.assert_called_once_with()
        connection.commit.assert_not_called()

    def test_update_rolls_back_when_activity_logging_fails(self):
        cursor = FakeCursor(fetchone_values=[
            self.record(address="old@example.com"),
            None,
            self.record(address="new@example.com"),
        ])
        connection = self.model_connection(cursor)
        with (
            patch.object(company_email_model, "_get_connection", return_value=connection),
            patch.object(
                company_email_model,
                "record_activity",
                side_effect=RuntimeError("activity logging failed"),
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "activity logging failed"):
                company_email_model.update_company_email(
                    12,
                    "new@example.com",
                    admin_id=1,
                )

        connection.rollback.assert_called_once_with()
        connection.commit.assert_not_called()

    def test_update_activity_integrity_error_is_not_classified_as_duplicate(self):
        cursor = FakeCursor(fetchone_values=[
            self.record(address="old@example.com"),
            None,
            self.record(address="new@example.com"),
        ])
        connection = self.model_connection(cursor)
        activity_error = mysql.connector.IntegrityError(
            "Audit log constraint detail",
            errno=mysql.connector.errorcode.ER_DUP_ENTRY,
        )
        with (
            patch.object(company_email_model, "_get_connection", return_value=connection),
            patch.object(
                company_email_model,
                "record_activity",
                side_effect=activity_error,
            ),
        ):
            with self.assertRaises(mysql.connector.IntegrityError):
                company_email_model.update_company_email(
                    12,
                    "new@example.com",
                    admin_id=1,
                )

        connection.rollback.assert_called_once_with()
        connection.commit.assert_not_called()

    def test_activate_rolls_back_when_activity_logging_fails(self):
        cursor = FakeCursor(fetchone_values=[
            self.record(active=0),
            self.record(active=1),
        ])
        connection = self.model_connection(cursor)
        with (
            patch.object(company_email_model, "_get_connection", return_value=connection),
            patch.object(
                company_email_model,
                "record_activity",
                side_effect=RuntimeError("activity logging failed"),
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "activity logging failed"):
                company_email_model.set_company_email_active(
                    12,
                    True,
                    admin_id=1,
                )

        connection.rollback.assert_called_once_with()
        connection.commit.assert_not_called()

    def test_deactivate_rolls_back_when_activity_logging_fails(self):
        cursor = FakeCursor(fetchone_values=[
            self.record(active=1),
            self.record(active=0),
        ])
        connection = self.model_connection(cursor)
        with (
            patch.object(company_email_model, "_get_connection", return_value=connection),
            patch.object(
                company_email_model,
                "record_activity",
                side_effect=RuntimeError("activity logging failed"),
            ),
        ):
            with self.assertRaisesRegex(RuntimeError, "activity logging failed"):
                company_email_model.set_company_email_active(
                    12,
                    False,
                    admin_id=1,
                )

        connection.rollback.assert_called_once_with()
        connection.commit.assert_not_called()

    def test_create_rolls_back_when_persistence_fails(self):
        cursor = FakeCursor(fetchone_values=[self.company(), None])
        cursor.fail_query = "INSERT INTO company_email_addresses"
        connection = self.model_connection(cursor)
        with patch.object(
            company_email_model,
            "_get_connection",
            return_value=connection,
        ):
            with self.assertRaisesRegex(RuntimeError, "simulated database failure"):
                company_email_model.create_company_email(
                    3,
                    "admin@example.com",
                )

        connection.rollback.assert_called_once_with()
        connection.commit.assert_not_called()

    def test_create_rolls_back_when_inserted_record_cannot_be_retrieved(self):
        cursor = FakeCursor(fetchone_values=[self.company(), None, None])
        connection = self.model_connection(cursor)
        with (
            patch.object(company_email_model, "_get_connection", return_value=connection),
            patch.object(company_email_model, "record_activity") as activity,
        ):
            with self.assertRaisesRegex(RuntimeError, "could not be retrieved"):
                company_email_model.create_company_email(
                    3,
                    "admin@example.com",
                )

        connection.rollback.assert_called_once_with()
        connection.commit.assert_not_called()
        activity.assert_not_called()


if __name__ == "__main__":
    unittest.main()
