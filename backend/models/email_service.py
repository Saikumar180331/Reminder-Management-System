import html
import logging
import os
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from email.errors import HeaderParseError
from email.headerregistry import Address

import requests


logger = logging.getLogger(__name__)
BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"
BREVO_TIMEOUT_SECONDS = 10
DEFAULT_BREVO_SENDER_NAME = "Reminder Management System"
EMAIL_TEMPLATE_PLACEHOLDER = re.compile(
    r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}"
    r"|\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}"
)


class EmailConfigurationError(Exception):
    pass


@dataclass(frozen=True)
class EmailConfiguration:
    enabled: bool
    api_key: str = field(repr=False)
    sender_email: str
    sender_name: str
    timeout: int = BREVO_TIMEOUT_SECONDS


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


def get_email_configuration():
    sender_name = os.getenv(
        "BREVO_SENDER_NAME",
        DEFAULT_BREVO_SENDER_NAME,
    ).strip()
    return EmailConfiguration(
        enabled=_parse_boolean("EMAIL_ENABLED", False),
        api_key=os.getenv("BREVO_API_KEY", "").strip(),
        sender_email=os.getenv("BREVO_SENDER_EMAIL", "").strip(),
        sender_name=sender_name or DEFAULT_BREVO_SENDER_NAME,
    )


def get_email_status():
    config = get_email_configuration()
    return {
        "enabled": config.enabled,
        "api_key_configured": bool(config.api_key),
        "sender_email_configured": bool(config.sender_email),
        "sender_name_configured": bool(config.sender_name),
    }


def is_email_delivery_configured():
    config = get_email_configuration()
    return bool(
        config.enabled
        and config.api_key
        and _validate_email_address(config.sender_email)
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
        "BREVO_API_KEY": config.api_key,
        "BREVO_SENDER_EMAIL": config.sender_email,
    }
    missing = [
        name for name, value in required_settings.items()
        if not value
    ]
    if missing:
        raise EmailConfigurationError(
            "Missing required email setting(s): " + ", ".join(missing) + "."
        )
    if not _validate_email_address(config.sender_email):
        raise EmailConfigurationError(
            "BREVO_SENDER_EMAIL must be a valid email address."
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


def render_email_template(
    template,
    item,
    *,
    subject,
    reminder_name,
    reminder_interval=None,
):
    expiry_date = _format_expiry_date(item.get("expiry_date")) or ""
    values = {
        "company_name": item.get("company_name") or "",
        "subject": subject or "",
        "item_name": item.get("item_name") or "",
        "expiry_date": expiry_date,
        "reminder_name": reminder_name or "",
        "reminder_interval": reminder_interval or "",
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
    reminder_interval=None,
):
    if template_body:
        plain_text = render_email_template(
            template_body,
            item,
            subject=subject,
            reminder_name=reminder_name,
            reminder_interval=reminder_interval,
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


def _validate_message_fields(subject, text_body, html_body):
    if not isinstance(subject, str) or "\n" in subject or "\r" in subject:
        raise ValueError("subject must be a single-line string.")
    if not isinstance(text_body, str):
        raise ValueError("text_body must be a string.")
    if html_body is not None and not isinstance(html_body, str):
        raise ValueError("html_body must be a string or None.")


def _brevo_failure_for_status(status_code):
    if status_code == 400:
        return "provider_bad_request", "Brevo rejected the email request."
    if status_code in {401, 403}:
        return (
            "provider_authentication_failed",
            "Brevo API authentication or permission failed.",
        )
    if status_code == 408:
        return "timeout", "The Brevo email API request timed out."
    if status_code == 429:
        return "rate_limited", "Brevo rate limit exceeded."
    if 500 <= status_code < 600:
        return (
            "provider_unavailable",
            "Brevo email service is temporarily unavailable.",
        )
    return "provider_error", "Brevo email API rejected the request."


def _provider_message_id(response):
    try:
        response_body = response.json()
    except ValueError:
        return None
    if not isinstance(response_body, dict):
        return None
    message_id = response_body.get("messageId")
    return message_id if isinstance(message_id, str) and message_id else None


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

        _validate_message_fields(subject, text_body, html_body)
        payload = {
            "sender": {
                "name": config.sender_name,
                "email": config.sender_email,
            },
            "to": [{"email": destination}],
            "subject": subject,
            "textContent": text_body,
        }
        if html_body is not None:
            payload["htmlContent"] = html_body

        response = requests.post(
            BREVO_API_URL,
            headers={
                "api-key": config.api_key,
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
            json=payload,
            timeout=config.timeout,
            allow_redirects=False,
        )
        if response.status_code != 201:
            code, detail = _brevo_failure_for_status(response.status_code)
            logger.warning(
                "Brevo email API returned HTTP %s (%s).",
                response.status_code,
                code,
            )
            return _failure(code, detail)
        return {
            "success": True,
            "error": None,
            "provider_message_id": _provider_message_id(response),
            "channel": "email",
        }
    except EmailConfigurationError as error:
        logger.warning("Email delivery configuration is invalid.")
        return _failure("configuration_error", str(error))
    except requests.Timeout:
        logger.warning("Brevo email API request timed out.")
        return _failure("timeout", "The Brevo email API request timed out.")
    except requests.ConnectionError:
        logger.warning("Unable to connect to the Brevo email API.")
        return _failure(
            "network_error",
            "Unable to reach the Brevo email API.",
        )
    except requests.RequestException:
        logger.warning("Brevo email API request failed.")
        return _failure(
            "network_error",
            "Unable to reach the Brevo email API.",
        )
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
