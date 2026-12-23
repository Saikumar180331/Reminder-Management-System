import os
import unittest
from datetime import date
from unittest.mock import patch

from mysql.connector import ProgrammingError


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
import routes.activity_log_routes as activity_log_routes


class ActivityLogRouteTests(unittest.TestCase):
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

    def test_activity_log_reads_require_admin_session(self):
        paths = (
            "/api/activity-logs",
            "/api/activity-logs/filters",
            "/api/activity-logs/export",
            "/api/activity-logs/A-1",
        )
        for path in paths:
            response = self.client.get(path)
            self.assertEqual(response.status_code, 401, path)

    def test_list_passes_validated_filters_and_pagination(self):
        self.authenticate()
        with patch.object(
            activity_log_routes,
            "get_activity_log_page",
            return_value=([], 0, 3),
        ) as get_page:
            response = self.client.get(
                "/api/activity-logs"
                "?search=asset&category=Items&action=Item%20Added"
                "&start_date=2026-02-01&end_date=2026-02-02"
                "&page=2&page_size=5"
            )

        self.assertEqual(response.status_code, 200)
        get_page.assert_called_once_with(
            {
                "search": "asset",
                "category": "Items",
                "action": "Item Added",
                "start_date": date(2026, 2, 1),
                "end_date": date(2026, 2, 2),
            },
            2,
            5,
        )
        self.assertEqual(response.get_json()["pagination"]["total_records"], 3)

    def test_invalid_date_range_is_rejected_before_database_access(self):
        self.authenticate()
        with patch.object(activity_log_routes, "get_activity_log_page") as get_page:
            response = self.client.get(
                "/api/activity-logs?start_date=2026-03-02&end_date=2026-03-01"
            )

        self.assertEqual(response.status_code, 400)
        get_page.assert_not_called()

    def test_detail_and_filter_options_are_returned(self):
        self.authenticate()
        record = {"id": "A-12", "action": "Item Added"}
        options = {
            "categories": ["Items"],
            "actions": ["Item Added"],
            "timezone": "America/New_York",
            "date_format": "MM/DD/YYYY",
        }
        with (
            patch.object(
                activity_log_routes,
                "get_activity_log_by_id",
                return_value=record,
            ) as get_detail,
            patch.object(
                activity_log_routes,
                "get_activity_log_filter_options",
                return_value=options,
            ),
        ):
            detail_response = self.client.get("/api/activity-logs/A-12")
            filters_response = self.client.get("/api/activity-logs/filters")

        self.assertEqual(detail_response.status_code, 200)
        get_detail.assert_called_once_with("A-12")
        self.assertEqual(detail_response.get_json()["record"], record)
        self.assertEqual(filters_response.get_json()["timezone"], "America/New_York")

    def test_invalid_record_id_is_not_queried(self):
        self.authenticate()
        with patch.object(activity_log_routes, "get_activity_log_by_id") as get_detail:
            response = self.client.get("/api/activity-logs/invalid")

        self.assertEqual(response.status_code, 404)
        get_detail.assert_not_called()

    def test_export_limit_is_reported_without_deleting_records(self):
        self.authenticate()
        with patch.object(
            activity_log_routes,
            "export_activity_logs",
            side_effect=activity_log_routes.ActivityLogExportTooLargeError,
        ):
            response = self.client.get("/api/activity-logs/export")

        self.assertEqual(response.status_code, 413)
        self.assertIn("10,000", response.get_json()["message"])

    def test_reset_requires_admin_session_and_csrf(self):
        csrf_token = self.csrf_token()
        unauthenticated_response = self.client.delete(
            "/api/activity-logs",
            headers={"X-CSRFToken": csrf_token},
        )
        self.assertEqual(unauthenticated_response.status_code, 401)

        self.authenticate()
        missing_csrf_response = self.client.delete("/api/activity-logs")
        self.assertEqual(missing_csrf_response.status_code, 400)

        with patch.object(
            activity_log_routes,
            "reset_activity_logs",
            return_value=4,
        ) as reset_logs:
            response = self.client.delete(
                "/api/activity-logs",
                headers={"X-CSRFToken": csrf_token},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["deleted_count"], 4)
        self.assertTrue(response.get_json()["success"])
        reset_logs.assert_called_once_with()

    def test_individual_activity_record_delete_is_not_available(self):
        self.authenticate()
        response = self.client.delete(
            "/api/activity-logs/A-1",
            headers={"X-CSRFToken": self.csrf_token()},
        )
        self.assertEqual(response.status_code, 405)

    def test_reset_database_errors_return_json(self):
        self.authenticate()
        with patch.object(
            activity_log_routes,
            "reset_activity_logs",
            side_effect=RuntimeError("database failure"),
        ):
            response = self.client.delete(
                "/api/activity-logs",
                headers={"X-CSRFToken": self.csrf_token()},
            )

        self.assertEqual(response.status_code, 500)
        self.assertTrue(response.is_json)
        self.assertFalse(response.get_json()["success"])
        self.assertIn("temporarily unavailable", response.get_json()["message"])

    def test_query_errors_log_safe_driver_details_and_statement_stage(self):
        self.authenticate()
        database_error = ProgrammingError(
            "Not enough parameters for the SQL statement "
            "for value 'private@example.test'"
        )
        query_error = activity_log_routes.ActivityLogQueryError(
            "fetch_page_records",
            database_error,
        )

        with (
            patch.object(
                activity_log_routes,
                "get_activity_log_page",
                side_effect=query_error,
            ),
            patch.object(self.application.logger, "error") as log_error,
        ):
            response = self.client.get("/api/activity-logs?page=1&page_size=10")

        self.assertEqual(response.status_code, 500)
        self.assertEqual(
            response.get_json()["message"],
            "Activity Log data is temporarily unavailable.",
        )
        log_arguments = " ".join(
            str(value) for value in log_error.call_args.args
        )
        self.assertIn("fetch_page_records", log_arguments)
        self.assertIn("Not enough parameters", log_arguments)
        self.assertIn("[redacted]", log_arguments)
        self.assertNotIn("private@example.test", log_arguments)


if __name__ == "__main__":
    unittest.main()
