import os
import unittest
from datetime import datetime
from unittest.mock import patch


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
import models.settings_model as settings_model
import routes.settings_routes as settings_routes
from models.settings_model import SettingsConstraintError


class SettingsRouteTests(unittest.TestCase):
    def setUp(self):
        self.application = backend_app.create_app()
        self.application.config.update(TESTING=True)
        self.client = self.application.test_client()

    def authenticate(self, admin_id=7):
        with self.client.session_transaction() as flask_session:
            flask_session["admin_id"] = admin_id
            flask_session["admin_email"] = "admin@example.test"

    def csrf_token(self):
        response = self.client.get("/api/csrf-token")
        self.assertEqual(response.status_code, 200)
        return response.get_json()["csrf_token"]

    def test_all_settings_reads_require_admin_session(self):
        paths = (
            "/api/settings/general",
            "/api/settings/notifications",
            "/api/settings/reminders",
            "/api/settings/admin-preferences",
            "/api/settings/scheduler",
            "/api/settings/notification-templates",
            "/api/settings/notification-templates/email",
        )
        for path in paths:
            response = self.client.get(path)
            self.assertEqual(response.status_code, 401, path)

    def test_global_reminder_rule_mutation_routes_are_not_registered(self):
        registered_paths = {
            rule.rule for rule in self.application.url_map.iter_rules()
        }

        self.assertNotIn("/api/settings/reminder-rules", registered_paths)
        self.assertNotIn(
            "/api/settings/reminder-rules/<rule_code>",
            registered_paths,
        )

    def test_all_settings_writes_require_admin_and_csrf(self):
        paths = (
            ("/api/settings/general", {"organization_name": "Example"}),
            ("/api/settings/notifications", {"email_enabled": True}),
            ("/api/settings/reminders", {"reminders_enabled": True}),
            ("/api/settings/admin-preferences", {"theme": "dark"}),
            ("/api/settings/scheduler", {"enabled": False}),
            (
                "/api/settings/notification-templates/email",
                {
                    "name": "Email",
                    "subject": "Expiry",
                    "body": "Hello",
                    "enabled": True,
                },
            ),
        )
        for path, payload in paths:
            response = self.client.put(
                path,
                json=payload,
                headers={"X-CSRFToken": self.csrf_token()},
            )
            self.assertEqual(response.status_code, 401, path)

        self.authenticate()
        for path, payload in paths:
            response = self.client.put(path, json=payload)
            self.assertEqual(response.status_code, 400, path)
            self.assertEqual(response.get_json()["code"], "csrf_failed")

    def test_general_settings_get_and_update(self):
        self.authenticate()
        settings = {
            "organization_name": "Example",
            "timezone": "UTC",
            "date_format": "YYYY-MM-DD",
            "language": "English",
            "week_starts_on": "Monday",
        }
        with (
            patch.object(settings_routes, "get_general_settings", return_value=settings),
            patch.object(settings_routes, "update_general_settings", return_value=settings) as update,
        ):
            response = self.client.get("/api/settings/general")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.get_json()["settings"], settings)

            response = self.client.put(
                "/api/settings/general",
                json=settings,
                headers={"X-CSRFToken": self.csrf_token()},
            )
        self.assertEqual(response.status_code, 200)
        update.assert_called_once_with(7, settings)

    def test_general_settings_reject_invalid_values(self):
        self.authenticate()
        with patch.object(settings_routes, "update_general_settings") as update:
            response = self.client.put(
                "/api/settings/general",
                json={"timezone": "not/a-timezone"},
                headers={"X-CSRFToken": self.csrf_token()},
            )
        self.assertEqual(response.status_code, 400)
        update.assert_not_called()

    def test_notification_settings_validate_and_update_booleans(self):
        self.authenticate()
        with patch.object(
            settings_routes,
            "update_notification_settings",
            return_value={
                "email_enabled": True,
                "in_app_enabled": False,
                "browser_enabled": False,
                "daily_digest": True,
                "reminders_enabled": True,
                "include_expired": False,
            },
        ) as update:
            response = self.client.put(
                "/api/settings/notifications",
                json={
                    "email_enabled": True,
                    "in_app_enabled": False,
                    "daily_digest": True,
                },
                headers={"X-CSRFToken": self.csrf_token()},
            )
        self.assertEqual(response.status_code, 200)
        update.assert_called_once_with(
            7,
            {
                "email_enabled": True,
                "in_app_enabled": False,
                "daily_digest": True,
            },
        )

        with patch.object(settings_routes, "update_notification_settings") as invalid_update:
            response = self.client.put(
                "/api/settings/notifications",
                json={"browser_enabled": "false"},
                headers={"X-CSRFToken": self.csrf_token()},
            )
        self.assertEqual(response.status_code, 400)
        invalid_update.assert_not_called()

    def test_reminder_settings_and_default_days_round_trip(self):
        self.authenticate()
        with patch.object(
            settings_routes,
            "update_reminder_settings",
            return_value={"default_reminder_days": [180]},
        ) as update:
            response = self.client.put(
                "/api/settings/reminders",
                json={
                    "reminders_enabled": True,
                    "include_expired": False,
                    "default_reminder_days": [180],
                },
                headers={"X-CSRFToken": self.csrf_token()},
            )
        self.assertEqual(response.status_code, 200)
        update.assert_called_once_with(
            7,
            {
                "reminders_enabled": True,
                "include_expired": False,
                "default_reminder_days": [180],
            },
        )

    def test_reminder_settings_reject_invalid_values_and_global_rule_toggles(self):
        self.authenticate()
        invalid_payloads = (
            {"default_reminder_days": [14, 14]},
            {"default_reminder_days": [True]},
            {"rules": [{"rule_code": "DAILY", "enabled": False}]},
        )
        with patch.object(settings_routes, "update_reminder_settings") as update:
            for payload in invalid_payloads:
                response = self.client.put(
                    "/api/settings/reminders",
                    json=payload,
                    headers={"X-CSRFToken": self.csrf_token()},
                )
                self.assertEqual(response.status_code, 400)
        update.assert_not_called()

    def test_admin_preferences_are_scoped_to_session_admin(self):
        self.authenticate(admin_id=17)
        preferences = {
            "account": {"display_name": "Admin"},
            "appearance": {"theme": "dark", "compact_mode": True},
        }
        with (
            patch.object(
                settings_routes,
                "get_admin_preferences",
                return_value={"display_name": "Admin", "theme": "dark", "compact_mode": True},
            ) as get_preferences,
            patch.object(settings_routes, "update_admin_preferences", return_value=preferences) as update,
        ):
            response = self.client.get("/api/settings/admin-preferences")
            self.assertEqual(response.status_code, 200)
            get_preferences.assert_called_once_with(17)

            response = self.client.put(
                "/api/settings/admin-preferences",
                json={"admin_id": 18, "theme": "light"},
                headers={"X-CSRFToken": self.csrf_token()},
            )
            self.assertEqual(response.status_code, 400)
            update.assert_not_called()

            response = self.client.put(
                "/api/settings/admin-preferences",
                json={"theme": "dark", "compact_mode": True},
                headers={"X-CSRFToken": self.csrf_token()},
            )
        self.assertEqual(response.status_code, 200)
        update.assert_called_once_with(17, {"theme": "dark", "compact_mode": True})

    def test_scheduler_timestamps_are_read_only(self):
        self.authenticate()
        with patch.object(settings_routes, "update_scheduler_settings") as update:
            response = self.client.put(
                "/api/settings/scheduler",
                json={
                    "enabled": True,
                    "last_execution_at": "2026-01-01T10:00:00",
                },
                headers={"X-CSRFToken": self.csrf_token()},
            )
        self.assertEqual(response.status_code, 400)
        update.assert_not_called()

        with patch.object(
            settings_routes,
            "update_scheduler_settings",
            return_value={
                "enabled": True,
                "execution_time": "09:30:00",
                "stop_all_messages": False,
                "last_execution_at": None,
                "next_execution_at": None,
            },
        ) as update:
            response = self.client.put(
                "/api/settings/scheduler",
                json={
                    "enabled": True,
                    "execution_time": "09:30",
                    "stop_all_messages": False,
                },
                headers={"X-CSRFToken": self.csrf_token()},
            )
        self.assertEqual(response.status_code, 200)
        update.assert_called_once_with(
            7,
            {
                "enabled": True,
                "execution_time": "09:30",
                "stop_all_messages": False,
            },
        )

    def test_scheduler_rejects_invalid_time(self):
        self.authenticate()
        with patch.object(settings_routes, "update_scheduler_settings") as update:
            response = self.client.put(
                "/api/settings/scheduler",
                json={"execution_time": "28:75"},
                headers={"X-CSRFToken": self.csrf_token()},
            )
        self.assertEqual(response.status_code, 400)
        update.assert_not_called()

    def test_scheduler_settings_can_be_saved_without_a_daily_time(self):
        self.authenticate()
        with patch.object(
            settings_routes,
            "update_scheduler_settings",
            return_value={
                "enabled": True,
                "execution_time": "09:00:00",
                "stop_all_messages": False,
                "last_execution_at": None,
                "next_execution_at": None,
            },
        ) as update:
            response = self.client.put(
                "/api/settings/scheduler",
                json={
                    "enabled": True,
                    "stop_all_messages": False,
                },
                headers={"X-CSRFToken": self.csrf_token()},
            )

        self.assertEqual(response.status_code, 200)
        update.assert_called_once_with(
            7,
            {"enabled": True, "stop_all_messages": False},
        )

    def test_templates_get_by_list_and_channel_and_validate_updates(self):
        self.authenticate()
        template = {
            "id": 3,
            "channel": "email",
            "name": "Expiry",
            "subject": "Soon",
            "body": "Hello\n{unknown_placeholder}",
            "enabled": True,
            "updated_at": "2026-01-01T10:00:00",
        }
        with (
            patch.object(settings_routes, "get_notification_templates", return_value=[template]),
            patch.object(settings_routes, "get_notification_template", return_value=template) as get_one,
            patch.object(settings_routes, "update_notification_template", return_value=template) as update,
        ):
            response = self.client.get("/api/settings/notification-templates")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.get_json()["templates"], [template])

            response = self.client.get("/api/settings/notification-templates/email")
            self.assertEqual(response.status_code, 200)
            get_one.assert_called_once_with("email")

            response = self.client.put(
                "/api/settings/notification-templates/email",
                json={
                    "name": "Expiry",
                    "subject": "Soon",
                    "body": "Hello\n{unknown_placeholder}",
                    "enabled": False,
                },
                headers={"X-CSRFToken": self.csrf_token()},
            )
        self.assertEqual(response.status_code, 200)
        update.assert_called_once_with(
            7,
            "email",
            {
                "name": "Expiry",
                "subject": "Soon",
                "body": "Hello\n{unknown_placeholder}",
                "enabled": False,
            },
        )

    def test_sms_and_slack_updates_use_their_channel_and_preserve_newlines(self):
        self.authenticate()
        for channel in ("sms", "slack"):
            payload = {
                "name": channel.title(),
                "body": "First line\nSecond line",
                "enabled": True,
            }
            with patch.object(
                settings_routes,
                "update_notification_template",
                return_value={"channel": channel, **payload},
            ) as update:
                response = self.client.put(
                    f"/api/settings/notification-templates/{channel}",
                    json=payload,
                    headers={"X-CSRFToken": self.csrf_token()},
                )
            self.assertEqual(response.status_code, 200)
            update.assert_called_once_with(7, channel, payload)

    def test_template_validation_and_constraint_errors(self):
        self.authenticate()
        invalid = (
            ("email", {"name": "Email", "subject": "  ", "body": "Hello", "enabled": True}),
            ("sms", {"name": "SMS", "body": " ", "enabled": True}),
            ("other", {"name": "Other", "body": "Hello", "enabled": True}),
        )
        with patch.object(settings_routes, "update_notification_template") as update:
            for channel, payload in invalid:
                response = self.client.put(
                    f"/api/settings/notification-templates/{channel}",
                    json=payload,
                    headers={"X-CSRFToken": self.csrf_token()},
                )
                self.assertEqual(response.status_code, 400)
        update.assert_not_called()

        with patch.object(
            settings_routes,
            "update_notification_template",
            side_effect=SettingsConstraintError,
        ):
            response = self.client.put(
                "/api/settings/notification-templates/slack",
                json={"name": "Slack", "body": "Hello", "enabled": True},
                headers={"X-CSRFToken": self.csrf_token()},
            )
        self.assertEqual(response.status_code, 409)


class SettingsModelTests(unittest.TestCase):
    def test_general_settings_serializes_without_datetime_name_error(self):
        row = {
            "organization_name": "Test",
            "timezone": "America/New_York",
            "date_format": "MM/DD/YYYY",
            "language": "English",
            "week_starts_on": "Monday",
            "updated_at": datetime(2026, 12, 3, 10, 30),
        }

        class FakeCursor:
            def execute(self, query):
                self.query = query

            def fetchone(self):
                return row

            def close(self):
                pass

        class FakeConnection:
            def cursor(self, dictionary=False):
                self.dictionary = dictionary
                return FakeCursor()

            def close(self):
                pass

        with patch.object(
            settings_model,
            "get_db_connection",
            return_value=FakeConnection(),
        ):
            settings = settings_model.get_general_settings()

        self.assertEqual(settings["updated_at"], "2026-12-03T10:30:00")
        self.assertEqual(settings["timezone"], "America/New_York")


if __name__ == "__main__":
    unittest.main()
