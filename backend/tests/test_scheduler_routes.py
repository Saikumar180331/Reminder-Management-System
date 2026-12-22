import os
import unittest
from unittest.mock import Mock, patch

TEST_ENV = {
    "APP_ENV": "development",
    "FLASK_DEBUG": "false",
    "SECRET_KEY": "test-only-secret-key-with-at-least-32-bytes",
    "MYSQL_HOST": "127.0.0.1",
    "MYSQL_PORT": "3306",
    "MYSQL_DATABASE": "reminder_management_test",
    "MYSQL_USER": "test_user",
    "MYSQL_PASSWORD": "test_password",
    "CORS_ORIGINS": "http://127.0.0.1:5173",
    "BACKGROUND_SCHEDULER_ENABLED": "false",
}
os.environ.update(TEST_ENV)

import app as backend_app
from models.scheduler_model import SlackDeliveryDisabledError
import routes.scheduler_routes as scheduler_routes


class SchedulerRouteTests(unittest.TestCase):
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

    def test_scheduler_reads_require_admin_session(self):
        for path in (
            "/api/scheduler/status",
            "/api/scheduler/history",
            "/api/scheduler/history/1",
            "/api/scheduler/upcoming",
            "/api/scheduler/upcoming/1/EXPIRY_DAY",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 401)

    def test_scheduler_status_returns_continuous_mode_and_timezone(self):
        self.authenticate()
        status = {
            "enabled": True,
            "execution_time": "09:00",
            "stop_all_messages": False,
            "last_execution_at": None,
            "next_execution_at": "2026-12-03T09:00:00-05:00",
            "timezone": "America/New_York",
        }
        self.application.config["BACKGROUND_SCHEDULER_ENABLED"] = True
        with patch.object(
            scheduler_routes,
            "get_scheduler_status",
            return_value=status,
        ) as get_status:
            with patch(
                "routes.scheduler_routes.get_slack_configuration",
                return_value=Mock(enabled=False),
            ):
                response = self.client.get("/api/scheduler/status")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["success"])
        response_status = response.get_json()["status"]
        self.assertEqual(response_status["execution_mode"], "continuous")
        self.assertEqual(response_status["poll_interval_seconds"], 30)
        self.assertTrue(response_status["background_scheduler_enabled"])
        self.assertFalse(response_status["slack_delivery_enabled"])
        self.assertEqual(response_status["timezone"], "America/New_York")
        get_status.assert_called_once_with()

    def test_flask_startup_starts_background_worker_by_default(self):
        with patch.dict(os.environ):
            os.environ.pop("BACKGROUND_SCHEDULER_ENABLED", None)
            with patch(
                "models.scheduler_worker.start_background_scheduler"
            ) as start_worker:
                application = backend_app.create_app()

        self.assertTrue(application.config["BACKGROUND_SCHEDULER_ENABLED"])
        start_worker.assert_called_once_with(application)

    def test_scheduler_history_returns_expected_response_shape(self):
        self.authenticate()
        history = {
            "records": [{
                "id": "16",
                "executionType": "Manual",
                "executionStatus": "Completed",
                "timezone": "America/New_York",
            }],
            "total": 16,
            "page": 1,
            "pageSize": 1,
            "totalPages": 16,
        }
        with patch.object(
            scheduler_routes,
            "get_scheduler_history",
            return_value=history,
        ) as get_history:
            response = self.client.get(
                "/api/scheduler/history?page=1&page_size=1"
            )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["success"])
        self.assertEqual(response.get_json()["records"], history["records"])
        self.assertEqual(response.get_json()["total"], history["total"])
        get_history.assert_called_once_with({
            "page": 1,
            "page_size": 1,
            "start_date": None,
            "end_date": None,
            "status": None,
            "search": "",
        })

    def test_upcoming_filters_validate_before_database_access(self):
        self.authenticate()
        with patch.object(scheduler_routes, "get_upcoming_reminders") as get_upcoming:
            invalid_queries = (
                "start_date=20260201",
                "start_date=2026-02-30",
                "start_date=2026-02-02&end_date=2026-02-01",
                "channel=carrier-pigeon",
                "page=0",
            )
            for query in invalid_queries:
                with self.subTest(query=query):
                    response = self.client.get(f"/api/scheduler/upcoming?{query}")
                    self.assertEqual(response.status_code, 400)
            get_upcoming.assert_not_called()

    def test_upcoming_records_return_database_model_results(self):
        self.authenticate()
        reminders = [{
            "itemId": 10,
            "itemCode": "ITM-010",
            "itemName": "Laptop",
            "employeeName": "Jordan Lee",
            "expiryDate": "2026-10-10",
            "ruleId": "EXPIRY_DAY",
            "ruleName": "On Expiry Date",
            "scheduledReminderDate": "2026-10-10",
            "channels": ["email"],
            "status": "Scheduled (Delivery Disabled)",
            "deliveryEnabled": False,
        }]
        with patch.object(
            scheduler_routes,
            "get_upcoming_reminders",
            return_value={"records": reminders, "total": 1, "page": 1, "pageSize": 10, "totalPages": 1},
        ) as get_upcoming:
            response = self.client.get(
                "/api/scheduler/upcoming?start_date=2026-10-01&channel=email"
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["records"], reminders)
        self.assertFalse(response.get_json()["records"][0]["deliveryEnabled"])
        get_upcoming.assert_called_once_with({
            "page": 1,
            "page_size": 10,
            "start_date": scheduler_routes.date(2026, 10, 1),
            "end_date": None,
            "channel": "email",
            "search": "",
        })

    def test_manual_run_requires_csrf_and_never_enables_delivery(self):
        self.authenticate()
        without_csrf = self.client.post("/api/scheduler/run")
        self.assertEqual(without_csrf.status_code, 400)

        execution = {
            "id": "12",
            "deliveryEnabled": False,
            "successfulNotifications": 0,
            "failedNotifications": 0,
            "message": "Safe processing completed. No messages were sent.",
        }
        with patch.object(
            scheduler_routes,
            "run_safe_scheduler",
            return_value=execution,
        ) as run_safe_scheduler:
            response = self.client.post(
                "/api/scheduler/run",
                headers={"X-CSRFToken": self.csrf_token()},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["execution"], execution)
        self.assertFalse(response.get_json()["execution"]["deliveryEnabled"])
        run_safe_scheduler.assert_called_once_with(
            7,
            startup_at=self.application.config["SCHEDULER_STARTUP_AT_UTC"],
        )

    def test_slack_run_requires_admin_csrf_and_explicit_confirmation(self):
        self.assertEqual(
            self.client.post(
                "/api/scheduler/run-slack",
                json={"confirm": True},
                headers={"X-CSRFToken": self.csrf_token()},
            ).status_code,
            401,
        )

        self.authenticate()
        missing_csrf = self.client.post(
            "/api/scheduler/run-slack",
            json={"confirm": True},
        )
        self.assertEqual(missing_csrf.status_code, 400)
        self.assertEqual(missing_csrf.get_json()["code"], "csrf_failed")

        with patch.object(scheduler_routes, "run_slack_scheduler") as run_slack:
            missing_confirmation = self.client.post(
                "/api/scheduler/run-slack",
                json={},
                headers={"X-CSRFToken": self.csrf_token()},
            )
            text_payload = self.client.post(
                "/api/scheduler/run-slack",
                data='{"confirm":true}',
                content_type="text/plain",
                headers={"X-CSRFToken": self.csrf_token()},
            )
            unconfirmed = self.client.post(
                "/api/scheduler/run-slack",
                json={"confirm": True, "extra": "not allowed"},
                headers={"X-CSRFToken": self.csrf_token()},
            )
        self.assertEqual(missing_confirmation.status_code, 400)
        self.assertEqual(text_payload.status_code, 400)
        self.assertEqual(unconfirmed.status_code, 400)
        run_slack.assert_not_called()

        execution = {
            "id": "14",
            "eligibleReminders": 1,
            "successfulNotifications": 1,
            "failedNotifications": 0,
            "skippedReminders": [],
            "message": "Slack run completed.",
        }
        with patch.object(
            scheduler_routes,
            "run_slack_scheduler",
            return_value=execution,
        ) as run_slack:
            response = self.client.post(
                "/api/scheduler/run-slack",
                json={"confirm": True},
                headers={"X-CSRFToken": self.csrf_token()},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["execution"], execution)
        run_slack.assert_called_once_with(
            7,
            startup_at=self.application.config["SCHEDULER_STARTUP_AT_UTC"],
        )

        with patch.object(
            scheduler_routes,
            "run_slack_scheduler",
            side_effect=SlackDeliveryDisabledError("Slack is disabled."),
        ):
            disabled = self.client.post(
                "/api/scheduler/run-slack",
                json={"confirm": True},
                headers={"X-CSRFToken": self.csrf_token()},
            )
        self.assertEqual(disabled.status_code, 409)


if __name__ == "__main__":
    unittest.main()
