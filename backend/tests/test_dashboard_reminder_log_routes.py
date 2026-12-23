import os
import unittest
from datetime import date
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
import models.dashboard_model as dashboard_model
import models.reminder_log_model as reminder_log_model
import routes.dashboard_routes as dashboard_routes
import routes.reminder_log_routes as reminder_log_routes


class DashboardReminderLogRouteTests(unittest.TestCase):
    def setUp(self):
        self.application = backend_app.create_app()
        self.application.config.update(TESTING=True)
        self.client = self.application.test_client()

    def authenticate(self):
        with self.client.session_transaction() as flask_session:
            flask_session["admin_id"] = 7
            flask_session["admin_email"] = "admin@example.test"

    def test_dashboard_and_reminder_log_require_admin_session(self):
        for path in (
            "/api/dashboard/summary",
            "/api/reminder-logs",
            "/api/reminder-logs/filters",
            "/api/reminder-logs/1",
            "/api/reminder-logs/1/attempts",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(path).status_code, 401)

    def test_dashboard_returns_aggregated_model_result(self):
        self.authenticate()
        summary = {
            "timezone": "UTC",
            "summary": {
                "total_items": 3,
                "reminder_processing_records": 2,
                "successful_delivery_attempts": 0,
            },
            "upcomingDeadlines": [],
        }
        with patch.object(
            dashboard_routes,
            "get_dashboard_summary",
            return_value=summary,
        ):
            response = self.client.get("/api/dashboard/summary")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["summary"], summary)

    def test_dashboard_query_keeps_unassigned_items_and_counts_sent_deliveries(self):
        cursor = Mock()
        cursor.fetchone.side_effect = [
            {
                "organization_name": "Test",
                "timezone": "America/New_York",
                "date_format": "MM/DD/YYYY",
                "reminders_enabled": 1,
            },
            {
                "total_employees": 1,
                "total_items": 1,
                "active_recipients": 0,
                "expired_items": 0,
                "expiring_soon": 1,
                "upcoming_expiries": 1,
                "reminder_processing_records": 1,
                "successful_delivery_attempts": 1,
                "failed_delivery_attempts": 0,
            },
        ]
        cursor.fetchall.side_effect = [
            [{
                "id": 11,
                "item_id": "ITEM-11",
                "item_name": "Unassigned item",
                "category": "License",
                "employee_id": None,
                "employee_name": None,
                "expiry_date": date(2027, 1, 1),
            }],
            [{
                "id": 11,
                "item_id": "ITEM-11",
                "item_name": "Unassigned item",
                "category": "License",
                "employee_id": None,
                "employee_name": None,
                "expiry_date": date(2027, 1, 1),
            }],
        ]
        connection = Mock()
        connection.cursor.return_value = cursor

        with patch.object(
            dashboard_model,
            "_get_connection",
            return_value=connection,
        ):
            result = dashboard_model.get_dashboard_summary()

        queries = [call.args[0].lower() for call in cursor.execute.call_args_list]
        self.assertTrue(any(
            "left join employees as e" in query
            for query in queries
        ))
        self.assertTrue(any(
            "status in ('sent', 'delivered')" in query
            for query in queries
        ))
        self.assertEqual(result["upcomingDeadlines"][0]["itemId"], "ITEM-11")
        self.assertEqual(result["timelineItems"][0]["item_id"], "ITEM-11")

    def test_reminder_log_filters_are_validated_and_passed_to_model(self):
        self.authenticate()
        with patch.object(
            reminder_log_routes,
            "get_reminder_logs",
            return_value={
                "records": [],
                "total": 0,
                "page": 1,
                "pageSize": 20,
                "totalPages": 1,
            },
        ) as get_logs:
            response = self.client.get(
                "/api/reminder-logs?status=failed&channel=email"
                "&reminder_date_from=2026-01-01&page=1&page_size=20"
                "&exclude_skipped=true"
            )
            sent = self.client.get("/api/reminder-logs?status=sent")
            skipped = self.client.get("/api/reminder-logs?status=skipped")
            unsupported_status = self.client.get(
                "/api/reminder-logs?status=simulated"
            )
            invalid_exclude_skipped = self.client.get(
                "/api/reminder-logs?exclude_skipped=perhaps"
            )
            invalid = self.client.get("/api/reminder-logs?status=simulated")
            invalid_date = self.client.get(
                "/api/reminder-logs?reminder_date_from=20260101"
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["total"], 0)
        expected_filters = {
            "search": "",
            "status": "failed",
            "channel": "email",
            "exclude_skipped": True,
            "reminder_date_from": reminder_log_routes.date(2026, 1, 1),
            "reminder_date_to": None,
            "expiry_date_from": None,
            "expiry_date_to": None,
            "page": 1,
            "page_size": 20,
        }
        get_logs.assert_any_call(expected_filters)
        self.assertEqual(get_logs.call_count, 3)
        self.assertEqual(get_logs.call_args_list[1].args[0]["status"], "sent")
        self.assertEqual(get_logs.call_args_list[2].args[0]["status"], "skipped")
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(invalid_exclude_skipped.status_code, 400)
        self.assertEqual(unsupported_status.status_code, 400)
        self.assertEqual(skipped.status_code, 200)
        self.assertEqual(sent.status_code, 200)
        self.assertEqual(invalid_date.status_code, 400)

    def test_reminder_log_status_filters_include_supported_empty_statuses(self):
        cursor = Mock()
        cursor.fetchall.return_value = [{"channel": "slack"}]
        connection = Mock()
        connection.cursor.return_value = cursor
        with patch.object(
            reminder_log_model,
            "_get_connection",
            return_value=connection,
        ):
            filters = reminder_log_model.get_reminder_log_filters()

        self.assertEqual(
            filters["statuses"],
            [
                "scheduled",
                "pending",
                "sent",
                "delivered",
                "failed",
                "retrying",
                "skipped",
            ],
        )
        self.assertEqual(filters["channels"], ["slack"])
        cursor.execute.assert_called_once_with(
            """
            SELECT DISTINCT channel
            FROM reminder_log
            ORDER BY channel
            """
        )

    def test_reminder_log_list_includes_processing_statuses(self):
        cursor = Mock()
        cursor.fetchone.return_value = {"total": 0}
        cursor.fetchall.return_value = []
        connection = Mock()
        connection.cursor.return_value = cursor
        filters = {
            "search": "",
            "status": "",
            "channel": "",
            "exclude_skipped": True,
            "reminder_date_from": None,
            "reminder_date_to": None,
            "expiry_date_from": None,
            "expiry_date_to": None,
            "page": 1,
            "page_size": 20,
        }
        with patch.object(
            reminder_log_model,
            "_get_connection",
            return_value=connection,
        ):
            result = reminder_log_model.get_reminder_logs(filters)

        self.assertEqual(result["records"], [])
        self.assertEqual(result["total"], 0)
        queries = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertTrue(all("rl.status IN" not in query for query in queries))
        self.assertTrue(all("rl.status <> 'skipped'" in query for query in queries))

    def test_reminder_log_pagination_preserves_filtered_count_and_page_offsets(self):
        cursor = Mock()
        cursor.fetchone.return_value = {"total": 41}
        cursor.fetchall.return_value = [{"id": 41}]
        connection = Mock()
        connection.cursor.return_value = cursor
        filters = {
            "search": "",
            "status": "sent",
            "channel": "email",
            "exclude_skipped": False,
            "reminder_date_from": None,
            "reminder_date_to": None,
            "expiry_date_from": None,
            "expiry_date_to": None,
            "page": 3,
            "page_size": 20,
        }

        with patch.object(
            reminder_log_model,
            "_get_connection",
            return_value=connection,
        ):
            result = reminder_log_model.get_reminder_logs(filters)

        self.assertEqual(result["total"], 41)
        self.assertEqual(result["page"], 3)
        self.assertEqual(result["pageSize"], 20)
        self.assertEqual(result["totalPages"], 3)
        self.assertEqual(result["records"], [{"id": "41"}])
        self.assertEqual(
            cursor.execute.call_args_list[1].args[1][-2:],
            (20, 40),
        )

    def test_reminder_log_details_can_load_processing_records(self):
        cursor = Mock()
        cursor.fetchone.return_value = None
        connection = Mock()
        connection.cursor.return_value = cursor
        with patch.object(
            reminder_log_model,
            "_get_connection",
            return_value=connection,
        ):
            self.assertIsNone(reminder_log_model.get_reminder_log(42))
            self.assertIsNone(reminder_log_model.get_reminder_log_attempts(42))

        queries = [call.args[0] for call in cursor.execute.call_args_list]
        self.assertIn("WHERE rl.id = %s", queries[0])
        self.assertIn("WHERE id = %s", queries[1])

    def test_log_serialization_keeps_actual_delivery_status(self):
        record = reminder_log_model._serialize_log({
            "id": 42,
            "scheduler_run_id": 7,
            "recipient_id": None,
            "status": "failed",
            "error_message": "Slack rejected the message.",
        })

        self.assertEqual(record["status"], "failed")


if __name__ == "__main__":
    unittest.main()
