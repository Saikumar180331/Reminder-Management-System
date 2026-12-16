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
                "EMAIL_ENABLED": "false",
                "BREVO_API_KEY": "",
                "EMAIL_FROM_NAME": "",
                "EMAIL_FROM_ADDRESS": "",
                "BREVO_API_TIMEOUT": "",
            },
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

    @staticmethod
    def configure_email(**overrides):
        settings = {
            "EMAIL_ENABLED": "true",
            "BREVO_API_KEY": "test-brevo-api-key",
            "EMAIL_FROM_NAME": "Reminder Management System",
            "EMAIL_FROM_ADDRESS": "reminders123@gmail.com",
            "BREVO_API_TIMEOUT": "20",
        }
        settings.update(overrides)
        os.environ.update(settings)

    @staticmethod
    def api_response(status_code, response_body=None, response_text=""):
        response = MagicMock()
        response.status_code = status_code
        response.json.return_value = (
            {} if response_body is None else response_body
        )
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
        self.assertFalse(email_service.get_email_status(1)["enabled"])
        self.assertFalse(email_service.is_email_delivery_configured(1))
        post.assert_not_called()

    def test_one_brevo_account_supports_the_three_explicit_company_ids(self):
        for company_id in (1, 2, 3):
            with self.subTest(company_id=company_id):
                self.configure_email()
                response = self.api_response(
                    201,
                    {"messageId": f"brevo-id-{company_id}"},
                )
                with patch.object(
                    email_service.requests,
                    "post",
                    return_value=response,
                ) as post:
                    result = self.send(self.recipient(company_id=company_id))

                self.assertTrue(result["success"])
                self.assertEqual(result["delivered_addresses"], [
                    "recipient@example.com",
                ])
                post.assert_called_once()
                self.assertEqual(
                    post.call_args.args[0],
                    email_service.BREVO_API_URL,
                )
                self.assertEqual(
                    post.call_args.kwargs["headers"]["api-key"],
                    "test-brevo-api-key",
                )
                self.assertEqual(
                    post.call_args.kwargs["json"]["sender"],
                    {
                        "name": "Reminder Management System",
                        "email": "reminders123@gmail.com",
                    },
                )

    def test_unsupported_company_ids_fail_closed(self):
        self.configure_email()
        for company_id in (0, 4, True, None):
            with self.subTest(company_id=company_id):
                with patch.object(email_service.requests, "post") as post:
                    result = self.send(self.recipient(company_id=company_id))

                self.assertFalse(result["success"])
                self.assertEqual(result["error"]["code"], "configuration_error")
                self.assertIn("company ID", result["error"]["detail"])
                post.assert_not_called()

    def test_missing_api_key_is_rejected_without_request(self):
        self.configure_email(BREVO_API_KEY="")

        with patch.object(email_service.requests, "post") as post:
            result = self.send()

        self.assertEqual(result["error"]["code"], "configuration_error")
        self.assertIn("BREVO_API_KEY", result["error"]["detail"])
        post.assert_not_called()

    def test_invalid_api_key_is_rejected_without_exposure(self):
        self.configure_email(BREVO_API_KEY="invalid key\nvalue")

        with patch.object(email_service.requests, "post") as post:
            result = self.send()

        self.assertEqual(result["error"]["code"], "configuration_error")
        self.assertIn("BREVO_API_KEY", result["error"]["detail"])
        self.assertNotIn("invalid key", repr(result))
        post.assert_not_called()

    def test_missing_or_invalid_sender_configuration_is_rejected(self):
        for sender in ("", "not-an-email", "sender@example.com\nBcc:x@y.com"):
            with self.subTest(sender=sender):
                self.configure_email(EMAIL_FROM_ADDRESS=sender)
                with patch.object(email_service.requests, "post") as post:
                    result = self.send()

                self.assertEqual(
                    result["error"]["code"],
                    "configuration_error",
                )
                self.assertIn("EMAIL_FROM_ADDRESS", result["error"]["detail"])
                post.assert_not_called()

    def test_invalid_boolean_configuration_is_rejected(self):
        self.configure_email(EMAIL_ENABLED="sometimes")

        result = self.send()

        self.assertEqual(result["error"]["code"], "configuration_error")
        self.assertIn("EMAIL_ENABLED", result["error"]["detail"])

    def test_invalid_brevo_timeout_is_rejected_without_request(self):
        for timeout in ("not-a-number", "0", "301", "99999999999999999999"):
            with self.subTest(timeout=timeout):
                self.configure_email(BREVO_API_TIMEOUT=timeout)
                with patch.object(email_service.requests, "post") as post:
                    result = self.send()

                self.assertEqual(
                    result["error"]["code"],
                    "configuration_error",
                )
                self.assertIn("BREVO_API_TIMEOUT", result["error"]["detail"])
                post.assert_not_called()

    def test_missing_and_invalid_recipient_addresses_are_rejected(self):
        self.configure_email()
        cases = (
            (
                {
                    "email": "legacy@example.com",
                    "status": "active",
                    "email_enabled": True,
                    "company_id": 1,
                },
                "recipient_email_missing",
            ),
            (self.recipient(email_addresses=[]), "recipient_email_missing"),
            (
                self.recipient(email_addresses=["not-an-email"]),
                "recipient_email_invalid",
            ),
            (
                self.recipient(email_addresses=[
                    "valid@example.com",
                    "not-an-email",
                ]),
                "recipient_email_invalid",
            ),
        )
        for recipient, expected in cases:
            with self.subTest(expected=expected), patch.object(
                email_service.requests,
                "post",
            ) as post:
                result = self.send(recipient)

                self.assertEqual(result["error"]["code"], expected)
                post.assert_not_called()

    def test_inactive_or_disabled_recipient_is_not_sent(self):
        self.configure_email()
        for recipient, expected in (
            (self.recipient(status="inactive"), "recipient_inactive"),
            (
                self.recipient(email_enabled=False),
                "recipient_email_disabled",
            ),
        ):
            with self.subTest(expected=expected), patch.object(
                email_service.requests,
                "post",
            ) as post:
                result = self.send(recipient)

                self.assertEqual(result["error"]["code"], expected)
                post.assert_not_called()

    def test_successful_brevo_submission_uses_verified_sender_and_api_contract(self):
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
                "delivered_addresses": ["recipient@example.com"],
                "failed_addresses": [],
                "retryable_failed_addresses": [],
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
                    "email": "reminders123@gmail.com",
                },
                "to": [{"email": "recipient@example.com"}],
                "subject": "Reminder",
                "textContent": "Plain reminder text",
            },
            timeout=20,
            allow_redirects=False,
        )

    def test_successful_submission_accepts_optional_message_id(self):
        self.configure_email()

        with patch.object(
            email_service.requests,
            "post",
            return_value=self.api_response(201),
        ):
            result = self.send()

        self.assertTrue(result["success"])
        self.assertIsNone(result["provider_message_id"])
        self.assertEqual(result["delivered_addresses"], ["recipient@example.com"])

    def test_accepted_202_response_is_not_retried(self):
        self.configure_email()

        with patch.object(
            email_service.requests,
            "post",
            return_value=self.api_response(202),
        ):
            result = self.send()

        self.assertTrue(result["success"])
        self.assertEqual(result["delivered_addresses"], ["recipient@example.com"])

    def test_unexpected_success_status_fails_closed(self):
        self.configure_email()

        with patch.object(
            email_service.requests,
            "post",
            return_value=self.api_response(200),
        ):
            result = self.send()

        self.assertFalse(result["success"])
        self.assertEqual(
            result["error"]["code"],
            "delivery_outcome_unavailable",
        )
        self.assertEqual(result["delivered_addresses"], [])
        self.assertEqual(result["failed_addresses"], ["recipient@example.com"])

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

    def test_api_statuses_map_to_safe_error_categories(self):
        self.configure_email()
        cases = (
            (400, "provider_bad_request"),
            (401, "provider_authentication_failed"),
            (403, "provider_authentication_failed"),
            (408, "timeout"),
            (429, "rate_limited"),
            (503, "provider_unavailable"),
            (302, "provider_error"),
        )
        for status_code, expected in cases:
            with self.subTest(status_code=status_code), patch.object(
                email_service.requests,
                "post",
                return_value=self.api_response(
                    status_code,
                    response_text="private API key and response body",
                ),
            ):
                result = self.send()

                self.assertEqual(result["error"]["code"], expected)
                self.assertNotIn("private", repr(result))
                self.assertEqual(result["failed_addresses"], [
                    "recipient@example.com",
                ])

    def test_partial_recipient_success_is_reported_per_address(self):
        self.configure_email()
        responses = [
            self.api_response(201, {"messageId": "accepted-id"}),
            self.api_response(503, response_text="private response"),
        ]

        with patch.object(
            email_service.requests,
            "post",
            side_effect=responses,
        ) as post:
            result = self.send(self.recipient(email_addresses=[
                "first@example.com",
                "second@example.com",
            ]))

        self.assertFalse(result["success"])
        self.assertEqual(result["error"]["code"], "provider_unavailable")
        self.assertEqual(result["delivered_addresses"], ["first@example.com"])
        self.assertEqual(result["failed_addresses"], ["second@example.com"])
        self.assertEqual(
            result["retryable_failed_addresses"],
            ["second@example.com"],
        )
        self.assertEqual(post.call_count, 2)
        self.assertEqual(
            [call.kwargs["json"]["to"] for call in post.call_args_list],
            [
                [{"email": "first@example.com"}],
                [{"email": "second@example.com"}],
            ],
        )

    def test_mixed_failures_mark_only_temporary_address_retryable(self):
        self.configure_email()
        responses = [
            self.api_response(429),
            self.api_response(400),
        ]

        with patch.object(
            email_service.requests,
            "post",
            side_effect=responses,
        ):
            result = self.send(self.recipient(email_addresses=[
                "first@example.com",
                "second@example.com",
            ]))

        self.assertEqual(result["error"]["code"], "rate_limited")
        self.assertEqual(result["failed_addresses"], [
            "first@example.com",
            "second@example.com",
        ])
        self.assertEqual(
            result["retryable_failed_addresses"],
            ["first@example.com"],
        )

    def test_connect_timeout_is_retryable_but_read_timeout_is_ambiguous(self):
        self.configure_email()
        cases = (
            (requests.ConnectTimeout("private key"), "timeout"),
            (
                requests.ReadTimeout("private key"),
                "delivery_outcome_unavailable",
            ),
            (
                requests.ConnectionError("private key"),
                "delivery_outcome_unavailable",
            ),
        )
        for exception, expected in cases:
            with self.subTest(expected=expected), patch.object(
                email_service.requests,
                "post",
                side_effect=exception,
            ), self.assertLogs("models.email_service", level="WARNING") as logs:
                result = self.send()

                self.assertEqual(result["error"]["code"], expected)
                self.assertNotIn("private key", repr(result))
                self.assertNotIn("private key", "\n".join(logs.output))

    def test_api_key_is_never_returned_or_logged(self):
        self.configure_email()
        response = self.api_response(
            400,
            response_text="test-brevo-api-key recipient@example.com",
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

        status = email_service.get_email_status(1)
        config_repr = repr(email_service.get_email_configuration(1))
        self.assertTrue(status["api_key_configured"])
        self.assertNotIn("test-brevo-api-key", repr(status))
        self.assertNotIn("test-brevo-api-key", config_repr)
        self.assertNotIn("test-brevo-api-key", repr(result))
        self.assertNotIn("test-brevo-api-key", "\n".join(logs.output))
        self.assertNotIn(response.text, repr(result))

    def test_employee_email_is_never_used_as_a_fallback(self):
        self.configure_email()

        with patch.object(email_service.requests, "post") as post:
            result = self.send({
                "employee_email": "employee@example.com",
                "status": "active",
                "email_enabled": True,
                "company_id": 1,
            })

        self.assertEqual(result["error"]["code"], "recipient_email_missing")
        post.assert_not_called()

    def test_test_email_uses_company_id_and_explicit_address(self):
        self.configure_email()

        with patch.object(
            email_service.requests,
            "post",
            return_value=self.api_response(201),
        ) as post:
            result = email_service.send_email_test_message(
                "test@example.com",
                3,
            )

        self.assertTrue(result["success"])
        self.assertEqual(
            post.call_args.kwargs["json"]["to"],
            [{"email": "test@example.com"}],
        )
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

    def test_template_omits_employee_details(self):
        plain_text, html_body = email_service.format_email_reminder(
            {
                "company_name": "Acme",
                "employee_name": "Must not appear",
                "employee_email": "private@example.com",
            },
            "Expiry reminder",
            template_body=(
                "Company: {{company_name}}\n"
                "Employee: {{employee_name}} {{employee_email}}"
            ),
        )

        self.assertIn("Company: Acme", plain_text)
        self.assertNotIn("Must not appear", plain_text + html_body)
        self.assertNotIn("private@example.com", plain_text + html_body)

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
                self.assertNotIn(
                    "{reminder_interval}",
                    plain_text + html_body,
                )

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
