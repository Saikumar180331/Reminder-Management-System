import os
import smtplib
import socket
import ssl
import unittest
from datetime import date
from email.message import EmailMessage
from unittest.mock import MagicMock, patch

from models import email_service


class EmailServiceTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(
            os.environ,
            {
                "EMAIL_ENABLED": "false",
                "COMPANY_1_ID": "101",
                "COMPANY_1_SMTP_HOST": "",
                "COMPANY_1_SMTP_PORT": "",
                "COMPANY_1_SMTP_USERNAME": "",
                "COMPANY_1_SMTP_PASSWORD": "",
                "COMPANY_1_SMTP_SECURITY": "",
                "COMPANY_1_EMAIL_FROM_ADDRESS": "",
                "COMPANY_2_ID": "202",
                "COMPANY_2_SMTP_HOST": "",
                "COMPANY_2_SMTP_PORT": "",
                "COMPANY_2_SMTP_USERNAME": "",
                "COMPANY_2_SMTP_PASSWORD": "",
                "COMPANY_2_SMTP_SECURITY": "",
                "COMPANY_2_EMAIL_FROM_ADDRESS": "",
                "EMAIL_FROM_NAME": "",
                "SMTP_TIMEOUT": "",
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
            "company_id": 101,
            **overrides,
        }

    @staticmethod
    def configure_email(company_id=101, **overrides):
        prefix = {101: "COMPANY_1", 202: "COMPANY_2"}.get(company_id)
        if prefix is None:
            raise ValueError("Tests must use a configured company ID.")
        settings = {
            "EMAIL_ENABLED": "true",
            f"{prefix}_SMTP_HOST": (
                f"{prefix.lower().replace('_', '')}.smtp.example.com"
            ),
            f"{prefix}_SMTP_PORT": "587",
            f"{prefix}_SMTP_USERNAME": f"{prefix.lower()}-user",
            f"{prefix}_SMTP_PASSWORD": f"{prefix.lower()}-test-password",
            f"{prefix}_SMTP_SECURITY": "starttls",
            f"{prefix}_EMAIL_FROM_ADDRESS": (
                f"sender-{company_id}@example.com"
            ),
            "EMAIL_FROM_NAME": "Reminder Management System",
            "SMTP_TIMEOUT": "12",
        }
        settings.update(overrides)
        os.environ.update(settings)

    def send(self, recipient=None, *, html_body=None):
        return email_service.send_email_message(
            recipient or self.recipient(),
            "Reminder",
            "Plain reminder text",
            html_body,
        )

    @staticmethod
    def ready_server(server):
        server.has_extn.return_value = True
        server.send_message.return_value = {}
        return server

    def test_email_is_disabled_by_default(self):
        with patch.object(email_service.smtplib, "SMTP") as smtp:
            result = self.send()

        self.assertFalse(result["success"])
        self.assertEqual(result["error"]["code"], "email_disabled")
        self.assertFalse(email_service.get_email_status(101)["enabled"])
        self.assertFalse(email_service.is_email_delivery_configured(101))
        smtp.assert_not_called()

    def test_missing_smtp_configuration_is_reported_without_connecting(self):
        self.configure_email(COMPANY_1_SMTP_PASSWORD="")

        with patch.object(email_service.smtplib, "SMTP") as smtp:
            result = self.send()

        self.assertEqual(result["error"]["code"], "configuration_error")
        self.assertIn("COMPANY_1_SMTP_PASSWORD", result["error"]["detail"])
        smtp.assert_not_called()

    def test_invalid_smtp_port_security_and_sender_are_rejected(self):
        cases = (
            ({"COMPANY_1_SMTP_HOST": "smtp invalid"}, "COMPANY_1_SMTP_HOST"),
            (
                {"COMPANY_1_SMTP_HOST": "999.999.999.999"},
                "COMPANY_1_SMTP_HOST",
            ),
            ({"COMPANY_1_SMTP_PORT": "70000"}, "COMPANY_1_SMTP_PORT"),
            ({"COMPANY_1_SMTP_SECURITY": "plain"}, "COMPANY_1_SMTP_SECURITY"),
            ({"COMPANY_1_SMTP_SECURITY": "ssl"}, "COMPANY_1_SMTP_SECURITY"),
            (
                {"COMPANY_1_EMAIL_FROM_ADDRESS": "not-an-email"},
                "COMPANY_1_EMAIL_FROM_ADDRESS",
            ),
        )
        for overrides, expected in cases:
            with self.subTest(setting=expected):
                self.configure_email(**overrides)
                self.configure_email(company_id=202)
                with patch.object(email_service.smtplib, "SMTP") as smtp:
                    result = self.send()
                self.assertEqual(result["error"]["code"], "configuration_error")
                self.assertIn(expected, result["error"]["detail"])
                self.assertFalse(email_service.is_email_delivery_configured(101))
                smtp.assert_not_called()

    def test_smtp_host_accepts_ipv4_and_ipv6_addresses(self):
        for host in ("192.0.2.10", "2001:db8::10"):
            with self.subTest(host=host):
                self.configure_email(COMPANY_1_SMTP_HOST=host)
                server = self.ready_server(MagicMock())
                with patch.object(
                    email_service.smtplib,
                    "SMTP",
                    return_value=server,
                ) as smtp:
                    result = self.send()

                self.assertTrue(result["success"])
                smtp.assert_called_once_with(host, 587, timeout=12)

    def test_invalid_smtp_credentials_are_rejected_without_exposure(self):
        cases = (
            (
                {"COMPANY_1_SMTP_USERNAME": " "},
                "COMPANY_1_SMTP_USERNAME",
            ),
            (
                {"COMPANY_1_SMTP_USERNAME": "user\nname"},
                "COMPANY_1_SMTP_USERNAME",
            ),
            (
                {"COMPANY_1_SMTP_PASSWORD": "  "},
                "COMPANY_1_SMTP_PASSWORD",
            ),
            (
                {"COMPANY_1_SMTP_PASSWORD": "private\npassword"},
                "COMPANY_1_SMTP_PASSWORD",
            ),
        )
        for overrides, expected in cases:
            with self.subTest(setting=expected, value=overrides):
                self.configure_email(**overrides)
                with patch.object(email_service.smtplib, "SMTP") as smtp:
                    result = self.send()
                self.assertEqual(
                    result["error"]["code"],
                    "configuration_error",
                )
                self.assertIn(expected, result["error"]["detail"])
                self.assertNotIn("private", repr(result))
                smtp.assert_not_called()

    def test_invalid_smtp_timeout_is_rejected_without_connecting(self):
        for timeout in ("0", "301", "999999999999999999999999999999999"):
            with self.subTest(timeout=timeout):
                self.configure_email(SMTP_TIMEOUT=timeout)
                with patch.object(email_service.smtplib, "SMTP") as smtp:
                    result = self.send()
                self.assertEqual(
                    result["error"]["code"],
                    "configuration_error",
                )
                self.assertIn("SMTP_TIMEOUT", result["error"]["detail"])
                smtp.assert_not_called()

    def test_company_ids_map_to_distinct_smtp_configurations(self):
        cases = (
            (101, "COMPANY_1", "company1.smtp.example.com"),
            (202, "COMPANY_2", "company2.smtp.example.com"),
        )
        for company_id, prefix, host in cases:
            with self.subTest(company_id=company_id):
                self.configure_email(company_id=company_id)
                server = self.ready_server(MagicMock())
                with patch.object(
                    email_service.smtplib,
                    "SMTP",
                    return_value=server,
                ) as smtp:
                    result = self.send(self.recipient(company_id=company_id))

                self.assertTrue(result["success"])
                smtp.assert_called_once_with(host, 587, timeout=12)
                server.login.assert_called_once_with(
                    f"{prefix.lower()}-user",
                    f"{prefix.lower()}-test-password",
                )
                self.assertEqual(
                    server.send_message.call_args.args[0]["From"],
                    f"Reminder Management System <sender-{company_id}@example.com>",
                )

    def test_missing_company_one_smtp_never_falls_back_to_company_two(self):
        self.configure_email(company_id=202)

        with patch.object(email_service.smtplib, "SMTP") as smtp:
            result = self.send(self.recipient(company_id=101))

        self.assertEqual(result["error"]["code"], "configuration_error")
        self.assertIn("COMPANY_1_SMTP_HOST", result["error"]["detail"])
        smtp.assert_not_called()

    def test_missing_company_two_smtp_never_falls_back_to_company_one(self):
        self.configure_email(company_id=101)

        with patch.object(email_service.smtplib, "SMTP") as smtp:
            result = self.send(self.recipient(company_id=202))

        self.assertEqual(result["error"]["code"], "configuration_error")
        self.assertIn("COMPANY_2_SMTP_HOST", result["error"]["detail"])
        smtp.assert_not_called()

    def test_invalid_company_two_settings_do_not_use_company_one(self):
        self.configure_email(
            company_id=101,
        )
        self.configure_email(
            company_id=202,
            COMPANY_2_SMTP_SECURITY="ssl",
        )

        with patch.object(email_service.smtplib, "SMTP") as smtp:
            result = self.send(self.recipient(company_id=202))

        self.assertEqual(result["error"]["code"], "configuration_error")
        self.assertIn("COMPANY_2_SMTP_SECURITY", result["error"]["detail"])
        smtp.assert_not_called()

    def test_unmapped_third_company_is_rejected_without_fallback(self):
        self.configure_email()

        with patch.object(email_service.smtplib, "SMTP") as smtp:
            result = self.send(self.recipient(company_id=303))

        self.assertEqual(result["error"]["code"], "configuration_error")
        self.assertNotIn("SMTP_PASSWORD", result["error"]["detail"])
        smtp.assert_not_called()

    def test_duplicate_company_id_mappings_are_rejected(self):
        self.configure_email()
        os.environ["COMPANY_2_ID"] = "101"

        with patch.object(email_service.smtplib, "SMTP") as smtp:
            result = self.send(self.recipient(company_id=101))

        self.assertEqual(result["error"]["code"], "configuration_error")
        self.assertIn("must be different", result["error"]["detail"])
        smtp.assert_not_called()

    def test_expected_smtp_slot_mismatch_blocks_connection(self):
        self.configure_email()

        with patch.object(email_service.smtplib, "SMTP") as smtp:
            result = self.send(
                self.recipient(smtp_config_prefix="COMPANY_2")
            )

        self.assertEqual(result["error"]["code"], "configuration_error")
        smtp.assert_not_called()

    def test_invalid_boolean_configuration_is_rejected(self):
        self.configure_email(EMAIL_ENABLED="sometimes")

        result = self.send()

        self.assertEqual(result["error"]["code"], "configuration_error")
        self.assertIn("EMAIL_ENABLED", result["error"]["detail"])

    def test_selected_addresses_are_sent_separately_over_starttls(self):
        self.configure_email()
        server = self.ready_server(MagicMock())
        with patch.object(
            email_service.smtplib,
            "SMTP",
            return_value=server,
        ) as smtp, patch.object(email_service.ssl, "create_default_context") as context:
            result = self.send(
                self.recipient(
                    email_addresses=[
                        "one@example.com",
                        "two@example.com",
                        "ONE@example.com",
                    ]
                ),
                html_body="<p>HTML reminder</p>",
            )

        self.assertTrue(result["success"])
        self.assertIsNone(result["provider_message_id"])
        self.assertEqual(
            result["delivered_addresses"],
            ["one@example.com", "two@example.com"],
        )
        self.assertEqual(result["failed_addresses"], [])
        smtp.assert_called_once_with(
            "company1.smtp.example.com",
            587,
            timeout=12,
        )
        server.starttls.assert_called_once_with(context=context.return_value)
        self.assertEqual(server.send_message.call_count, 2)
        first_message, second_message = [
            call.args[0] for call in server.send_message.call_args_list
        ]
        self.assertIsInstance(first_message, EmailMessage)
        self.assertEqual(first_message["To"], "one@example.com")
        self.assertEqual(second_message["To"], "two@example.com")
        self.assertEqual(
            server.send_message.call_args_list[0].kwargs["to_addrs"],
            ["one@example.com"],
        )
        self.assertEqual(
            server.send_message.call_args_list[1].kwargs["to_addrs"],
            ["two@example.com"],
        )
        self.assertEqual(first_message.get_body(("plain",)).get_content().strip(),
                         "Plain reminder text")
        self.assertEqual(
            first_message.get_body(("html",)).get_content().strip(),
            "<p>HTML reminder</p>",
        )
        server.quit.assert_called_once()
        server.close.assert_called_once()

    def test_implicit_tls_uses_ssl_connection_without_starttls(self):
        self.configure_email(COMPANY_1_SMTP_SECURITY="implicit_tls")
        server = self.ready_server(MagicMock())
        with patch.object(
            email_service.smtplib,
            "SMTP_SSL",
            return_value=server,
        ) as smtp_ssl, patch.object(email_service.ssl, "create_default_context") as context:
            result = self.send()

        self.assertTrue(result["success"])
        smtp_ssl.assert_called_once_with(
            "company1.smtp.example.com",
            587,
            timeout=12,
            context=context.return_value,
        )
        server.starttls.assert_not_called()
        server.login.assert_called_once_with(
            "company_1-user",
            "company_1-test-password",
        )

    def test_starttls_refuses_insecure_server_without_authentication(self):
        self.configure_email()
        server = self.ready_server(MagicMock())
        server.has_extn.return_value = False

        with patch.object(
            email_service.smtplib,
            "SMTP",
            return_value=server,
        ):
            result = self.send()

        self.assertEqual(result["error"]["code"], "tls_error")
        server.starttls.assert_not_called()
        server.login.assert_not_called()
        server.send_message.assert_not_called()

    def test_missing_or_invalid_selected_addresses_are_rejected_without_fallback(self):
        self.configure_email()
        for recipient in (
            {"email": "legacy@example.com", "status": "active", "email_enabled": True},
            self.recipient(email_addresses=[]),
            self.recipient(email_addresses=["not-an-email"]),
        ):
            with self.subTest(recipient=recipient), patch.object(
                email_service.smtplib,
                "SMTP",
            ) as smtp:
                result = self.send(recipient)
                self.assertIn(
                    result["error"]["code"],
                    {"recipient_email_missing", "recipient_email_invalid"},
                )
                smtp.assert_not_called()

    def test_inactive_or_disabled_recipient_is_not_sent(self):
        self.configure_email()
        for recipient in (
            self.recipient(status="inactive"),
            self.recipient(email_enabled=False),
        ):
            with self.subTest(recipient=recipient), patch.object(
                email_service.smtplib,
                "SMTP",
            ) as smtp:
                result = self.send(recipient)
                self.assertIn(
                    result["error"]["code"],
                    {"recipient_inactive", "recipient_email_disabled"},
                )
                smtp.assert_not_called()

    def test_authentication_and_network_failures_are_safe(self):
        self.configure_email()
        cases = (
            (
                smtplib.SMTPAuthenticationError(535, b"private credential"),
                "provider_authentication_failed",
                "SMTP authentication failed.",
            ),
            (
                socket.timeout("private host and credentials"),
                "timeout",
                "The SMTP server connection timed out.",
            ),
            (
                ssl.SSLError("private certificate details"),
                "tls_error",
                "A secure connection to the SMTP server failed.",
            ),
        )
        for exception, expected_code, safe_detail in cases:
            with self.subTest(code=expected_code), patch.object(
                email_service.smtplib,
                "SMTP",
                side_effect=exception,
            ), self.assertLogs("models.email_service", level="WARNING") as logs:
                result = self.send()
            self.assertEqual(result["error"]["code"], expected_code)
            self.assertEqual(result["error"]["detail"], safe_detail)
            self.assertNotIn("private", repr(result) + "\n".join(logs.output))

    def test_temporary_smtp_response_is_retryable_provider_failure(self):
        self.configure_email()
        server = self.ready_server(MagicMock())
        server.send_message.side_effect = smtplib.SMTPDataError(
            451,
            b"private server response",
        )

        with patch.object(
            email_service.smtplib,
            "SMTP",
            return_value=server,
        ):
            result = self.send()

        self.assertEqual(result["error"]["code"], "provider_unavailable")
        self.assertEqual(result["delivered_addresses"], [])
        self.assertEqual(result["failed_addresses"], ["recipient@example.com"])
        self.assertNotIn("private", repr(result))

    def test_partial_smtp_acceptance_reports_only_unaccepted_addresses(self):
        self.configure_email()
        server = self.ready_server(MagicMock())
        server.send_message.side_effect = [
            {},
            smtplib.SMTPDataError(451, b"private server response"),
        ]

        with patch.object(
            email_service.smtplib,
            "SMTP",
            return_value=server,
        ):
            result = self.send(self.recipient(email_addresses=[
                "first@example.com",
                "second@example.com",
            ]))

        self.assertFalse(result["success"])
        self.assertEqual(result["error"]["code"], "provider_unavailable")
        self.assertEqual(result["delivered_addresses"], ["first@example.com"])
        self.assertEqual(result["failed_addresses"], ["second@example.com"])
        self.assertNotIn("private", repr(result))

    def test_permanent_recipient_refusal_is_safe(self):
        self.configure_email()
        server = self.ready_server(MagicMock())
        server.send_message.side_effect = smtplib.SMTPRecipientsRefused({
            "recipient@example.com": (550, b"private server response"),
        })

        with patch.object(
            email_service.smtplib,
            "SMTP",
            return_value=server,
        ):
            result = self.send()

        self.assertEqual(result["error"]["code"], "recipient_rejected")
        self.assertEqual(result["delivered_addresses"], [])
        self.assertEqual(result["failed_addresses"], ["recipient@example.com"])
        self.assertNotIn("private", repr(result))

    def test_refused_recipient_does_not_stop_later_addresses(self):
        self.configure_email()
        server = self.ready_server(MagicMock())
        server.send_message.side_effect = [
            smtplib.SMTPRecipientsRefused({
                "first@example.com": (550, b"private server response"),
            }),
            {},
        ]

        with patch.object(
            email_service.smtplib,
            "SMTP",
            return_value=server,
        ):
            result = self.send(self.recipient(email_addresses=[
                "first@example.com",
                "second@example.com",
            ]))

        self.assertFalse(result["success"])
        self.assertEqual(result["delivered_addresses"], ["second@example.com"])
        self.assertEqual(result["failed_addresses"], ["first@example.com"])
        self.assertEqual(server.send_message.call_count, 2)

    def test_quit_failure_does_not_hide_delivery_result_or_skip_close(self):
        self.configure_email()
        server = self.ready_server(MagicMock())
        server.quit.side_effect = smtplib.SMTPServerDisconnected(
            "private server response"
        )
        server.close.side_effect = OSError("private socket details")

        with patch.object(
            email_service.smtplib,
            "SMTP",
            return_value=server,
        ), self.assertLogs("models.email_service", level="DEBUG") as logs:
            result = self.send()

        self.assertTrue(result["success"])
        self.assertNotIn("private", "\n".join(logs.output))
        server.close.assert_called_once()

    def test_employee_email_is_never_used_as_a_fallback(self):
        self.configure_email()
        with patch.object(email_service.smtplib, "SMTP") as smtp:
            result = self.send({
                "employee_email": "employee@example.com",
                "status": "active",
                "email_enabled": True,
            })

        self.assertEqual(result["error"]["code"], "recipient_email_missing")
        smtp.assert_not_called()

    def test_configuration_status_does_not_expose_smtp_password(self):
        self.configure_email()

        status = email_service.get_email_status(101)
        configuration_repr = repr(email_service.get_email_configuration(101))

        self.assertTrue(email_service.is_email_delivery_configured(101))
        self.assertTrue(status["smtp_password_configured"])
        self.assertNotIn("company_1-test-password", repr(status))
        self.assertNotIn("company_1-test-password", configuration_repr)

    def test_test_email_uses_selected_address_shape(self):
        self.configure_email()
        server = self.ready_server(MagicMock())
        with patch.object(
            email_service.smtplib,
            "SMTP",
            return_value=server,
        ):
            result = email_service.send_email_test_message(
                "test@example.com",
                101,
            )

        self.assertTrue(result["success"])
        message = server.send_message.call_args.args[0]
        self.assertEqual(message["To"], "test@example.com")
        self.assertEqual(
            message["Subject"],
            "Reminder Management System - Email Test",
        )
        self.assertIn(
            "one-time test email",
            message.get_body(("plain",)).get_content(),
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
