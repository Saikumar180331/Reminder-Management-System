import os
import unittest
from datetime import date, datetime
from unittest.mock import Mock, patch


os.environ.update({
    "APP_ENV": "development",
    "FLASK_DEBUG": "false",
    "SECRET_KEY": "test-only-secret-key-with-at-least-32-bytes",
    "MYSQL_HOST": "127.0.0.1",
    "MYSQL_PORT": "3306",
    "MYSQL_DATABASE": "reminder_management_test",
    "MYSQL_USER": "test_user",
    "MYSQL_PASSWORD": "test_password",
    "CORS_ORIGINS": "http://127.0.0.1:5173",
})

import app as backend_app
import models.item_model as item_model
import routes.item_routes as item_routes


def item_record(employee_id=2, employee_name="Example Employee"):
    return {
        "id": 12,
        "item_id": "CERT-12",
        "item_name": "Certificate",
        "category": "Certifications",
        "company_id": 3,
        "company_name": "Example Corporation",
        "employee_id": employee_id,
        "employee_name": employee_name if employee_id is not None else None,
        "employee_email": "employee@example.test" if employee_id is not None else None,
        "employee_phone": "555-0100" if employee_id is not None else None,
        "issue_date": "2025-01-01",
        "expiry_date": "2026-12-01",
        "renewal_duration_years": 1,
        "renewal_cycle_id": "cycle-1",
        "created_at": "2025-01-01T00:00:00",
        "updated_at": "2025-01-01T00:00:00",
    }


class EditItemApiTests(unittest.TestCase):
    def setUp(self):
        self.application = backend_app.create_app()
        self.application.config.update(TESTING=True)
        self.client = self.application.test_client()

    def authenticate(self):
        with self.client.session_transaction() as flask_session:
            flask_session["admin_id"] = 7
            flask_session["admin_email"] = "admin@example.test"

    def csrf_token(self):
        response = self.client.get("/api/csrf-token")
        self.assertEqual(response.status_code, 200)
        return response.get_json()["csrf_token"]

    def test_item_detail_requires_admin_session(self):
        response = self.client.get("/api/items/12")

        self.assertEqual(response.status_code, 401)
        self.assertTrue(response.is_json)

    def test_item_detail_query_includes_company_and_optional_employee(self):
        for employee_id, employee_name in (
            (2, "Example Employee"),
            (None, None),
        ):
            with self.subTest(employee_id=employee_id):
                row = item_record(employee_id, employee_name)
                row["issue_date"] = date(2025, 1, 1)
                row["expiry_date"] = date(2026, 12, 1)
                cursor = Mock()
                cursor.fetchone.return_value = row
                cursor.fetchall.return_value = []
                connection = Mock()
                connection.cursor.return_value = cursor

                with patch.object(
                    item_model,
                    "_get_connection",
                    return_value=connection,
                ):
                    result = item_model.get_item_by_id(12)

                query = next(
                    call.args[0]
                    for call in cursor.execute.call_args_list
                    if "LEFT JOIN companies AS c" in call.args[0]
                )
                self.assertIn("LEFT JOIN companies AS c", query)
                self.assertIn("LEFT JOIN employees AS e", query)
                self.assertIn("i.company_id", query)
                self.assertIn("e.name AS employee_name", query)
                self.assertEqual(result["company_id"], 3)
                self.assertEqual(result["company_name"], "Example Corporation")
                self.assertEqual(result["employee_id"], employee_id)
                self.assertEqual(result["employee_name"], employee_name)

    def test_item_detail_is_json_with_company_and_optional_employee(self):
        self.authenticate()
        for employee_id, employee_name in (
            (2, "Example Employee"),
            (None, None),
        ):
            with self.subTest(employee_id=employee_id):
                with patch.object(
                    item_routes,
                    "get_item_by_id",
                    return_value=item_record(employee_id, employee_name),
                ):
                    response = self.client.get("/api/items/12")

                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.is_json)
                result = response.get_json()
                self.assertEqual(result["company_id"], 3)
                self.assertEqual(result["company_name"], "Example Corporation")
                self.assertEqual(result["employee_id"], employee_id)
                self.assertEqual(result["employee_name"], employee_name)

    def test_missing_and_invalid_item_ids_return_json_errors(self):
        self.authenticate()
        with patch.object(item_routes, "get_item_by_id", return_value=None):
            missing_response = self.client.get("/api/items/999999")
        invalid_response = self.client.get("/api/items/not-a-number")

        self.assertEqual(missing_response.status_code, 404)
        self.assertTrue(missing_response.is_json)
        self.assertEqual(missing_response.get_json()["message"], "Item not found.")
        self.assertEqual(invalid_response.status_code, 400)
        self.assertTrue(invalid_response.is_json)
        self.assertIn("positive integer", invalid_response.get_json()["message"])

    def test_update_accepts_assigned_and_unassigned_employee(self):
        self.authenticate()
        csrf_token = self.csrf_token()
        payload = {
            "item_name": "Certificate",
            "category": "Certifications",
            "company_id": 3,
            "employee_id": None,
            "issue_date": "2025-01-01",
            "expiry_date": "2026-12-01",
        }

        for employee_id in (2, None):
            with self.subTest(employee_id=employee_id):
                payload["employee_id"] = employee_id
                updated_item = item_record(employee_id)
                with patch.object(
                    item_routes,
                    "update_item",
                    return_value=updated_item,
                ) as update_item:
                    response = self.client.put(
                        "/api/items/12",
                        json=payload,
                        headers={"X-CSRFToken": csrf_token},
                    )

                self.assertEqual(response.status_code, 200)
                self.assertTrue(response.is_json)
                self.assertEqual(response.get_json()["item"]["company_id"], 3)
                self.assertEqual(
                    update_item.call_args.kwargs["employee_id"],
                    employee_id,
                )
                self.assertEqual(update_item.call_args.kwargs["company_id"], 3)

    def test_update_accepts_local_datetime_values_without_timezone_shifts(self):
        self.authenticate()
        csrf_token = self.csrf_token()
        payload = {
            "item_name": "Certificate",
            "category": "Certifications",
            "company_id": 3,
            "employee_id": None,
            "issue_date": "2026-12-03T08:15:00",
            "expiry_date": "2026-12-03T10:22:35",
        }
        with patch.object(
            item_routes,
            "update_item",
            return_value=item_record(employee_id=None),
        ) as update_item:
            response = self.client.put(
                "/api/items/12",
                json=payload,
                headers={"X-CSRFToken": csrf_token},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            update_item.call_args.kwargs["issue_date"],
            datetime(2026, 12, 3, 8, 15),
        )
        self.assertEqual(
            update_item.call_args.kwargs["expiry_date"],
            datetime(2026, 12, 3, 10, 22, 35),
        )

    def test_update_rejects_timezone_aware_item_datetimes(self):
        self.authenticate()
        csrf_token = self.csrf_token()
        payload = {
            "item_name": "Certificate",
            "category": "Certifications",
            "company_id": 3,
            "employee_id": None,
            "issue_date": "2026-12-03T08:15:00-05:00",
            "expiry_date": "2026-12-03T10:22:35-05:00",
        }
        with patch.object(item_routes, "update_item") as update_item:
            response = self.client.put(
                "/api/items/12",
                json=payload,
                headers={"X-CSRFToken": csrf_token},
            )

        self.assertEqual(response.status_code, 400)
        self.assertIn("timezone offset", response.get_json()["message"])
        update_item.assert_not_called()


if __name__ == "__main__":
    unittest.main()
