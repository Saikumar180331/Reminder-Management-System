import os
import smtplib
import ssl
import unittest
from datetime import date
from unittest.mock import MagicMock, patch

from models import email_service


class EmailServiceTests(unittest.TestCase):
    def setUp(self):
        environment = patch.dict(
            os.environ,
            {
                "EMAIL_ENABLED": "false",
                "MAIL_SERVER": "",
                "MAIL_PORT": "587",
                "MAIL_USE_TLS": "true",
                "MAIL_USERNAME": "",
                "MAIL_PASSWORD": "",
                "MAIL_DEFAULT_SENDER": "",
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
            "MAIL_SERVER": "smtp.gmail.com",
            "MAIL_PORT": "587",
            "MAIL_USE_TLS": "true",
            "MAIL_USERNAME": "sender@example.com",
            "MAIL_PASSWORD": "test-app-password",
            "MAIL_DEFAULT_SENDER": "sender@example.com",
        }
        settings.update(overrides)
        os.environ.update(settings)

    @staticmethod
    def smtp_mock():
        smtp = MagicMock()
        smtp.__enter__.return_value = smtp
        smtp.send_message.return_value = {}
        return smtp

    def test_email_is_disabled_by_default(self):
        result = email_service.send_email_message(
            self.recipient(),
            "Reminder",
            "Text body",
        )

        self.assertFalse(result["success"])
        self.assertEqual(result["error"]["code"], "email_disabled")
        self.assertEqual(result["channel"], "email")
        self.assertFalse(email_service.get_email_status()["enabled"])
        self.assertFalse(email_service.is_email_delivery_configured())

    def test_missing_smtp_configuration_returns_safe_error(self):
        self.configure_email(
            MAIL_USERNAME="",
            MAIL_PASSWORD="",
            MAIL_DEFAULT_SENDER="",
        )

        result = email_service.send_email_message(
            self.recipient(),
            "Reminder",
            "Text body",
        )

        self.assertEqual(result["error"]["code"], "configuration_error")
        self.assertIn("MAIL_USERNAME", result["error"]["detail"])
        self.assertNotIn("test-app-password", repr(result))

    def test_invalid_smtp_port_is_rejected(self):
        self.configure_email(MAIL_PORT="65536")

        result = email_service.send_email_message(
            self.recipient(),
            "Reminder",
            "Text body",
        )

        self.assertEqual(result["error"]["code"], "configuration_error")
        self.assertIn("MAIL_PORT", result["error"]["detail"])

    def test_invalid_boolean_configuration_is_rejected(self):
        self.configure_email(MAIL_USE_TLS="sometimes")

        result = email_service.send_email_message(
            self.recipient(),
            "Reminder",
            "Text body",
        )

        self.assertEqual(result["error"]["code"], "configuration_error")
        self.assertIn("MAIL_USE_TLS", result["error"]["detail"])

    def test_missing_recipient_email_is_rejected(self):
        self.configure_email()

        result = email_service.send_email_message(
            self.recipient(email=None),
            "Reminder",
            "Text body",
        )

        self.assertEqual(result["error"]["code"], "recipient_email_missing")

    def test_invalid_recipient_email_is_rejected(self):
        self.configure_email()

        result = email_service.send_email_message(
            self.recipient(email="not-an-email"),
            "Reminder",
            "Text body",
        )

        self.assertEqual(result["error"]["code"], "recipient_email_invalid")

    def test_inactive_recipient_is_rejected(self):
        self.configure_email()

        result = email_service.send_email_message(
            self.recipient(status="inactive"),
            "Reminder",
            "Text body",
        )

        self.assertEqual(result["error"]["code"], "recipient_inactive")

    def test_recipient_with_email_disabled_is_rejected(self):
        self.configure_email()

        result = email_service.send_email_message(
            self.recipient(email_enabled=False),
            "Reminder",
            "Text body",
        )

        self.assertEqual(result["error"]["code"], "recipient_email_disabled")

    def test_successful_submission_uses_verified_starttls_and_sender(self):
        self.configure_email()
        smtp = self.smtp_mock()

        with patch.object(email_service.smtplib, "SMTP", return_value=smtp) as factory:
            result = email_service.send_email_message(
                self.recipient(),
                "Reminder",
                "Plain reminder text",
            )

        self.assertEqual(
            result,
            {
                "success": True,
                "error": None,
                "provider_message_id": None,
                "channel": "email",
            },
        )
        factory.assert_called_once_with(
            "smtp.gmail.com",
            587,
            timeout=email_service.SMTP_TIMEOUT_SECONDS,
        )
        smtp.starttls.assert_called_once()
        context = smtp.starttls.call_args.kwargs["context"]
        self.assertTrue(context.check_hostname)
        self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
        smtp.login.assert_called_once_with(
            "sender@example.com",
            "test-app-password",
        )
        message = smtp.send_message.call_args.args[0]
        self.assertEqual(message["From"], "sender@example.com")
        self.assertEqual(message["To"], "recipient@example.com")
        self.assertEqual(message["Subject"], "Reminder")
        self.assertFalse(message.is_multipart())
        self.assertIn("Plain reminder text", message.get_content())

    def test_html_message_includes_plain_text_and_html_alternatives(self):
        self.configure_email()
        smtp = self.smtp_mock()

        with patch.object(email_service.smtplib, "SMTP", return_value=smtp):
            result = email_service.send_email_message(
                self.recipient(),
                "Reminder",
                "Plain reminder text",
                "<p>HTML reminder</p>",
            )

        self.assertTrue(result["success"])
        message = smtp.send_message.call_args.args[0]
        self.assertTrue(message.is_multipart())
        self.assertIn(
            "Plain reminder text",
            message.get_body(preferencelist=("plain",)).get_content(),
        )
        self.assertIn(
            "HTML reminder",
            message.get_body(preferencelist=("html",)).get_content(),
        )

    def test_smtp_authentication_failure_does_not_expose_credentials(self):
        self.configure_email()
        smtp = self.smtp_mock()
        smtp.login.side_effect = smtplib.SMTPAuthenticationError(
            535,
            b"authentication failed: test-app-password",
        )

        with (
            patch.object(email_service.smtplib, "SMTP", return_value=smtp),
            self.assertLogs("models.email_service", level="WARNING") as logs,
        ):
            result = email_service.send_email_message(
                self.recipient(),
                "Reminder",
                "Text body",
            )

        self.assertEqual(result["error"]["code"], "smtp_authentication_failed")
        self.assertNotIn("test-app-password", repr(result))
        self.assertNotIn("test-app-password", "\n".join(logs.output))

    def test_smtp_connection_timeout_returns_network_error(self):
        self.configure_email()

        with (
            patch.object(
                email_service.smtplib,
                "SMTP",
                side_effect=TimeoutError(
                    "connection timed out for sender@example.com, "
                    "recipient@example.com: test-app-password; Text body",
                ),
            ),
            self.assertLogs("models.email_service", level="WARNING") as logs,
        ):
            result = email_service.send_email_message(
                self.recipient(),
                "Reminder",
                "Text body",
            )

        self.assertEqual(
            result["error"],
            {
                "code": "network_error",
                "detail": "Unable to reach the SMTP server.",
            },
        )
        self.assertNotIn("connection timed out", repr(result))
        logged = "\n".join(logs.output)
        self.assertIn("TimeoutError", logged)
        self.assertIn("Connection timed out.", logged)
        self.assertNotIn("sender@example.com", logged)
        self.assertNotIn("recipient@example.com", logged)
        self.assertNotIn("test-app-password", logged)
        self.assertNotIn("Text body", logged)

    def test_smtp_rejection_returns_safe_error(self):
        self.configure_email()
        smtp = self.smtp_mock()
        smtp.send_message.side_effect = smtplib.SMTPRecipientsRefused({
            "recipient@example.com": (550, b"test-app-password rejected"),
        })

        with patch.object(email_service.smtplib, "SMTP", return_value=smtp):
            result = email_service.send_email_message(
                self.recipient(),
                "Reminder",
                "Text body",
            )

        self.assertEqual(result["error"]["code"], "smtp_rejected")
        self.assertNotIn("test-app-password", repr(result))

    def test_temporary_smtp_rejection_has_retryable_error_code(self):
        self.configure_email()
        smtp = self.smtp_mock()
        smtp.send_message.side_effect = smtplib.SMTPRecipientsRefused({
            "recipient@example.com": (450, b"temporary failure"),
        })

        with patch.object(email_service.smtplib, "SMTP", return_value=smtp):
            result = email_service.send_email_message(
                self.recipient(),
                "Reminder",
                "Text body",
            )

        self.assertEqual(
            result["error"]["code"],
            "smtp_temporary_rejection",
        )
        self.assertNotIn("temporary failure", repr(result))

    def test_employee_email_is_never_used_as_a_fallback(self):
        self.configure_email()

        with patch.object(email_service.smtplib, "SMTP") as smtp_factory:
            result = email_service.send_email_message(
                {
                    "employee_email": "employee@example.com",
                    "status": "active",
                    "email_enabled": True,
                },
                "Reminder",
                "Text body",
            )

        self.assertEqual(result["error"]["code"], "recipient_email_missing")
        smtp_factory.assert_not_called()

    def test_email_configuration_status_never_contains_credentials(self):
        self.configure_email()

        status = email_service.get_email_status()
        configuration_repr = repr(email_service.get_email_configuration())

        self.assertTrue(email_service.is_email_delivery_configured())
        self.assertTrue(status["smtp_server_configured"])
        self.assertTrue(status["smtp_username_configured"])
        self.assertTrue(status["smtp_password_configured"])
        self.assertTrue(status["default_sender_configured"])
        self.assertNotIn("test-app-password", repr(status))
        self.assertNotIn("test-app-password", configuration_repr)

    def test_test_email_is_not_sent_when_email_is_disabled(self):
        with patch.object(email_service.smtplib, "SMTP") as smtp_factory:
            result = email_service.send_email_test_message(
                "recipient@example.com"
            )

        self.assertEqual(result["error"]["code"], "email_disabled")
        smtp_factory.assert_not_called()

    def test_test_email_uses_required_subject_when_enabled(self):
        self.configure_email()
        smtp = self.smtp_mock()

        with patch.object(email_service.smtplib, "SMTP", return_value=smtp):
            result = email_service.send_email_test_message(
                "recipient@example.com"
            )

        self.assertTrue(result["success"])
        message = smtp.send_message.call_args.args[0]
        self.assertEqual(
            message["Subject"],
            "Reminder Management System - Email Test",
        )
        self.assertIn(
            "one-time test email",
            message.get_body(preferencelist=("plain",)).get_content(),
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


if __name__ == "__main__":
    unittest.main()
