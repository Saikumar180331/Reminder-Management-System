import os
import unittest
from unittest.mock import Mock, patch


TEST_ENV = {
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
}
os.environ.update(TEST_ENV)

import app as backend_app
import models.recipient_model as recipient_model
import routes.recipient_routes as recipient_routes
from models.recipient_model import (
    DuplicateRecipientError,
    RecipientInUseError,
)


class RecipientRouteTests(unittest.TestCase):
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

    def test_all_recipient_endpoints_require_admin_session(self):
        requests = (
            ("GET", "/api/recipients"),
            ("GET", "/api/recipients/available-employees"),
            ("GET", "/api/recipients/1"),
            ("POST", "/api/recipients"),
            ("PUT", "/api/recipients/1"),
            ("DELETE", "/api/recipients/1"),
        )

        for method, path in requests:
            headers = {}
            if method in {"POST", "PUT", "DELETE"}:
                headers["X-CSRFToken"] = self.csrf_token()
            response = self.client.open(
                path,
                method=method,
                json={},
                headers=headers,
            )
            self.assertEqual(response.status_code, 401, (method, path))

    def test_recipient_writes_require_csrf(self):
        self.authenticate()

        requests = (
            ("POST", "/api/recipients"),
            ("PUT", "/api/recipients/1"),
            ("DELETE", "/api/recipients/1"),
        )
        for method, path in requests:
            response = self.client.open(path, method=method, json={})
            self.assertEqual(response.status_code, 400, (method, path))
            self.assertEqual(response.get_json()["code"], "csrf_failed")

    def test_create_validates_fields_before_database_access(self):
        self.authenticate()
        token = self.csrf_token()

        with patch.object(recipient_routes, "create_recipient") as create:
            response = self.client.post(
                "/api/recipients",
                json={
                    "company_id": 1,
                    "item_record_id": 10,
                    "employee_id": 1,
                    "email_enabled": "true",
                },
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 400)
        create.assert_not_called()

    def test_create_accepts_recipient_without_employee(self):
        self.authenticate()
        token = self.csrf_token()

        with patch.object(
            recipient_routes,
            "create_recipient",
            return_value={"id": "21", "employee_id": None},
        ) as create:
            response = self.client.post(
                "/api/recipients",
                json={
                    "company_id": 2,
                    "item_record_id": 10,
                    "employee_id": None,
                    "email_enabled": False,
                    "slack_enabled": True,
                },
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 201)
        create.assert_called_once_with(
            2,
            10,
            None,
            {
                "company_id": 2,
                "item_record_id": 10,
                "email_enabled": False,
                "slack_enabled": True,
            },
            admin_id=1,
        )

    def test_create_accepts_employee_assignment(self):
        self.authenticate()
        token = self.csrf_token()

        with patch.object(
            recipient_routes,
            "create_recipient",
            return_value={"id": "22", "employee_id": 7},
        ) as create:
            response = self.client.post(
                "/api/recipients",
                json={
                    "company_id": 2,
                    "item_record_id": 10,
                    "employee_id": 7,
                    "email_enabled": False,
                },
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 201)
        create.assert_called_once_with(
            2,
            10,
            7,
            {
                "company_id": 2,
                "item_record_id": 10,
                "email_enabled": False,
            },
            admin_id=1,
        )

    def test_create_accepts_and_normalizes_recipient_email(self):
        self.authenticate()
        token = self.csrf_token()

        with patch.object(
            recipient_routes,
            "create_recipient",
            return_value={"id": "23", "email": "person@example.com"},
        ) as create:
            response = self.client.post(
                "/api/recipients",
                json={
                    "company_id": 2,
                    "item_record_id": 10,
                    "email_enabled": True,
                    "email": "  person@example.com  ",
                },
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            create.call_args.args[3]["email"],
            "person@example.com",
        )
        self.assertTrue(create.call_args.args[3]["email_enabled"])

    def test_create_requires_valid_email_when_email_channel_is_enabled(self):
        self.authenticate()
        token = self.csrf_token()

        with patch.object(recipient_routes, "create_recipient") as create:
            response = self.client.post(
                "/api/recipients",
                json={
                    "company_id": 2,
                    "item_record_id": 10,
                    "email_enabled": True,
                },
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 400)
        self.assertIn("email is required", response.get_json()["message"])
        create.assert_not_called()

    def test_create_rejects_malformed_email(self):
        self.authenticate()
        token = self.csrf_token()

        with patch.object(recipient_routes, "create_recipient") as create:
            response = self.client.post(
                "/api/recipients",
                json={
                    "company_id": 2,
                    "item_record_id": 10,
                    "email_enabled": False,
                    "email": "not-an-email",
                },
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 400)
        self.assertIn("valid email", response.get_json()["message"])
        create.assert_not_called()

    def test_create_allows_empty_email_when_email_channel_is_disabled(self):
        self.authenticate()
        token = self.csrf_token()

        with patch.object(
            recipient_routes,
            "create_recipient",
            return_value={"id": "24", "email": None},
        ) as create:
            response = self.client.post(
                "/api/recipients",
                json={
                    "company_id": 2,
                    "item_record_id": 10,
                    "email_enabled": False,
                    "email": "   ",
                    "slack_enabled": True,
                },
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 201)
        self.assertIsNone(create.call_args.args[3]["email"])
        self.assertTrue(create.call_args.args[3]["slack_enabled"])

    def test_create_requires_company_and_item(self):
        self.authenticate()
        token = self.csrf_token()

        with patch.object(recipient_routes, "create_recipient") as create:
            response = self.client.post(
                "/api/recipients",
                json={"employee_id": None},
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 400)
        create.assert_not_called()

    def test_duplicate_employee_assignment_returns_conflict(self):
        self.authenticate()
        token = self.csrf_token()

        with patch.object(
            recipient_routes,
            "create_recipient",
            side_effect=DuplicateRecipientError(
                "This employee already has a recipient assignment."
            ),
        ):
            response = self.client.post(
                "/api/recipients",
                json={
                    "company_id": 1,
                    "item_record_id": 10,
                    "employee_id": 1,
                    "email_enabled": False,
                },
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 409)
        self.assertIn("already has a recipient", response.get_json()["message"])

    def test_update_allows_clearing_employee_and_changing_association(self):
        self.authenticate()
        token = self.csrf_token()

        with patch.object(
            recipient_routes,
            "update_recipient",
            return_value={"id": "1", "employee_id": None},
        ) as update:
            response = self.client.put(
                "/api/recipients/1",
                json={
                    "company_id": 2,
                    "item_record_id": 10,
                    "employee_id": None,
                },
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 200)
        update.assert_called_once_with(
            1,
            {
                "company_id": 2,
                "item_record_id": 10,
                "employee_id": None,
            },
            admin_id=1,
        )

    def test_update_requires_company_and_item_together(self):
        self.authenticate()
        token = self.csrf_token()

        with patch.object(recipient_routes, "update_recipient") as update:
            response = self.client.put(
                "/api/recipients/1",
                json={"company_id": 2},
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 400)
        update.assert_not_called()

    def test_partial_update_preserves_omitted_fields(self):
        self.authenticate()
        token = self.csrf_token()

        with patch.object(
            recipient_routes,
            "update_recipient",
            return_value={"id": "1", "status": "inactive"},
        ) as update:
            response = self.client.put(
                "/api/recipients/1",
                json={"status": "inactive"},
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 200)
        update.assert_called_once_with(
            1,
            {"status": "inactive"},
            admin_id=1,
        )

    def test_update_validates_email_against_existing_channel_state(self):
        self.authenticate()
        token = self.csrf_token()

        with (
            patch.object(
                recipient_routes,
                "get_recipient_by_id",
                return_value={"id": "1", "email_enabled": False, "email": None},
            ),
            patch.object(recipient_routes, "update_recipient") as update,
        ):
            response = self.client.put(
                "/api/recipients/1",
                json={"email_enabled": True},
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 400)
        self.assertIn("email is required", response.get_json()["message"])
        update.assert_not_called()

    def test_update_accepts_email_while_enabling_email_channel(self):
        self.authenticate()
        token = self.csrf_token()

        with (
            patch.object(
                recipient_routes,
                "get_recipient_by_id",
                return_value={"id": "1", "email_enabled": False, "email": None},
            ),
            patch.object(
                recipient_routes,
                "update_recipient",
                return_value={
                    "id": "1",
                    "email_enabled": True,
                    "email": "new@example.com",
                },
            ) as update,
        ):
            response = self.client.put(
                "/api/recipients/1",
                json={
                    "email": " new@example.com ",
                    "email_enabled": True,
                },
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 200)
        update.assert_called_once_with(
            1,
            {"email": "new@example.com", "email_enabled": True},
            admin_id=1,
        )

    def test_slack_only_update_does_not_require_or_read_recipient_email(self):
        self.authenticate()
        token = self.csrf_token()

        with (
            patch.object(recipient_routes, "get_recipient_by_id") as get_recipient,
            patch.object(
                recipient_routes,
                "update_recipient",
                return_value={"id": "1", "employee_id": None},
            ) as update,
        ):
            response = self.client.put(
                "/api/recipients/1",
                json={"slack_channel": "#alerts"},
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 200)
        get_recipient.assert_not_called()
        update.assert_called_once_with(
            1,
            {"slack_channel": "#alerts"},
            admin_id=1,
        )

    def test_update_normalizes_email_when_email_channel_is_already_enabled(self):
        self.authenticate()
        token = self.csrf_token()

        with (
            patch.object(
                recipient_routes,
                "get_recipient_by_id",
                return_value={
                    "id": "1",
                    "email_enabled": True,
                    "email": "old@example.com",
                },
            ),
            patch.object(
                recipient_routes,
                "update_recipient",
                return_value={"id": "1", "email": "new@example.com"},
            ) as update,
        ):
            response = self.client.put(
                "/api/recipients/1",
                json={"email": " new@example.com "},
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 200)
        update.assert_called_once_with(
            1,
            {"email": "new@example.com"},
            admin_id=1,
        )

    def test_update_can_disable_email_and_clear_recipient_address(self):
        self.authenticate()
        token = self.csrf_token()

        with (
            patch.object(
                recipient_routes,
                "get_recipient_by_id",
                return_value={
                    "id": "1",
                    "email_enabled": True,
                    "email": "person@example.com",
                },
            ),
            patch.object(
                recipient_routes,
                "update_recipient",
                return_value={"id": "1", "email_enabled": False, "email": None},
            ) as update,
        ):
            response = self.client.put(
                "/api/recipients/1",
                json={"email_enabled": False, "email": ""},
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 200)
        update.assert_called_once_with(
            1,
            {"email_enabled": False, "email": None},
            admin_id=1,
        )

    def test_recipient_with_reminder_history_cannot_be_deleted(self):
        self.authenticate()
        token = self.csrf_token()

        with patch.object(
            recipient_routes,
            "delete_recipient",
            side_effect=RecipientInUseError(
                "Recipient is referenced by reminder history and cannot be deleted."
            ),
        ):
            response = self.client.delete(
                "/api/recipients/1",
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 409)
        self.assertIn("reminder history", response.get_json()["message"])


class RecipientModelTests(unittest.TestCase):
    @staticmethod
    def recipient_row(*, email="recipient@example.com", recipient_id=1):
        return {
            "id": recipient_id,
            "employee_id": 7,
            "employee_name": "Employee",
            "employee_email": "employee@example.com",
            "employee_phone": None,
            "company_id": 2,
            "email": email,
            "company_name": "Company",
            "item_record_id": 10,
            "item_id": "ITEM-10",
            "item_name": "Item",
            "email_enabled": 1,
            "sms_enabled": 1,
            "slack_enabled": 1,
            "slack_user_id": None,
            "slack_channel": None,
            "status": "active",
            "created_at": None,
            "created_at_ms": None,
            "updated_at": None,
        }

    def test_get_recipient_returns_its_email_separately_from_employee_email(self):
        row = self.recipient_row()
        cursor = Mock()
        cursor.fetchone.return_value = row
        connection = Mock()
        connection.cursor.return_value = cursor

        with patch.object(
            recipient_model,
            "_get_connection",
            return_value=connection,
        ):
            recipient = recipient_model.get_recipient_by_id(1)

        self.assertEqual(recipient["email"], "recipient@example.com")
        self.assertEqual(recipient["employee_email"], "employee@example.com")
        query = cursor.execute.call_args.args[0]
        self.assertIn("r.email", query)
        self.assertIn("e.email AS employee_email", query)

    def test_recipient_search_includes_recipient_email(self):
        cursor = Mock()
        cursor.fetchall.return_value = [self.recipient_row()]
        connection = Mock()
        connection.cursor.return_value = cursor

        with patch.object(
            recipient_model,
            "_get_connection",
            return_value=connection,
        ):
            recipients = recipient_model.get_all_recipients(
                {"search": "recipient@example.com"}
            )

        self.assertEqual(recipients[0]["email"], "recipient@example.com")
        self.assertEqual(recipients[0]["employee_email"], "employee@example.com")
        query, values = cursor.execute.call_args.args
        self.assertIn("LOWER(COALESCE(r.email, '')) LIKE %s", query)
        self.assertIn("e.email AS employee_email", query)
        self.assertEqual(len(values), 10)

    def test_create_persists_email_and_includes_it_in_activity_changes(self):
        cursor = Mock()
        cursor.fetchone.side_effect = [
            {"id": 2},
            {"company_id": 2},
            self.recipient_row(recipient_id=12),
        ]
        connection = Mock()
        connection.cursor.return_value = cursor

        with (
            patch.object(
                recipient_model,
                "_get_connection",
                return_value=connection,
            ),
            patch.object(recipient_model, "record_activity") as record_activity,
        ):
            recipient_model.create_recipient(
                2,
                10,
                None,
                {
                    "email": "recipient@example.com",
                    "email_enabled": True,
                },
            )

        insert_query, insert_values = next(
            (call.args for call in cursor.execute.call_args_list
             if "INSERT INTO recipients" in call.args[0])
        )
        self.assertIn("email", insert_query)
        self.assertIn("recipient@example.com", insert_values)
        self.assertIn(
            "email",
            record_activity.call_args.kwargs["details"]["changed_fields"],
        )

    def test_update_persists_email_and_logs_the_changed_field(self):
        cursor = Mock()
        cursor.fetchone.side_effect = [
            self.recipient_row(),
            self.recipient_row(email="new@example.com"),
        ]
        connection = Mock()
        connection.cursor.return_value = cursor

        with (
            patch.object(
                recipient_model,
                "_get_connection",
                return_value=connection,
            ),
            patch.object(recipient_model, "record_activity") as record_activity,
        ):
            recipient = recipient_model.update_recipient(
                1,
                {"email": "new@example.com"},
            )

        self.assertEqual(recipient["email"], "new@example.com")
        update_call = next(
            call for call in cursor.execute.call_args_list
            if "UPDATE recipients SET email" in call.args[0]
        )
        self.assertEqual(
            update_call.args[1],
            ("new@example.com", 1),
        )
        self.assertEqual(
            record_activity.call_args.kwargs["details"]["changed_fields"],
            ["email"],
        )

    def test_partial_update_preserves_recipient_email_with_null_employee(self):
        existing = self.recipient_row(email="recipient@example.com")
        existing["employee_id"] = None
        existing["employee_email"] = "employee@example.com"
        updated = dict(existing, slack_channel="#alerts")
        cursor = Mock()
        cursor.fetchone.side_effect = [existing, updated]
        connection = Mock()
        connection.cursor.return_value = cursor

        with (
            patch.object(
                recipient_model,
                "_get_connection",
                return_value=connection,
            ),
            patch.object(recipient_model, "record_activity"),
        ):
            recipient = recipient_model.update_recipient(
                1,
                {"slack_channel": "#alerts"},
            )

        update_call = next(
            call for call in cursor.execute.call_args_list
            if "UPDATE recipients SET" in call.args[0]
        )
        self.assertIn("UPDATE recipients SET slack_channel = %s", update_call.args[0])
        self.assertEqual(update_call.args[1], ("#alerts", 1))
        self.assertIsNone(recipient["employee_id"])
        self.assertEqual(recipient["email"], "recipient@example.com")
        self.assertEqual(recipient["employee_email"], "employee@example.com")


if __name__ == "__main__":
    unittest.main()
