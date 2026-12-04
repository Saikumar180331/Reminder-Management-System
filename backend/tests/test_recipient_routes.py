import os
import unittest
from unittest.mock import patch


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
                },
                headers={"X-CSRFToken": token},
            )

        self.assertEqual(response.status_code, 201)
        create.assert_called_once_with(
            2,
            10,
            7,
            {"company_id": 2, "item_record_id": 10},
            admin_id=1,
        )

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


if __name__ == "__main__":
    unittest.main()
