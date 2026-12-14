import os
import unittest
from datetime import date
from unittest.mock import MagicMock, patch

import requests

from models import email_service


class EmailServiceTests(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(
            os.environ,
            {
                "EMAIL_ENABLED": "false",
                "BREVO_API_KEY": "",
                "BREVO_SENDER_EMAIL": "",
                "BREVO_SENDER_NAME": "",
            },
        )
        environment.start()
        self.addCleanup(environment.stop)

    @staticmethod
    def recipient(**overrides):
        return {
            "email": "recipient@example.com",
            "status": "active",
            "email_enabled": True,
            **overrides,
        }

    @staticmethod
    def configure_email(**overrides):
        settings = {
            "EMAIL_ENABLED": "true",
            "BREVO_API_KEY": "test-brevo-api-key",
            "BREVO_SENDER_EMAIL": "sender@example.com",
            "BREVO_SENDER_NAME": "Reminder Management System",
        }
        settings.update(overrides)
        os.environ.update(settings)

    @staticmethod
    def api_response(status_code, response_body=None, response_text=""):
        response = MagicMock()
        response.status_code = status_code
        response.json.return_value = response_body or {}
        response.text = response_text
        return response

    def send(self, recipient=None, *, html_body=None):
        return email_service.send_email_message(
            recipient or self.recipient(),
            "Reminder",
            "Plain reminder text",
            html_body,
        )

    def test_email_is_disabled_by_default(self):
        with patch.object(email_service.requests, "post") as post:
            result = self.send()

        self.assertFalse(result["success"])
        self.assertEqual(result["error"]["code"], "email_disabled")
        self.assertEqual(result["channel"], "email")
        self.assertFalse(email_service.get_email_status()["enabled"])
        self.assertFalse(email_service.is_email_delivery_configured())
        post.assert_not_called()

    def test_missing_api_key_is_rejected(self):
        self.configure_email(BREVO_API_KEY="")

        with patch.object(email_service.requests, "post") as post:
            result = self.send()

        self.assertEqual(result["error"]["code"], "configuration_error")
        self.assertIn("BREVO_API_KEY", result["error"]["detail"])
        post.assert_not_called()

    def test_missing_sender_email_is_rejected(self):
        self.configure_email(BREVO_SENDER_EMAIL="")

        with patch.object(email_service.requests, "post") as post:
            result = self.send()

        self.assertEqual(result["error"]["code"], "configuration_error")
        self.assertIn("BREVO_SENDER_EMAIL", result["error"]["detail"])
        post.assert_not_called()

    def test_invalid_sender_email_is_rejected(self):
        self.configure_email(BREVO_SENDER_EMAIL="invalid-sender")

        with patch.object(email_service.requests, "post") as post:
            result = self.send()

        self.assertEqual(result["error"]["code"], "configuration_error")
        self.assertIn("BREVO_SENDER_EMAIL", result["error"]["detail"])
        post.assert_not_called()

    def test_invalid_boolean_configuration_is_rejected(self):
        self.configure_email(EMAIL_ENABLED="sometimes")

        result = self.send()

        self.assertEqual(result["error"]["code"], "configuration_error")
        self.assertIn("EMAIL_ENABLED", result["error"]["detail"])

    def test_missing_recipient_email_is_rejected(self):
        self.configure_email()

        with patch.object(email_service.requests, "post") as post:
            result = self.send(self.recipient(email=None))

        self.assertEqual(result["error"]["code"], "recipient_email_missing")
        post.assert_not_called()

    def test_invalid_recipient_email_is_rejected(self):
        self.configure_email()

        with patch.object(email_service.requests, "post") as post:
            result = self.send(self.recipient(email="not-an-email"))

        self.assertEqual(result["error"]["code"], "recipient_email_invalid")
        post.assert_not_called()

    def test_inactive_recipient_is_rejected(self):
        self.configure_email()

        with patch.object(email_service.requests, "post") as post:
            result = self.send(self.recipient(status="inactive"))

        self.assertEqual(result["error"]["code"], "recipient_inactive")
        post.assert_not_called()

    def test_recipient_with_email_disabled_is_rejected(self):
        self.configure_email()

        with patch.object(email_service.requests, "post") as post:
            result = self.send(self.recipient(email_enabled=False))

        self.assertEqual(result["error"]["code"], "recipient_email_disabled")
        post.assert_not_called()

    def test_successful_brevo_submission_captures_message_id(self):
        self.configure_email()
        response = self.api_response(201, {"messageId": "<brevo-message-id>"})

        with patch.object(
            email_service.requests,
            "post",
            return_value=response,
        ) as post:
            result = self.send()

        self.assertEqual(
            result,
            {
                "success": True,
                "error": None,
                "provider_message_id": "<brevo-message-id>",
                "channel": "email",
            },
        )
        post.assert_called_once_with(
            email_service.BREVO_API_URL,
            headers={
                "api-key": "test-brevo-api-key",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json={
                "sender": {
                    "name": "Reminder Management System",
                    "email": "sender@example.com",
                },
                "to": [{"email": "recipient@example.com"}],
                "subject": "Reminder",
                "textContent": "Plain reminder text",
            },
            timeout=email_service.BREVO_TIMEOUT_SECONDS,
            allow_redirects=False,
        )

    def test_successful_submission_without_message_id_is_accepted(self):
        self.configure_email()

        with patch.object(
            email_service.requests,
            "post",
            return_value=self.api_response(201),
        ):
            result = self.send()

        self.assertTrue(result["success"])
        self.assertIsNone(result["provider_message_id"])

    def test_html_content_is_included_alongside_plain_text(self):
        self.configure_email()

        with patch.object(
            email_service.requests,
            "post",
            return_value=self.api_response(201),
        ) as post:
            result = self.send(html_body="<p>HTML reminder</p>")

        self.assertTrue(result["success"])
        payload = post.call_args.kwargs["json"]
        self.assertEqual(payload["textContent"], "Plain reminder text")
        self.assertEqual(payload["htmlContent"], "<p>HTML reminder</p>")

    def test_http_400_returns_sanitized_request_error(self):
        self.configure_email()
        response = self.api_response(
            400,
            response_text=(
                "test-brevo-api-key recipient@example.com "
                "Plain reminder text"
            ),
        )

        with (
            patch.object(
                email_service.requests,
                "post",
                return_value=response,
            ),
            self.assertLogs("models.email_service", level="WARNING") as logs,
        ):
            result = self.send()

        self.assertEqual(
            result["error"],
            {
                "code": "provider_bad_request",
                "detail": "Brevo rejected the email request.",
            },
        )
        logged = "\n".join(logs.output)
        self.assertNotIn("test-brevo-api-key", logged)
        self.assertNotIn("recipient@example.com", logged)
        self.assertNotIn("Plain reminder text", logged)
        self.assertNotIn(response.text, repr(result))

    def test_http_401_and_403_return_authentication_errors(self):
        self.configure_email()

        for status_code in (401, 403):
            with self.subTest(status_code=status_code):
                with patch.object(
                    email_service.requests,
                    "post",
                    return_value=self.api_response(status_code),
                ):
                    result = self.send()

                self.assertEqual(
                    result["error"]["code"],
                    "provider_authentication_failed",
                )
                self.assertEqual(
                    result["error"]["detail"],
                    "Brevo API authentication or permission failed.",
                )

    def test_http_429_is_reported_as_rate_limited(self):
        self.configure_email()

        with patch.object(
            email_service.requests,
            "post",
            return_value=self.api_response(429),
        ):
            result = self.send()

        self.assertEqual(result["error"]["code"], "rate_limited")
        self.assertEqual(result["error"]["detail"], "Brevo rate limit exceeded.")

    def test_http_5xx_is_reported_as_provider_unavailable(self):
        self.configure_email()

        with patch.object(
            email_service.requests,
            "post",
            return_value=self.api_response(503),
        ):
            result = self.send()

        self.assertEqual(result["error"]["code"], "provider_unavailable")
        self.assertEqual(
            result["error"]["detail"],
            "Brevo email service is temporarily unavailable.",
        )

    def test_api_redirect_is_not_followed(self):
        self.configure_email()

        with patch.object(
            email_service.requests,
            "post",
            return_value=self.api_response(302),
        ) as post:
            result = self.send()

        self.assertEqual(result["error"]["code"], "provider_error")
        self.assertFalse(post.call_args.kwargs["allow_redirects"])
        self.assertEqual(post.call_count, 1)

    def test_network_timeout_returns_safe_error(self):
        self.configure_email()

        with (
            patch.object(
                email_service.requests,
                "post",
                side_effect=requests.Timeout(
                    "test-brevo-api-key recipient@example.com "
                    "Plain reminder text",
                ),
            ),
            self.assertLogs("models.email_service", level="WARNING") as logs,
        ):
            result = self.send()

        self.assertEqual(result["error"]["code"], "timeout")
        self.assertEqual(
            result["error"]["detail"],
            "The Brevo email API request timed out.",
        )
        logged = "\n".join(logs.output)
        self.assertNotIn("test-brevo-api-key", logged)
        self.assertNotIn("recipient@example.com", logged)
        self.assertNotIn("Plain reminder text", logged)

    def test_connection_error_returns_safe_error(self):
        self.configure_email()

        with (
            patch.object(
                email_service.requests,
                "post",
                side_effect=requests.ConnectionError(
                    "test-brevo-api-key recipient@example.com "
                    "Plain reminder text",
                ),
            ),
            self.assertLogs("models.email_service", level="WARNING") as logs,
        ):
            result = self.send()

        self.assertEqual(result["error"]["code"], "network_error")
        self.assertEqual(
            result["error"]["detail"],
            "Unable to reach the Brevo email API.",
        )
        logged = "\n".join(logs.output)
        self.assertNotIn("test-brevo-api-key", logged)
        self.assertNotIn("recipient@example.com", logged)
        self.assertNotIn("Plain reminder text", logged)

    def test_request_exception_does_not_expose_sensitive_data(self):
        self.configure_email()

        with (
            patch.object(
                email_service.requests,
                "post",
                side_effect=requests.RequestException(
                    "test-brevo-api-key recipient@example.com "
                    "Plain reminder text",
                ),
            ),
            self.assertLogs("models.email_service", level="WARNING") as logs,
        ):
            result = self.send()

        self.assertEqual(result["error"]["code"], "network_error")
        logged = "\n".join(logs.output)
        self.assertNotIn("test-brevo-api-key", logged)
        self.assertNotIn("recipient@example.com", logged)
        self.assertNotIn("Plain reminder text", logged)

    def test_employee_email_is_never_used_as_a_fallback(self):
        self.configure_email()

        with patch.object(email_service.requests, "post") as post:
            result = self.send(
                {
                    "employee_email": "employee@example.com",
                    "status": "active",
                    "email_enabled": True,
                }
            )

        self.assertEqual(result["error"]["code"], "recipient_email_missing")
        post.assert_not_called()

    def test_email_configuration_status_never_contains_api_key(self):
        self.configure_email()

        status = email_service.get_email_status()
        configuration_repr = repr(email_service.get_email_configuration())

        self.assertTrue(email_service.is_email_delivery_configured())
        self.assertTrue(status["api_key_configured"])
        self.assertTrue(status["sender_email_configured"])
        self.assertTrue(status["sender_name_configured"])
        self.assertNotIn("test-brevo-api-key", repr(status))
        self.assertNotIn("test-brevo-api-key", configuration_repr)

    def test_test_email_is_not_sent_when_email_is_disabled(self):
        with patch.object(email_service.requests, "post") as post:
            result = email_service.send_email_test_message(
                "recipient@example.com"
            )

        self.assertEqual(result["error"]["code"], "email_disabled")
        post.assert_not_called()

    def test_test_email_uses_required_subject_when_enabled(self):
        self.configure_email()

        with patch.object(
            email_service.requests,
            "post",
            return_value=self.api_response(201),
        ) as post:
            result = email_service.send_email_test_message(
                "recipient@example.com"
            )

        self.assertTrue(result["success"])
        self.assertEqual(
            post.call_args.kwargs["json"]["subject"],
            "Reminder Management System - Email Test",
        )
        self.assertIn(
            "one-time test email",
            post.call_args.kwargs["json"]["textContent"],
        )

    def test_reminder_format_uses_required_fields_and_omits_employee_details(self):
        plain_text, html_body = email_service.format_email_reminder(
            {
                "company_name": "Acme",
                "item_name": "Certificate",
                "expiry_date": date(2027, 4, 5),
                "rule_name": "30 days before expiry",
                "employee_name": "Private Name",
                "employee_email": "private@example.com",
            },
            "Certificate expiry reminder",
        )

        for expected in (
            "Dear Team",
            "Company Name: Acme",
            "Subject: Certificate expiry reminder",
            "Item: Certificate",
            "Expiry Date: 04/05/2027",
            "Reminder: 30 days before expiry",
        ):
            self.assertIn(expected, plain_text)
            self.assertIn(expected.split(": ", 1)[-1], html_body)
        self.assertNotIn("Private Name", plain_text + html_body)
        self.assertNotIn("private@example.com", plain_text + html_body)

    def test_reminder_format_does_not_invent_missing_company_or_item(self):
        plain_text, html_body = email_service.format_email_reminder(
            {"expiry_date": "2027-04-05"},
            "Expiry reminder",
        )

        self.assertNotIn("Company Name:", plain_text)
        self.assertNotIn("Item:", plain_text)
        self.assertNotIn("Company Name:", html_body)
        self.assertNotIn("Item:", html_body)
        self.assertIn("Expiry Date: 04/05/2027", plain_text)

    def test_email_template_placeholders_are_rendered_and_html_is_escaped(self):
        plain_text, html_body = email_service.format_email_reminder(
            {
                "company_name": "<Acme>",
                "item_name": "Certificate",
                "expiry_date": date(2027, 4, 5),
                "employee_name": "Must not appear",
                "employee_email": "private@example.com",
            },
            "Expiry reminder",
            template_body=(
                "Dear Team,\nCompany: {{company_name}}\n"
                "Subject: {{subject}}\nItem: {{item_name}}\n"
                "Expiry: {{expiry_date}}\nReminder: {{reminder_name}}\n"
                "Employee: {{employee_name}} {{employee_email}}"
            ),
            reminder_name="30 days before expiry",
        )

        self.assertIn("Company: <Acme>", plain_text)
        self.assertIn("Expiry: 04/05/2027", plain_text)
        self.assertIn("Reminder: 30 days before expiry", plain_text)
        self.assertNotIn("Must not appear", plain_text + html_body)
        self.assertNotIn("private@example.com", plain_text + html_body)
        self.assertIn("&lt;Acme&gt;", html_body)

    def test_reminder_interval_placeholder_renders_every_supported_rule(self):
        reminder_rules = (
            "6 Months Before",
            "5 Months Before",
            "4 Months Before",
            "3 Months Before",
            "2 Months Before",
            "1 Month Before",
            "14 Days Before",
            "1 Day Before",
            "On Expiry Date",
        )

        for expected in reminder_rules:
            with self.subTest(expected=expected):
                plain_text, html_body = email_service.format_email_reminder(
                    {"item_name": "Certificate"},
                    "Expiry reminder",
                    template_body="Reminder: {reminder_interval}",
                    reminder_interval=expected,
                )

                self.assertEqual(plain_text, f"Reminder: {expected}")
                self.assertIn(expected, html_body)
                self.assertNotIn("{reminder_interval}", plain_text + html_body)

    def test_missing_reminder_interval_never_leaves_its_placeholder(self):
        plain_text, html_body = email_service.format_email_reminder(
            {"item_name": "Certificate"},
            "Expiry reminder",
            template_body="Reminder: {reminder_interval}",
        )

        self.assertEqual(plain_text, "Reminder: ")
        self.assertNotIn("{reminder_interval}", plain_text + html_body)


if __name__ == "__main__":
    unittest.main()
