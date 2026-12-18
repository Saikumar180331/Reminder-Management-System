import os
import unittest
from datetime import date
from unittest.mock import MagicMock, patch

import requests

from models import email_service


class EmailServiceTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(
            os.environ,
            {
                "EMAIL_ENABLED": "true",
                "BREVO_API_KEY": "test-secret-key",
                "BREVO_API_TIMEOUT": "20",
                "EMAIL_FROM_NAME": "Reminder Management System",
                "EMAIL_FROM_ADDRESS": "remindersystem123@gmail.com",
            },
            clear=False,
        )
        self.environment.start()
        self.addCleanup(self.environment.stop)

    @staticmethod
    def recipient(**overrides):
        return {
            "email_addresses": ["recipient@example.com"],
            "status": "active",
            "email_enabled": True,
            "company_id": 1,
            **overrides,
        }

    def response(self, status=201, data=None):
        response = MagicMock()
        response.status_code = status
        response.json.return_value = (
            {"messageId": "msg-123"} if data is None else data
        )
        return response

    def send(self, recipient=None, html_body=None):
        return email_service.send_email_message(
            recipient or self.recipient(),
            "Reminder",
            "Plain reminder text",
            html_body,
        )

    def test_email_is_disabled_by_default(self):
        with patch.dict(os.environ, {"EMAIL_ENABLED": "false"}):
            with patch.object(email_service.requests, "post") as post:
                result = self.send()
        self.assertFalse(result["success"])
        self.assertEqual(result["error"]["code"], "email_disabled")
        post.assert_not_called()

    def test_successful_brevo_request_payload_and_headers(self):
        response = self.response()
        with patch.object(email_service.requests, "post", return_value=response) as post:
            result = self.send(html_body="<p>Reminder</p>")
        self.assertTrue(result["success"])
        self.assertEqual(result["provider_message_id"], "msg-123")
        post.assert_called_once()
        args, kwargs = post.call_args
        self.assertEqual(args[0], "https://api.brevo.com/v3/smtp/email")
        self.assertEqual(kwargs["timeout"], 20)
        self.assertEqual(kwargs["headers"]["api-key"], "test-secret-key")
        self.assertEqual(kwargs["headers"]["Content-Type"], "application/json")
        self.assertEqual(kwargs["headers"]["Accept"], "application/json")
        payload = kwargs["json"]
        self.assertEqual(payload["sender"], {
            "name": "Reminder Management System",
            "email": "remindersystem123@gmail.com",
        })
        self.assertEqual(payload["to"], [{"email": "recipient@example.com"}])
        self.assertEqual(payload["subject"], "Reminder")
        self.assertEqual(payload["textContent"], "Plain reminder text")
        self.assertEqual(payload["htmlContent"], "<p>Reminder</p>")
        self.assertNotIn("test-secret-key", repr(result))

    def test_missing_api_key_fails_closed(self):
        with patch.dict(os.environ, {"BREVO_API_KEY": ""}):
            with patch.object(email_service.requests, "post") as post:
                result = self.send()
        self.assertFalse(result["success"])
        self.assertEqual(result["error"]["code"], "configuration_error")
        post.assert_not_called()

    def test_missing_sender_configuration_fails_closed(self):
        for name, value in (
            ("EMAIL_FROM_ADDRESS", ""),
            ("EMAIL_FROM_ADDRESS", "not-an-email"),
            ("EMAIL_FROM_NAME", "Name\nInjected"),
        ):
            with self.subTest(name=name):
                with patch.dict(os.environ, {name: value}):
                    with patch.object(email_service.requests, "post") as post:
                        result = self.send()
                self.assertFalse(result["success"])
                self.assertEqual(result["error"]["code"], "configuration_error")
                post.assert_not_called()

    def test_http_4xx_errors_are_not_retryable(self):
        for status in (400, 401, 403, 422):
            with self.subTest(status=status):
                with patch.object(
                    email_service.requests,
                    "post",
                    return_value=self.response(status, {}),
                ):
                    result = self.send()
                self.assertFalse(result["success"])
                self.assertEqual(result["retryable_failed_addresses"], [])

    def test_http_5xx_errors_are_retryable(self):
        with patch.object(
            email_service.requests,
            "post",
            return_value=self.response(503, {}),
        ):
            result = self.send()
        self.assertFalse(result["success"])
        self.assertEqual(result["error"]["code"], "provider_unavailable")
        self.assertEqual(result["retryable_failed_addresses"], ["recipient@example.com"])

    def test_rate_limit_is_retryable(self):
        with patch.object(
            email_service.requests,
            "post",
            return_value=self.response(429, {}),
        ):
            result = self.send()
        self.assertEqual(result["retryable_failed_addresses"], ["recipient@example.com"])

    def test_connection_timeout_is_retryable(self):
        with patch.object(email_service.requests, "post", side_effect=requests.Timeout("private")):
            result = self.send()
        self.assertEqual(result["error"]["code"], "timeout")
        self.assertEqual(result["retryable_failed_addresses"], ["recipient@example.com"])
        self.assertNotIn("private", repr(result))

    def test_network_failure_is_retryable(self):
        with patch.object(email_service.requests, "post", side_effect=requests.ConnectionError("private")):
            result = self.send()
        self.assertEqual(result["error"]["code"], "network_error")
        self.assertEqual(result["retryable_failed_addresses"], ["recipient@example.com"])
        self.assertNotIn("private", repr(result))

    def test_invalid_api_response_is_not_retryable(self):
        response = self.response(201, {})
        with patch.object(email_service.requests, "post", return_value=response):
            result = self.send()
        self.assertFalse(result["success"])
        self.assertEqual(result["error"]["code"], "delivery_outcome_unavailable")
        self.assertEqual(result["retryable_failed_addresses"], [])

    def test_multiple_recipients_partial_success(self):
        first = self.response(201, {"messageId": "msg-1"})
        second = self.response(503, {})
        with patch.object(email_service.requests, "post", side_effect=[first, second]):
            result = self.send(self.recipient(email_addresses=[
                "first@example.com",
                "second@example.com",
            ]))
        self.assertFalse(result["success"])
        self.assertEqual(result["delivered_addresses"], ["first@example.com"])
        self.assertEqual(result["failed_addresses"], ["second@example.com"])
        self.assertEqual(result["retryable_failed_addresses"], ["second@example.com"])

    def test_successful_recipient_is_not_in_retryable_addresses(self):
        with patch.object(email_service.requests, "post", return_value=self.response()):
            result = self.send(self.recipient(email_addresses=["one@example.com"]))
        self.assertTrue(result["success"])
        self.assertEqual(result["delivered_addresses"], ["one@example.com"])
        self.assertEqual(result["retryable_failed_addresses"], [])

    def test_unsupported_company_and_missing_fallback_fail_closed(self):
        for company_id in (0, 3, True, None):
            with self.subTest(company_id=company_id):
                with patch.object(email_service.requests, "post") as post:
                    result = self.send(self.recipient(company_id=company_id))
                self.assertFalse(result["success"])
                post.assert_not_called()
        fallback = {
            "email": "legacy@example.com",
            "employee_email": "employee@example.com",
            "status": "active",
            "email_enabled": True,
            "company_id": 1,
        }
        with patch.object(email_service.requests, "post") as post:
            result = self.send(fallback)
        self.assertEqual(result["error"]["code"], "recipient_email_missing")
        post.assert_not_called()

    def test_api_key_is_never_logged(self):
        with patch.object(
            email_service.requests,
            "post",
            side_effect=requests.ConnectionError("test-secret-key"),
        ), self.assertLogs("models.email_service", level="WARNING") as logs:
            result = self.send()
        self.assertNotIn("test-secret-key", repr(result))
        self.assertNotIn("test-secret-key", "\n".join(logs.output))

    def test_test_email_uses_explicit_address_and_common_sender(self):
        with patch.object(
            email_service.requests,
            "post",
            return_value=self.response(),
        ) as post:
            result = email_service.send_email_test_message("test@example.com", 2)
        self.assertTrue(result["success"])
        self.assertEqual(post.call_args.kwargs["json"]["to"], [{"email": "test@example.com"}])
        self.assertEqual(
            post.call_args.kwargs["json"]["sender"]["email"],
            "remindersystem123@gmail.com",
        )

    def test_reminder_format_preserves_required_fields(self):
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
        self.assertIn("Dear Team", plain_text)
        self.assertIn("Acme", plain_text)
        self.assertIn("04/05/2027", plain_text)
        self.assertNotIn("Private Name", plain_text)
        self.assertIn("Acme", html_body)
