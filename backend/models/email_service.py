import html
import logging
import os
import re
import smtplib
import ssl
from dataclasses import dataclass, field
from datetime import date, datetime
from email.errors import HeaderParseError
from email.headerregistry import Address
from email.message import EmailMessage


logger = logging.getLogger(__name__)
SMTP_TIMEOUT_SECONDS = 10
DEFAULT_MAIL_SERVER = "smtp.gmail.com"
DEFAULT_MAIL_PORT = 587
EMAIL_TEMPLATE_PLACEHOLDER = re.compile(
    r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}"
    r"|\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}"
)


class EmailConfigurationError(Exception):
    pass


@dataclass(frozen=True)
class EmailConfiguration:
    enabled: bool
    server: str
    port: int
    use_tls: bool
    username: str
    password: str = field(repr=False)
    default_sender: str
    timeout: int = SMTP_TIMEOUT_SECONDS


def _parse_boolean(name, default):
    value = os.getenv(name)
    if value is None:
        return default

    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"", "0", "false", "no", "off"}:
        return False
    raise EmailConfigurationError(f"{name} must be a boolean value.")


def _parse_smtp_port():
    raw_port = os.getenv("MAIL_PORT", str(DEFAULT_MAIL_PORT)).strip()
    try:
        port = int(raw_port)
    except ValueError as error:
        raise EmailConfigurationError(
            "MAIL_PORT must be a valid TCP port number."
        ) from error
    if not 1 <= port <= 65535:
        raise EmailConfigurationError(
            "MAIL_PORT must be between 1 and 65535."
        )
    return port


def get_email_configuration():
    return EmailConfiguration(
        enabled=_parse_boolean("EMAIL_ENABLED", False),
        server=os.getenv("MAIL_SERVER", DEFAULT_MAIL_SERVER).strip(),
        port=_parse_smtp_port(),
        use_tls=_parse_boolean("MAIL_USE_TLS", True),
        username=os.getenv("MAIL_USERNAME", "").strip(),
        password=os.getenv("MAIL_PASSWORD", ""),
        default_sender=os.getenv("MAIL_DEFAULT_SENDER", "").strip(),
    )


def get_email_status():
    config = get_email_configuration()
    return {
        "enabled": config.enabled,
        "smtp_server_configured": bool(config.server),
        "smtp_username_configured": bool(config.username),
        "smtp_password_configured": bool(config.password.strip()),
        "default_sender_configured": bool(config.default_sender),
    }


def is_email_delivery_configured():
    config = get_email_configuration()
    return bool(
        config.enabled
        and config.use_tls
        and config.server
        and config.username
        and config.password.strip()
        and config.default_sender
    )


def _validate_email_address(value):
    if not isinstance(value, str) or not value:
        return False
    try:
        address = Address(addr_spec=value)
    except (HeaderParseError, ValueError):
        return False
    return address.addr_spec == value


def is_valid_email_address(value):
    return _validate_email_address(value)


def _validate_delivery_configuration(config):
    required_settings = {
        "MAIL_SERVER": config.server,
        "MAIL_USERNAME": config.username,
        "MAIL_PASSWORD": config.password.strip(),
        "MAIL_DEFAULT_SENDER": config.default_sender,
    }
    missing = [
        name for name, value in required_settings.items()
        if not value
    ]
    if missing:
        raise EmailConfigurationError(
            "Missing required email setting(s): " + ", ".join(missing) + "."
        )
    if not config.use_tls:
        raise EmailConfigurationError(
            "MAIL_USE_TLS must be enabled for secure SMTP delivery."
        )
    if not _validate_email_address(config.default_sender):
        raise EmailConfigurationError(
            "MAIL_DEFAULT_SENDER must be a valid email address."
        )


def _failure(code, detail):
    return {
        "success": False,
        "error": {"code": code, "detail": detail},
        "provider_message_id": None,
        "channel": "email",
    }


def _format_expiry_date(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.strftime("%m/%d/%Y")
    if isinstance(value, date):
        return value.strftime("%m/%d/%Y")
    if isinstance(value, str):
        try:
            if len(value) == 10:
                parsed_date = date.fromisoformat(value)
                if parsed_date.isoformat() != value:
                    return None
                return parsed_date.strftime("%m/%d/%Y")
            parsed_datetime = datetime.fromisoformat(
                value.replace("Z", "+00:00")
            )
        except ValueError:
            return None
        return parsed_datetime.strftime("%m/%d/%Y")
    return None


def render_email_template(template, item, *, subject, reminder_name):
    expiry_date = _format_expiry_date(item.get("expiry_date")) or ""
    values = {
        "company_name": item.get("company_name") or "",
        "subject": subject or "",
        "item_name": item.get("item_name") or "",
        "expiry_date": expiry_date,
        "reminder_name": reminder_name or "",
        "rule_name": reminder_name or "",
        "employee_name": "",
        "employee_email": "",
    }

    def replace_placeholder(match):
        key = match.group(1) or match.group(2)
        if key not in values:
            return match.group(0)
        value = values[key]
        return "" if value is None else str(value)

    return EMAIL_TEMPLATE_PLACEHOLDER.sub(replace_placeholder, template or "")


def format_email_reminder(
    item,
    subject,
    *,
    template_body=None,
    reminder_name=None,
):
    if template_body:
        plain_text = render_email_template(
            template_body,
            item,
            subject=subject,
            reminder_name=reminder_name,
        )
        escaped_text = html.escape(plain_text).replace("\n", "<br>")
        html_body = (
            '<div style="font-family:Arial,sans-serif;color:#1f2937;'
            'line-height:1.5;max-width:640px;margin:0 auto">'
            f"{escaped_text}</div>"
        )
        return plain_text, html_body

    fields = (
        ("Company Name", item.get("company_name")),
        ("Subject", subject),
        ("Item", item.get("item_name")),
        ("Expiry Date", _format_expiry_date(item.get("expiry_date"))),
        ("Reminder", item.get("rule_name")),
    )
    included_fields = [
        (label, str(value).strip())
        for label, value in fields
        if value is not None and str(value).strip()
    ]

    text_lines = ["Dear Team", "", "Please review the reminder below.", ""]
    text_lines.extend(f"{label}: {value}" for label, value in included_fields)
    plain_text = "\n".join(text_lines)

    html_rows = "".join(
        "<tr>"
        f'<th style="padding:8px 12px;text-align:left;'
        f'border-bottom:1px solid #e5e7eb">{html.escape(label)}</th>'
        f'<td style="padding:8px 12px;border-bottom:1px solid #e5e7eb">'
        f"{html.escape(value)}</td>"
        "</tr>"
        for label, value in included_fields
    )
    html_body = (
        '<div style="font-family:Arial,sans-serif;color:#1f2937;'
        'line-height:1.5;max-width:640px;margin:0 auto">'
        "<p>Dear Team,</p>"
        "<p>Please review the reminder below.</p>"
        '<table style="border-collapse:collapse;width:100%">'
        f"{html_rows}</table></div>"
    )
    return plain_text, html_body


def _recipient_email(recipient):
    if not isinstance(recipient, dict):
        return None, "invalid_recipient"
    value = recipient.get("email")
    if not isinstance(value, str) or not value.strip():
        return None, "recipient_email_missing"
    address = value.strip()
    if not _validate_email_address(address):
        return None, "recipient_email_invalid"
    return address, None


def _build_message(sender, recipient, subject, text_body, html_body):
    if not isinstance(subject, str) or "\n" in subject or "\r" in subject:
        raise ValueError("subject must be a single-line string.")
    if not isinstance(text_body, str):
        raise ValueError("text_body must be a string.")
    if html_body is not None and not isinstance(html_body, str):
        raise ValueError("html_body must be a string or None.")

    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(text_body)
    if html_body is not None:
        message.add_alternative(html_body, subtype="html")
    return message


def _sanitized_network_error_message(error):
    if isinstance(error, TimeoutError):
        return "Connection timed out."
    if isinstance(error, smtplib.SMTPServerDisconnected):
        return "SMTP server disconnected."
    if isinstance(error, smtplib.SMTPConnectError):
        return "SMTP connection failed."
    if isinstance(error, OSError):
        return "Operating-system network operation failed."
    return "SMTP network operation failed."


def send_email_message(recipient, subject, text_body, html_body=None):
    try:
        config = get_email_configuration()
        if not config.enabled:
            logger.info("Blocked email because EMAIL_ENABLED is false.")
            return _failure(
                "email_disabled",
                "Email delivery is disabled by EMAIL_ENABLED.",
            )

        _validate_delivery_configuration(config)
        destination, recipient_error = _recipient_email(recipient)
        if recipient_error:
            details = {
                "invalid_recipient": "A recipient with an email address is required.",
                "recipient_email_missing": "Recipient email is required.",
                "recipient_email_invalid": "Recipient email must be valid.",
            }
            return _failure(recipient_error, details[recipient_error])
        if recipient.get("status") != "active":
            return _failure(
                "recipient_inactive",
                "Inactive recipients cannot receive email messages.",
            )
        enabled = recipient.get("email_enabled")
        if not (
            enabled is True
            or (
                isinstance(enabled, int)
                and not isinstance(enabled, bool)
                and enabled == 1
            )
        ):
            return _failure(
                "recipient_email_disabled",
                "Email is disabled for this recipient.",
            )

        message = _build_message(
            config.default_sender,
            destination,
            subject,
            text_body,
            html_body,
        )
        with smtplib.SMTP(
            config.server,
            config.port,
            timeout=config.timeout,
        ) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.ehlo()
            smtp.login(config.username, config.password)
            refused_recipients = smtp.send_message(message)
        if refused_recipients:
            logger.warning("SMTP server rejected an email recipient.")
            return _failure(
                "smtp_rejected",
                "SMTP server rejected the recipient.",
            )
        return {
            "success": True,
            "error": None,
            "provider_message_id": None,
            "channel": "email",
        }
    except EmailConfigurationError as error:
        logger.warning("Email delivery configuration is invalid.")
        return _failure("configuration_error", str(error))
    except smtplib.SMTPAuthenticationError:
        logger.warning("SMTP authentication failed.")
        return _failure(
            "smtp_authentication_failed",
            "SMTP authentication failed.",
        )
    except (
        smtplib.SMTPRecipientsRefused,
        smtplib.SMTPSenderRefused,
        smtplib.SMTPDataError,
    ) as error:
        smtp_codes = []
        if isinstance(error, smtplib.SMTPRecipientsRefused):
            smtp_codes = [
                response[0]
                for response in error.recipients.values()
                if response
            ]
        else:
            smtp_codes = [getattr(error, "smtp_code", None)]
        if smtp_codes and all(
            isinstance(code, int) and 400 <= code < 500
            for code in smtp_codes
        ):
            logger.warning("SMTP temporarily rejected the email submission.")
            return _failure(
                "smtp_temporary_rejection",
                "SMTP temporarily rejected the email.",
            )
        logger.warning("SMTP server rejected the email submission.")
        return _failure("smtp_rejected", "SMTP server rejected the email.")
    except (
        TimeoutError,
        OSError,
        smtplib.SMTPConnectError,
        smtplib.SMTPServerDisconnected,
    ) as error:
        logger.warning(
            "SMTP network failure (%s): %s",
            type(error).__name__,
            _sanitized_network_error_message(error),
        )
        return _failure(
            "network_error",
            "Unable to reach the SMTP server.",
        )
    except smtplib.SMTPException:
        logger.warning("SMTP email delivery failed.")
        return _failure("smtp_error", "SMTP email delivery failed.")
    except ValueError:
        return _failure("invalid_message", "Email message fields are invalid.")


def send_email_test_message(recipient_email):
    return send_email_message(
        {
            "email": recipient_email,
            "email_enabled": True,
            "status": "active",
        },
        "Reminder Management System - Email Test",
        (
            "Dear Team,\n\n"
            "This is a one-time test email from the Reminder Management System. "
            "It confirms that the configured email service can submit messages."
        ),
        (
            "<p>Dear Team,</p>"
            "<p>This is a one-time test email from the Reminder Management "
            "System. It confirms that the configured email service can submit "
            "messages.</p>"
        ),
    )
