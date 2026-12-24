import os
import unittest
from datetime import date, datetime
from unittest.mock import Mock, patch
from zoneinfo import ZoneInfo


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
import models.slack_service as slack_service
import models.scheduler_model as scheduler_model
from models.slack_service import (
    SlackConfigurationError,
    get_slack_configuration,
    get_slack_status,
    format_slack_message_dates,
    render_template,
    send_slack_message,
    send_slack_test_message,
    verify_slack_auth,
)
from slack_sdk.errors import SlackApiError


def enabled_env(**overrides):
    env = {
        "SLACK_ENABLED": "true",
        "SLACK_BOT_TOKEN": "xoxb-fake-test-token",
        "SLACK_DEFAULT_CHANNEL": "CDEFAULT",
        "SLACK_COMPANY_NAME": "Test Company",
    }
    env.update(overrides)
    return patch.dict(os.environ, env)


class SlackServiceTests(unittest.TestCase):
    def setUp(self):
        self.recipient = {
            "status": "active",
            "slack_enabled": 1,
            "slack_user_id": "U123",
            "slack_channel": "CRECIPIENT",
        }

    def test_missing_bot_token_is_reported_without_api_call(self):
        with enabled_env(SLACK_BOT_TOKEN=""):
            result = verify_slack_auth()
        self.assertFalse(result["success"])
        self.assertEqual(result["error"]["code"], "configuration_error")
        self.assertIn("SLACK_BOT_TOKEN", result["error"]["detail"])

    def test_missing_default_channel_is_clear_when_fallback_is_needed(self):
        with enabled_env(SLACK_DEFAULT_CHANNEL=""):
            result = send_slack_message(
                {**self.recipient, "slack_channel": "", "slack_user_id": ""},
                "Reminder",
                client=Mock(),
            )
        self.assertFalse(result["success"])
        self.assertEqual(result["error"]["code"], "configuration_error")
        self.assertIn("SLACK_DEFAULT_CHANNEL", result["error"]["detail"])

    def test_slack_disabled_prevents_client_creation_and_send(self):
        with enabled_env(SLACK_ENABLED="False"):
            with patch("models.slack_service.WebClient") as web_client:
                client = Mock()
                result = send_slack_message(
                    self.recipient,
                    "Reminder",
                    client=client,
                )
        self.assertFalse(result["success"])
        self.assertEqual(result["error"]["code"], "slack_disabled")
        web_client.assert_not_called()
        client.chat_postMessage.assert_not_called()

    def test_company_destination_uses_slack_guard_and_dynamic_template_values(self):
        with enabled_env():
            client = Mock()
            client.chat_postMessage.return_value = {
                "ok": True,
                "channel": "C-COMPANY",
                "ts": "123.456",
            }
            result = send_slack_message(
                {"company_based": True, "destination": "C-COMPANY"},
                "Company reminder",
                client=client,
            )
        self.assertTrue(result["success"])
        client.chat_postMessage.assert_called_once_with(
            channel="C-COMPANY",
            text="Company reminder",
        )

        message = render_template(
            "{company_name}|{employee_name}|{item_name}|{expiry_date}|{reminder_interval}",
            {
                "company_name": "Assigned Company",
                "employee_name": "Must Not Appear",
                "item_name": "License",
                "expiry_date": date(2027, 3, 2),
                "rule_name": "3 Months Before",
            },
        )
        self.assertEqual(
            message,
            "Assigned Company||License|03/02/2027|3 Months Before",
        )
        self.assertNotIn("Must Not Appear", message)

    def test_expiry_date_template_uses_new_york_datetime(self):
        cases = (
            ("2026-12-03", "12/03/2026"),
            ("2027-01-02", "01/02/2027"),
            ("2026-11-09", "11/09/2026"),
            (
                datetime(
                    2026,
                    12,
                    3,
                    tzinfo=ZoneInfo("Pacific/Kiritimati"),
                ),
                "12/02/2026 05:00:00",
            ),
            (
                datetime(2026, 12, 3, 10, 22, 35),
                "12/03/2026 10:22:35",
            ),
        )
        for expiry_date, expected in cases:
            with self.subTest(expiry_date=expiry_date):
                self.assertEqual(
                    render_template(
                        "{expiry_date}",
                        {"expiry_date": expiry_date},
                    ),
                    expected,
                )

    def test_expiry_datetime_converts_from_source_timezone_to_new_york(self):
        self.assertEqual(
            render_template(
                "{expiry_date}",
                {"expiry_date": datetime(2026, 1, 15, 15, 22, 33)},
                source_timezone="UTC",
            ),
            "01/15/2026 10:22:33",
        )
        self.assertEqual(
            render_template(
                "{expiry_date}",
                {"expiry_date": datetime(2026, 7, 15, 14, 22, 33)},
                source_timezone="UTC",
            ),
            "07/15/2026 10:22:33",
        )
        self.assertEqual(
            render_template(
                "{expiry_date}",
                {"expiry_date": "2026-03-08T06:30:00Z"},
                source_timezone="UTC",
            ),
            "03/08/2026 01:30:00",
        )
        self.assertEqual(
            render_template(
                "{expiry_date}",
                {"expiry_date": "2026-03-08T07:30:00Z"},
                source_timezone="UTC",
            ),
            "03/08/2026 03:30:00",
        )

    def test_retry_message_dates_convert_to_new_york(self):
        message = format_slack_message_dates(
            "Expiry 2026-12-03T10:22:35-08:00; "
            "legacy 2026-12-03T15:22:35; old expiry 2026-12-03",
            source_timezone="UTC",
        )
        self.assertEqual(
            message,
            "Expiry 12/03/2026 13:22:35; "
            "legacy 12/03/2026 10:22:35; old expiry 12/03/2026",
        )

    def test_slack_reminder_template_renders_exactly_without_employee_name(self):
        template = """Dear Team,

🏢 *Company Name:* {company_name}

📢 *Subject:* This is a reminder that your {item_name} is approaching its expiry date.

📦 *Item:* {item_name}

📅 *Expiry Date:* {expiry_date}

⏰ *Reminder:* {reminder_interval}

Please take the necessary action to renew this item before its expiry date to avoid additional costs, late payment penalties, or service disruptions.

Regards,
Reminder Management System"""
        message = render_template(
            template,
            {
                "company_name": "Example Corporation",
                "employee_name": "Must Not Appear",
                "item_name": "Operating License",
                "expiry_date": date(2027, 3, 2),
                "rule_name": "30 days before",
            },
        )

        self.assertEqual(message, """Dear Team,

🏢 *Company Name:* Example Corporation

📢 *Subject:* This is a reminder that your Operating License is approaching its expiry date.

📦 *Item:* Operating License

📅 *Expiry Date:* 03/02/2027

⏰ *Reminder:* 30 days before

Please take the necessary action to renew this item before its expiry date to avoid additional costs, late payment penalties, or service disruptions.

Regards,
Reminder Management System""")
        self.assertNotIn("Must Not Appear", message)
        self.assertNotIn("**", message)

    def test_company_destination_remains_blocked_when_slack_is_disabled(self):
        with enabled_env(SLACK_ENABLED="false"):
            client = Mock()
            result = send_slack_message(
                {"company_based": True, "destination": "C-COMPANY"},
                "Company reminder",
                client=client,
            )
        self.assertFalse(result["success"])
        self.assertEqual(result["error"]["code"], "slack_disabled")
        client.chat_postMessage.assert_not_called()

    def test_slack_enabled_flag_parses_true_and_false_strings(self):
        for value, expected in (("True", True), ("False", False)):
            with self.subTest(value=value), enabled_env(SLACK_ENABLED=value):
                self.assertIs(get_slack_configuration().enabled, expected)

    def test_app_startup_logs_effective_slack_setting_without_secrets(self):
        for value, expected in (("true", "ENABLED"), ("false", "DISABLED")):
            with self.subTest(value=value), enabled_env(SLACK_ENABLED=value):
                with self.assertLogs("app", level="WARNING") as captured:
                    backend_app.create_app()
            output = "\n".join(captured.output)
            self.assertIn(
                f"Effective Slack outbound delivery is {expected}.",
                output,
            )
            self.assertNotIn("xoxb-fake-test-token", output)

    def test_test_message_service_is_gated_when_slack_is_disabled(self):
        with enabled_env(SLACK_ENABLED="false"):
            client = Mock()
            result = send_slack_test_message(client=client)
        self.assertFalse(result["success"])
        self.assertEqual(result["error"]["code"], "slack_disabled")
        client.chat_postMessage.assert_not_called()

    def test_post_helper_blocks_slack_sdk_when_disabled(self):
        with enabled_env(SLACK_ENABLED="false"):
            client = Mock()
            result = slack_service._post_message(
                "CDEFAULT",
                "Mock reminder",
                client,
                get_slack_configuration(),
            )
        self.assertFalse(result["success"])
        self.assertEqual(result["error"]["code"], "slack_disabled")
        client.chat_postMessage.assert_not_called()

    def test_invalid_boolean_configuration_is_rejected(self):
        with enabled_env(SLACK_ENABLED="sometimes"):
            with self.assertRaisesRegex(
                SlackConfigurationError,
                "SLACK_ENABLED",
            ):
                get_slack_configuration()

    def test_status_reports_configuration_without_authentication(self):
        with enabled_env(SLACK_ENABLED="false"):
            status = get_slack_status()
        self.assertFalse(status["enabled"])
        self.assertTrue(status["bot_token_configured"])
        self.assertTrue(status["default_channel_configured"])
        self.assertFalse(status["authentication"]["checked"])
        self.assertNotIn("bot_token", status)

    def test_auth_test_success_and_invalid_token_are_structured(self):
        with enabled_env():
            with patch("models.slack_service.WebClient") as web_client:
                web_client.return_value.auth_test.return_value = {
                    "ok": True,
                    "team": "Workspace",
                    "user": "bot",
                }
                success = verify_slack_auth()
                web_client.return_value.auth_test.return_value = {
                    "ok": False,
                    "error": "invalid_auth",
                }
                invalid = verify_slack_auth()

        self.assertTrue(success["success"])
        self.assertEqual(success["team_name"], "Workspace")
        self.assertFalse(invalid["success"])
        self.assertEqual(invalid["error"]["code"], "invalid_auth")
        self.assertNotIn("xoxb-fake-test-token", repr(invalid))

    def test_send_uses_recipient_destination_before_default(self):
        with enabled_env():
            client = Mock()
            client.chat_postMessage.return_value = {
                "ok": True,
                "channel": "CRECIPIENT",
                "ts": "123.456",
            }
            result = send_slack_message(self.recipient, "Reminder", client=client)
        self.assertTrue(result["success"])
        self.assertEqual(result["provider_message_id"], "123.456")
        client.chat_postMessage.assert_called_once_with(
            channel="CRECIPIENT",
            text="Reminder",
        )

    def test_send_uses_recipient_user_id_then_default_fallback(self):
        with enabled_env():
            user_client = Mock()
            user_client.chat_postMessage.return_value = {
                "ok": True,
                "channel": "U123",
                "ts": "123",
            }
            user_result = send_slack_message(
                {**self.recipient, "slack_channel": ""},
                "Reminder",
                client=user_client,
            )
            fallback_client = Mock()
            fallback_client.chat_postMessage.return_value = {
                "ok": True,
                "channel": "CDEFAULT",
                "ts": "456",
            }
            fallback_result = send_slack_message(
                {**self.recipient, "slack_channel": "", "slack_user_id": ""},
                "Reminder",
                client=fallback_client,
            )
        self.assertTrue(user_result["success"])
        user_client.chat_postMessage.assert_called_once_with(
            channel="U123",
            text="Reminder",
        )
        self.assertTrue(fallback_result["success"])
        fallback_client.chat_postMessage.assert_called_once_with(
            channel="CDEFAULT",
            text="Reminder",
        )

    def test_api_rejection_and_exception_are_not_success(self):
        with enabled_env():
            rejected_client = Mock()
            rejected_client.chat_postMessage.return_value = {
                "ok": False,
                "error": "channel_not_found",
            }
            rejected = send_slack_message(
                self.recipient,
                "Reminder",
                client=rejected_client,
            )
            raised_client = Mock()
            raised_client.chat_postMessage.side_effect = SlackApiError(
                message="Slack API rejected request",
                response={"error": "invalid_auth"},
            )
            raised = send_slack_message(
                self.recipient,
                "Reminder",
                client=raised_client,
            )
        self.assertFalse(rejected["success"])
        self.assertEqual(rejected["error"]["code"], "channel_not_found")
        self.assertFalse(raised["success"])
        self.assertEqual(raised["error"]["code"], "invalid_auth")

    def test_network_timeout_is_reported(self):
        with enabled_env():
            client = Mock()
            client.chat_postMessage.side_effect = TimeoutError("request timed out")
            result = send_slack_message(
                self.recipient,
                "Reminder",
                client=client,
            )
        self.assertFalse(result["success"])
        self.assertEqual(result["error"]["code"], "timeout")

    def test_inactive_and_slack_disabled_recipients_are_refused(self):
        with enabled_env():
            inactive = send_slack_message(
                {**self.recipient, "status": "inactive"},
                "Reminder",
                client=Mock(),
            )
            disabled = send_slack_message(
                {**self.recipient, "slack_enabled": 0},
                "Reminder",
                client=Mock(),
            )
        self.assertEqual(inactive["error"]["code"], "recipient_inactive")
        self.assertEqual(disabled["error"]["code"], "recipient_slack_disabled")


class SlackRouteTests(unittest.TestCase):
    def setUp(self):
        self.application = backend_app.create_app()
        self.application.config.update(TESTING=True)
        self.client = self.application.test_client()

    def authenticate(self):
        with self.client.session_transaction() as flask_session:
            flask_session["admin_id"] = 7
            flask_session["admin_email"] = "admin@example.test"

    def csrf_token(self):
        return self.client.get("/api/csrf-token").get_json()["csrf_token"]

    def post_test_message(self, body=None):
        return self.client.post(
            "/api/slack/send-test-message",
            json={"confirm": True} if body is None else body,
            headers={"X-CSRFToken": self.csrf_token()},
        )

    def test_status_and_test_connection_require_admin(self):
        self.assertEqual(
            self.client.get("/api/slack/status").status_code,
            401,
        )
        csrf = self.csrf_token()
        self.assertEqual(
            self.client.post(
                "/api/slack/test-connection",
                headers={"X-CSRFToken": csrf},
            ).status_code,
            401,
        )

    def test_test_connection_requires_csrf_and_never_sends_message(self):
        self.authenticate()
        missing_csrf = self.client.post("/api/slack/test-connection")
        self.assertEqual(missing_csrf.status_code, 400)
        self.assertEqual(missing_csrf.get_json()["code"], "csrf_failed")

        auth_result = {
            "success": True,
            "error": None,
            "team_name": "Workspace",
            "user_name": "bot",
        }
        with patch("routes.slack_routes.verify_slack_auth", return_value=auth_result) as verify:
            with patch("models.slack_service.WebClient") as web_client:
                response = self.client.post(
                    "/api/slack/test-connection",
                    headers={"X-CSRFToken": self.csrf_token()},
                )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.get_json()["success"])
        verify.assert_called_once_with()
        web_client.return_value.chat_postMessage.assert_not_called()

    def test_status_does_not_expose_token_or_call_slack(self):
        self.authenticate()
        with enabled_env(SLACK_ENABLED="false"):
            with patch("models.slack_service.WebClient") as web_client:
                response = self.client.get("/api/slack/status")
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertFalse(payload["slack"]["enabled"])
        self.assertNotIn("xoxb-fake-test-token", repr(payload))
        web_client.assert_not_called()

    def test_test_message_requires_admin_and_csrf(self):
        csrf = self.csrf_token()
        unauthorized = self.client.post(
            "/api/slack/send-test-message",
            json={"confirm": True},
            headers={"X-CSRFToken": csrf},
        )
        self.assertEqual(unauthorized.status_code, 401)

        self.authenticate()
        csrf_rejected = self.client.post(
            "/api/slack/send-test-message",
            json={"confirm": True},
        )
        self.assertEqual(csrf_rejected.status_code, 400)
        self.assertEqual(csrf_rejected.get_json()["code"], "csrf_failed")

    def test_test_message_requires_explicit_confirmation(self):
        self.authenticate()
        with enabled_env(SLACK_ENABLED="false"):
            with patch("models.slack_service.WebClient") as web_client:
                response = self.post_test_message({"confirm": False})
        self.assertEqual(response.status_code, 400)
        web_client.assert_not_called()

    def test_test_message_is_blocked_when_slack_is_disabled(self):
        self.authenticate()
        with enabled_env(SLACK_ENABLED="false"):
            with patch("models.slack_service.WebClient") as web_client:
                response = self.post_test_message()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.get_json()["result"]["error"]["code"],
            "slack_disabled",
        )
        web_client.assert_not_called()

    def test_test_message_sends_exactly_once_to_default_when_enabled(self):
        self.authenticate()
        with enabled_env(SLACK_ENABLED="true"):
            with patch("models.slack_service.WebClient") as web_client:
                web_client.return_value.chat_postMessage.return_value = {
                    "ok": True,
                    "channel": "CDEFAULT",
                    "ts": "1712345678.000001",
                }
                with patch.object(
                    scheduler_model,
                    "run_safe_scheduler",
                ) as scheduler:
                    response = self.post_test_message()

        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertTrue(payload["success"])
        self.assertTrue(payload["test_message"])
        self.assertEqual(
            payload["result"]["provider_message_id"],
            "1712345678.000001",
        )
        web_client.return_value.chat_postMessage.assert_called_once()
        call = web_client.return_value.chat_postMessage.call_args
        self.assertEqual(call.kwargs["channel"], "CDEFAULT")
        self.assertIn("one-time Slack test message", call.kwargs["text"])
        scheduler.assert_not_called()

    def test_test_message_returns_invalid_channel_and_missing_scope_errors(self):
        self.authenticate()
        with enabled_env(SLACK_ENABLED="true"):
            for error_code in ("channel_not_found", "missing_scope"):
                with self.subTest(error_code=error_code):
                    with patch("models.slack_service.WebClient") as web_client:
                        web_client.return_value.chat_postMessage.side_effect = (
                            SlackApiError(
                                message="Mocked Slack API error",
                                response={"error": error_code},
                            )
                        )
                        response = self.post_test_message()
                self.assertEqual(response.status_code, 502)
                self.assertFalse(response.get_json()["success"])
                self.assertEqual(
                    response.get_json()["result"]["error"]["code"],
                    error_code,
                )

    def test_test_message_returns_network_failure(self):
        self.authenticate()
        with enabled_env(SLACK_ENABLED="true"):
            with patch("models.slack_service.WebClient") as web_client:
                web_client.return_value.chat_postMessage.side_effect = TimeoutError(
                    "request timed out",
                )
                response = self.post_test_message()
        self.assertEqual(response.status_code, 502)
        self.assertEqual(
            response.get_json()["result"]["error"]["code"],
            "timeout",
        )


class SchedulerDeliveryGateTests(unittest.TestCase):
    def test_stop_all_and_slack_disabled_never_call_slack(self):
        class FakeCursor:
            def __init__(self, stop_all):
                self.stop_all = stop_all
                self.result = None
                self.rowcount = 1
                self.lastrowid = 4

            def execute(self, query, _params=()):
                sql = " ".join(query.lower().split())
                if "show columns from companies" in sql:
                    self.result = [
                        {"Field": "company_name"},
                        {"Field": "id"},
                        {"Field": "is_active"},
                        {"Field": "slack_channel"},
                    ]
                elif "select enabled, stop_all_messages" in sql:
                    self.result = {
                        "enabled": 1,
                        "stop_all_messages": self.stop_all,
                    }
                elif "select timezone, reminders_enabled, email_enabled" in sql:
                    self.result = {
                        "timezone": "America/New_York",
                        "reminders_enabled": 1,
                        "email_enabled": 0,
                    }
                elif "from reminder_rules" in sql:
                    self.result = [
                        {"id": 1, "rule_code": "6_MONTHS", "name": "6 Months Before", "interval_unit": "months", "interval_value": 6},
                        {"id": 2, "rule_code": "5_MONTHS", "name": "5 Months Before", "interval_unit": "months", "interval_value": 5},
                        {"id": 3, "rule_code": "4_MONTHS", "name": "4 Months Before", "interval_unit": "months", "interval_value": 4},
                        {"id": 4, "rule_code": "3_MONTHS", "name": "3 Months Before", "interval_unit": "months", "interval_value": 3},
                        {"id": 5, "rule_code": "2_MONTHS", "name": "2 Months Before", "interval_unit": "months", "interval_value": 2},
                        {"id": 6, "rule_code": "1_MONTH", "name": "1 Month Before", "interval_unit": "months", "interval_value": 1},
                        {"id": 7, "rule_code": "DAILY", "name": "Daily Reminder", "interval_unit": "days", "interval_value": 1},
                        {"id": 8, "rule_code": "EXPIRY_DAY", "name": "On Expiry Date", "interval_unit": "days", "interval_value": 0},
                    ]
                elif "from items as i" in sql and "left join recipients" in sql:
                    self.result = [{
                        "item_record_id": 11,
                        "item_id": "CERT-11",
                        "item_name": "Certificate",
                        "company_id": 3,
                        "company_name": "Example Corporation",
                        "employee_id": 2,
                        "expiry_date": date(2026, 12, 1),
                        "employee_name": "Example Employee",
                        "recipient_id": 8,
                        "recipient_status": "active",
                        "recipient_email_enabled": 0,
                        "sms_enabled": 0,
                        "created_at_timestamp": datetime(
                            2026,
                            11,
                            1,
                            tzinfo=ZoneInfo("UTC"),
                        ).timestamp(),
                        "slack_recipient_id": 8,
                        "slack_recipient_status": "active",
                        "slack_recipient_enabled": 1,
                        "slack_employee_id": 2,
                        "slack_employee_name": "Example Employee",
                        "slack_user_id": "U123",
                        "slack_channel": "C123",
                        "renewal_cycle_id": "cycle-1",
                    }]
                elif "select channel, enabled, body from notification_templates" in sql:
                    self.result = [{
                        "channel": "slack",
                        "enabled": 1,
                        "body": "Certificate {item_name} expires {expiry_date}",
                    }]
                elif "from reminder_log as rl" in sql and "where rl.item_record_id = %s" in sql:
                    self.result = None
                elif "from reminder_log as rl" in sql and "rl.item_record_id in (" in sql:
                    self.result = []
                elif "insert into scheduler_runs" in sql:
                    self.lastrowid = 4
                    self.result = None
                else:
                    self.result = None

            def fetchone(self):
                return self.result

            def fetchall(self):
                return self.result

            def close(self):
                pass

        class FakeConnection:
            def __init__(self, stop_all):
                self.fake_cursor = FakeCursor(stop_all)

            def cursor(self, dictionary=False):
                self.assert_dictionary = dictionary
                return self.fake_cursor

            def commit(self):
                pass

            def rollback(self):
                pass

            def close(self):
                pass

        now = datetime(2026, 12, 1, 9, 0, tzinfo=ZoneInfo("America/New_York"))
        for stop_all, enabled in ((1, "true"), (0, "false")):
            with self.subTest(stop_all=stop_all, slack_enabled=enabled):
                connection = FakeConnection(stop_all)
                with patch.dict(os.environ, {
                    "SLACK_ENABLED": enabled,
                    "SLACK_BOT_TOKEN": "xoxb-fake-test-token",
                    "SLACK_DEFAULT_CHANNEL": "CDEFAULT",
                }):
                    with patch.object(
                        scheduler_model,
                        "_get_connection",
                        return_value=connection,
                    ):
                        with patch.object(scheduler_model, "send_slack_message") as send:
                            scheduler_model.run_safe_scheduler(7, now=now)
                send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
