import os
import unittest
from datetime import date
from datetime import datetime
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
import models.calendar_model as calendar_model
import routes.calendar_routes as calendar_routes


class CalendarRouteTests(unittest.TestCase):
    def setUp(self):
        self.application = backend_app.create_app()
        self.application.config.update(TESTING=True)
        self.client = self.application.test_client()

    def authenticate(self):
        with self.client.session_transaction() as flask_session:
            flask_session["admin_id"] = 7
            flask_session["admin_email"] = "admin@example.test"

    def test_calendar_reads_require_admin_session(self):
        for path in (
            "/api/calendar/events?start_date=2026-01-01&end_date=2026-01-31",
            "/api/calendar/upcoming?start_date=2026-01-01",
            "/api/calendar/filters",
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 401, path)

    def test_event_query_validates_dates_and_range(self):
        self.authenticate()
        invalid_queries = (
            "",
            "?start_date=2026-02-30&end_date=2026-03-01",
            "?start_date=2026-02-02&end_date=2026-02-01",
            "?start_date=20260201&end_date=2026-02-01",
        )

        with patch.object(calendar_routes, "get_calendar_events") as get_events:
            for query in invalid_queries:
                response = self.client.get(f"/api/calendar/events{query}")
                self.assertEqual(response.status_code, 400, query)
            get_events.assert_not_called()

    def test_events_return_item_and_joined_employee_details(self):
        self.authenticate()
        events = [{
            "id": 9,
            "item_id": "ITM-009",
            "item_name": "Laptop",
            "category": "Electronics",
            "employee_id": 3,
            "employee_name": "Jordan Lee",
            "employee_email": "jordan@example.test",
            "employee_phone": "555-0100",
            "issue_date": "2025-01-01",
            "expiry_date": "2026-02-10",
        }]

        with patch.object(
            calendar_routes,
            "get_calendar_events",
            return_value=events,
        ) as get_events:
            response = self.client.get(
                "/api/calendar/events"
                "?start_date=2026-02-01&end_date=2026-02-28"
                "&employee_id=3&category=Electronics"
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["events"], events)
        get_events.assert_called_once_with(
            "2026-02-01",
            "2026-02-28",
            {"employee_id": 3, "category": "Electronics"},
        )

    def test_event_filters_reject_invalid_values(self):
        self.authenticate()
        with patch.object(calendar_routes, "get_calendar_events") as get_events:
            for query in (
                "employee_id=0",
                "employee_id=abc",
                f"category={'x' * 101}",
            ):
                response = self.client.get(
                    "/api/calendar/events"
                    "?start_date=2026-02-01&end_date=2026-02-28"
                    f"&{query}"
                )
                self.assertEqual(response.status_code, 400, query)
            get_events.assert_not_called()

    def test_filters_return_available_categories(self):
        self.authenticate()
        with patch.object(
            calendar_routes,
            "get_calendar_categories",
            return_value=["Electronics", "Safety"],
        ):
            response = self.client.get("/api/calendar/filters")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["categories"], ["Electronics", "Safety"])

    def test_upcoming_events_validate_date_and_return_joined_details(self):
        self.authenticate()
        events = [{
            "id": 9,
            "item_id": "ITM-009",
            "employee_name": "Jordan Lee",
            "employee_email": "jordan@example.test",
            "employee_phone": "555-0100",
            "expiry_date": "2026-02-10",
        }]

        with patch.object(
            calendar_routes,
            "get_upcoming_calendar_events",
            return_value=events,
        ) as get_upcoming:
            response = self.client.get(
                "/api/calendar/upcoming?start_date=2026-02-01"
            )
            invalid_response = self.client.get(
                "/api/calendar/upcoming?start_date=not-a-date"
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["events"], events)
        get_upcoming.assert_called_once_with("2026-02-01")
        self.assertEqual(invalid_response.status_code, 400)

    def test_database_unavailable_is_reported_without_internal_details(self):
        self.authenticate()
        with patch.object(
            calendar_routes,
            "get_calendar_events",
            side_effect=calendar_model.CalendarDatabaseUnavailableError,
        ):
            response = self.client.get(
                "/api/calendar/events"
                "?start_date=2026-02-01&end_date=2026-02-28"
            )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.get_json()["message"],
            "Calendar events are temporarily unavailable.",
        )


class CalendarModelTests(unittest.TestCase):
    def test_events_preserve_unassigned_items_and_parameterize_date_range(self):
        event = {
            "id": 9,
            "item_id": "ITM-009",
            "employee_id": None,
            "employee_name": None,
            "employee_email": None,
            "employee_phone": None,
            "issue_date": date(2025, 1, 1),
            "expiry_date": date(2026, 2, 10),
        }

        class FakeCursor:
            def execute(self, query, values):
                self.query = query
                self.values = values

            def fetchall(self):
                return [event]

            def close(self):
                pass

        class FakeConnection:
            def __init__(self):
                self.fake_cursor = FakeCursor()

            def cursor(self, dictionary=False):
                self.dictionary = dictionary
                return self.fake_cursor

            def close(self):
                pass

        connection = FakeConnection()
        with patch.object(
            calendar_model,
            "get_db_connection",
            return_value=connection,
        ):
            result = calendar_model.get_calendar_events(
                "2026-02-01",
                "2026-02-28",
                {"category": "Electronics"},
            )

        self.assertIn(
            "LEFT JOIN employees AS e ON e.id = i.employee_id",
            connection.fake_cursor.query,
        )
        self.assertEqual(
            connection.fake_cursor.values,
            (
                datetime(2026, 2, 1),
                datetime(2026, 3, 1),
                "Electronics",
            ),
        )
        self.assertTrue(connection.dictionary)
        self.assertIsNone(result[0]["employee_name"])
        self.assertEqual(result[0]["issue_date"], "2025-01-01")
        self.assertEqual(result[0]["expiry_date"], "2026-02-10")
