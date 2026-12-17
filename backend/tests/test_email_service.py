import os
import smtplib
import socket
import unittest
from datetime import date
from unittest.mock import MagicMock, patch

from models import email_service


class EmailServiceTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(
            os.environ,
            {
                "EMAIL_ENABLED": "false",
                "EMAIL_FROM_NAME": "",
                "SMTP_TIMEOUT": "",
                "COMPANY_1_SMTP_HOST": "",
                "COMPANY_1_SMTP_PORT": "",
                "COMPANY_1_SMTP_SECURITY": "",
                "COMPANY_1_SMTP_USERNAME": "",
                "COMPANY_1_SMTP_PASSWORD": "",
                "COMPANY_1_EMAIL_FROM_ADDRESS": "",
                "COMPANY_2_SMTP_HOST": "",
                "COMPANY_2_SMTP_PORT": "",
                "COMPANY_2_SMTP_SECURITY": "",
                "COMPANY_2_SMTP_USERNAME": "",
                "COMPANY_2_SMTP_PASSWORD": "",
                "COMPANY_2_EMAIL_FROM_ADDRESS": "",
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

    def configure_email(self, company_id=1, security="STARTTLS", **overrides):
        prefix = f"COMPANY_{company_id}"
        settings = {
            "EMAIL_ENABLED": "true",
            "EMAIL_FROM_NAME": "Reminder Management System",
            "SMTP_TIMEOUT": "20",
            f"{prefix}_SMTP_HOST": f"smtp{company_id}.example.com",
            f"{prefix}_SMTP_PORT": "587" if security.upper() == "STARTTLS" else "465",
            f"{prefix}_SMTP_SECURITY": security,
            f"{prefix}_SMTP_USERNAME": f"user-{company_id}",
            f"{prefix}_SMTP_PASSWORD": f"password-{company_id}",
            f"{prefix}_EMAIL_FROM_ADDRESS": f"reminders{company_id}@example.com",
        }
        settings.update(overrides)
        os.environ.update(settings)

    def smtp_server(self, refused=None, send_error=None):
        server = MagicMock()
        server.has_extn.return_value = True
        server.sendmail.side_effect = send_error
        if refused is not None:
            server.sendmail.return_value = refused
        elif send_error is None:
            server.sendmail.return_value = {}
        return server

    def send(self, recipient=None, *, html_body=None):
        return email_service.send_email_message(
            recipient or self.recipient(),
            "Reminder",
            "Plain reminder text",
            html_body,
        )

    def test_email_is_disabled_by_default(self):
        with patch.object(email_service.smtplib, "SMTP") as smtp:
            result = self.send()
        self.assertFalse(result["success"])
        self.assertEqual(result["error"]["code"], "email_disabled")
        smtp.assert_not_called()

    def test_company_1_and_company_2_use_only_their_own_configuration(self):
        for company_id in (1, 2):
            with self.subTest(company_id=company_id):
                self.configure_email(1)
                self.configure_email(2)
                server = self.smtp_server()
                with patch.object(
                    email_service.smtplib,
                    "SMTP",
                    return_value=server,
                ) as smtp:
                    result = self.send(self.recipient(company_id=company_id))

                self.assertTrue(result["success"])
                smtp.assert_called_once()
                host = smtp.call_args.args[0]
                self.assertEqual(host, f"smtp{company_id}.example.com")
                server.login.assert_called_once_with(
                    f"user-{company_id}",
                    f"password-{company_id}",
                )

    def test_company_credentials_never_cross_between_companies(self):
        self.configure_email(1)
        self.configure_email(2)
        server = self.smtp_server()
        with patch.object(email_service.smtplib, "SMTP", return_value=server):
            email_service.send_email_message(
                self.recipient(company_id=1),
                "Reminder",
                "Body",
            )
        server.login.assert_called_once_with("user-1", "password-1")
        self.assertIn("reminders1@example.com", server.sendmail.call_args.args[0])

    def test_unsupported_company_ids_fail_closed(self):
        self.configure_email(1)
        for company_id in (0, 3, True, None):
            with self.subTest(company_id=company_id):
                with patch.object(email_service.smtplib, "SMTP") as smtp:
                    result = self.send(self.recipient(company_id=company_id))
                self.assertFalse(result["success"])
                self.assertEqual(result["error"]["code"], "configuration_error")
                smtp.assert_not_called()

    def test_missing_and_invalid_company_configuration_fail_closed(self):
        cases = (
            ("COMPANY_1_SMTP_HOST", ""),
            ("COMPANY_1_SMTP_PORT", "not-a-port"),
            ("COMPANY_1_SMTP_SECURITY", "invalid"),
            ("COMPANY_1_SMTP_USERNAME", ""),
            ("COMPANY_1_SMTP_PASSWORD", ""),
            ("COMPANY_1_EMAIL_FROM_ADDRESS", "not-an-email"),
        )
        for name, value in cases:
            with self.subTest(name=name):
                self.configure_email(1)
                os.environ[name] = value
                with patch.object(email_service.smtplib, "SMTP") as smtp:
                    result = self.send()
                self.assertEqual(result["error"]["code"], "configuration_error")
                smtp.assert_not_called()

    def test_starttls_uses_starttls_before_login(self):
        self.configure_email(1, "STARTTLS")
        server = self.smtp_server()
        with patch.object(email_service.smtplib, "SMTP", return_value=server):
            result = self.send()
        self.assertTrue(result["success"])
        server.starttls.assert_called_once()
        server.login.assert_called_once()

    def test_ssl_tls_uses_smtp_ssl(self):
        self.configure_email(2, "SSL")
        server = self.smtp_server()
        with patch.object(
            email_service.smtplib,
            "SMTP_SSL",
            return_value=server,
        ) as smtp_ssl:
            result = self.send(self.recipient(company_id=2))
        self.assertTrue(result["success"])
        smtp_ssl.assert_called_once()
        server.login.assert_called_once()

    def test_smtp_authentication_failure_is_safe_and_not_retryable(self):
        self.configure_email(1)
        server = self.smtp_server()
        server.login.side_effect = smtplib.SMTPAuthenticationError(
            535,
            b"authentication failed",
        )
        with patch.object(email_service.smtplib, "SMTP", return_value=server):
            result = self.send()
        self.assertFalse(result["success"])
        self.assertEqual(
            result["error"]["code"],
            "provider_authentication_failed",
        )
        self.assertEqual(result["retryable_failed_addresses"], [])
        self.assertNotIn("password-1", repr(result))

    def test_connection_and_timeout_failures_are_retryable(self):
        self.configure_email(1)
        failures = (
            (ConnectionRefusedError("private"), "network_error"),
            (socket.timeout("private"), "timeout"),
        )
        for error, code in failures:
            with self.subTest(code=code):
                with patch.object(
                    email_service.smtplib,
                    "SMTP",
                    side_effect=error,
                ):
                    result = self.send()
                self.assertEqual(result["error"]["code"], code)
                self.assertEqual(
                    result["retryable_failed_addresses"],
                    ["recipient@example.com"],
                )
                self.assertNotIn("private", repr(result))

    def test_successful_delivery_and_multiple_recipients(self):
        self.configure_email(1)
        server = self.smtp_server()
        with patch.object(email_service.smtplib, "SMTP", return_value=server):
            result = self.send(self.recipient(email_addresses=[
                "first@example.com",
                "second@example.com",
            ]))
        self.assertTrue(result["success"])
        self.assertEqual(
            result["delivered_addresses"],
            ["first@example.com", "second@example.com"],
        )
        self.assertEqual(server.sendmail.call_count, 2)

    def test_partial_delivery_reports_only_failed_address_retryable(self):
        self.configure_email(1)
        server = self.smtp_server()
        server.sendmail.side_effect = [
            {},
            smtplib.SMTPRecipientsRefused({
                "second@example.com": (450, b"temporary"),
            }),
        ]
        with patch.object(email_service.smtplib, "SMTP", return_value=server):
            result = self.send(self.recipient(email_addresses=[
                "first@example.com",
                "second@example.com",
            ]))
        self.assertFalse(result["success"])
        self.assertEqual(result["delivered_addresses"], ["first@example.com"])
        self.assertEqual(result["failed_addresses"], ["second@example.com"])
        self.assertEqual(
            result["retryable_failed_addresses"],
            ["second@example.com"],
        )

    def test_recipient_rejection_is_not_retryable(self):
        self.configure_email(1)
        server = self.smtp_server(refused={
            "recipient@example.com": (550, b"rejected"),
        })
        with patch.object(email_service.smtplib, "SMTP", return_value=server):
            result = self.send()
        self.assertFalse(result["success"])
        self.assertEqual(result["error"]["code"], "recipient_rejected")
        self.assertEqual(result["retryable_failed_addresses"], [])

    def test_no_fallback_to_employee_or_legacy_recipient_email(self):
        self.configure_email(1)
        recipient = {
            "email": "legacy@example.com",
            "employee_email": "employee@example.com",
            "status": "active",
            "email_enabled": True,
            "company_id": 1,
        }
        with patch.object(email_service.smtplib, "SMTP") as smtp:
            result = self.send(recipient)
        self.assertEqual(result["error"]["code"], "recipient_email_missing")
        smtp.assert_not_called()

    def test_smtp_password_is_never_returned_or_logged(self):
        self.configure_email(1)
        server = self.smtp_server()
        server.login.side_effect = smtplib.SMTPAuthenticationError(
            535,
            b"password-1",
        )
        with (
            patch.object(email_service.smtplib, "SMTP", return_value=server),
            self.assertLogs("models.email_service", level="WARNING") as logs,
        ):
            result = self.send()
        self.assertNotIn("password-1", repr(result))
        self.assertNotIn("password-1", "\n".join(logs.output))

    def test_test_email_uses_explicit_address_and_company_configuration(self):
        self.configure_email(2, "SSL")
        server = self.smtp_server()
        with patch.object(email_service.smtplib, "SMTP_SSL", return_value=server):
            result = email_service.send_email_test_message(
                "test@example.com",
                2,
            )
        self.assertTrue(result["success"])
        self.assertEqual(server.sendmail.call_args.args[1], ["test@example.com"])

    def test_reminder_format_preserves_placeholders_and_required_fields(self):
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
