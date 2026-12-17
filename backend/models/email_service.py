import html
import logging
import os
import re
import smtplib
import socket
import ssl
from dataclasses import dataclass, field
from datetime import date, datetime
from email.errors import HeaderParseError
from email.headerregistry import Address
from email.message import EmailMessage


logger = logging.getLogger(__name__)
DEFAULT_SMTP_TIMEOUT_SECONDS = 20
MAX_SMTP_TIMEOUT_SECONDS = 300
DEFAULT_EMAIL_FROM_NAME = "Reminder Management System"
SUPPORTED_COMPANY_IDS = frozenset({1, 2})
EMAIL_TEMPLATE_PLACEHOLDER = re.compile(
    r"\{\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}\}"
    r"|\{\s*([a-zA-Z_][a-zA-Z0-9_]*)\s*\}"
)


class EmailConfigurationError(Exception):
    pass


@dataclass(frozen=True)
class EmailConfiguration:
    enabled: bool
    company_id: int
    smtp_host: str
    smtp_port: int
    smtp_security: str
    smtp_username: str = field(repr=False)
    smtp_password: str = field(repr=False)
    sender_email: str
    sender_name: str
    smtp_config_prefix: str
    timeout: int = DEFAULT_SMTP_TIMEOUT_SECONDS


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


def is_email_delivery_enabled():
    return _parse_boolean("EMAIL_ENABLED", False)


def _validate_company_id(company_id):
    if (
        isinstance(company_id, bool)
        or not isinstance(company_id, int)
        or company_id not in SUPPORTED_COMPANY_IDS
    ):
        raise EmailConfigurationError(
            "Email delivery is not configured for this company ID."
        )

def get_email_configuration(company_id):
    _validate_company_id(company_id)
    prefix = f"COMPANY_{company_id}"
    timeout_value = os.getenv("SMTP_TIMEOUT", "").strip()
    if not timeout_value:
        timeout_value = str(DEFAULT_SMTP_TIMEOUT_SECONDS)
    try:
        timeout = int(timeout_value)
    except ValueError as error:
        raise EmailConfigurationError(
            "SMTP_TIMEOUT must be an integer."
        ) from error
    if not 1 <= timeout <= MAX_SMTP_TIMEOUT_SECONDS:
        raise EmailConfigurationError(
            "SMTP_TIMEOUT must be between 1 and "
            f"{MAX_SMTP_TIMEOUT_SECONDS} seconds."
        )

    port_value = os.getenv(f"{prefix}_SMTP_PORT", "").strip()
    port = 0
    if port_value:
        try:
            port = int(port_value)
        except ValueError as error:
            raise EmailConfigurationError(
                f"{prefix}_SMTP_PORT must be a valid TCP port number."
            ) from error

    sender_name = os.getenv(
        "EMAIL_FROM_NAME",
        DEFAULT_EMAIL_FROM_NAME,
    ).strip()
    return EmailConfiguration(
        enabled=is_email_delivery_enabled(),
        company_id=company_id,
        smtp_host=os.getenv(f"{prefix}_SMTP_HOST", "").strip(),
        smtp_port=port,
        smtp_security=os.getenv(f"{prefix}_SMTP_SECURITY", "").strip().lower(),
        smtp_username=os.getenv(f"{prefix}_SMTP_USERNAME", "").strip(),
        smtp_password=os.getenv(f"{prefix}_SMTP_PASSWORD", "").strip(),
        sender_email=os.getenv(f"{prefix}_EMAIL_FROM_ADDRESS", "").strip(),
        sender_name=sender_name or DEFAULT_EMAIL_FROM_NAME,
        smtp_config_prefix=prefix,
        timeout=timeout,
    )


def get_email_status(company_id):
    config = get_email_configuration(company_id)
    return {
        "company_id": config.company_id,
        "enabled": config.enabled,
        "smtp_host_configured": bool(config.smtp_host),
        "smtp_port_configured": bool(config.smtp_port),
        "smtp_security_configured": bool(config.smtp_security),
        "smtp_username_configured": bool(config.smtp_username),
        "smtp_password_configured": bool(config.smtp_password),
        "sender_email_configured": bool(config.sender_email),
        "sender_name_configured": bool(config.sender_name),
    }


def is_email_delivery_configured(company_id):
    try:
        config = get_email_configuration(company_id)
        if not config.enabled:
            return False
        _validate_delivery_configuration(config)
    except EmailConfigurationError:
        return False
    return True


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
    prefix = config.smtp_config_prefix
    required_settings = {
        f"{prefix}_SMTP_HOST": config.smtp_host,
        f"{prefix}_SMTP_PORT": config.smtp_port,
        f"{prefix}_SMTP_SECURITY": config.smtp_security,
        f"{prefix}_SMTP_USERNAME": config.smtp_username,
        f"{prefix}_SMTP_PASSWORD": config.smtp_password,
        f"{prefix}_EMAIL_FROM_ADDRESS": config.sender_email,
    }
    missing = []
    for name, value in required_settings.items():
        if value is None or value == 0 or (
            isinstance(value, str) and not value.strip()
        ):
            missing.append(name)
    if missing:
        raise EmailConfigurationError(
            "Missing required email setting(s): " + ", ".join(missing) + "."
        )
    if not 1 <= config.smtp_port <= 65535:
        raise EmailConfigurationError(
            f"{prefix}_SMTP_PORT must be between 1 and 65535."
        )
    normalized_security = config.smtp_security.strip().lower()
    if normalized_security not in {"starttls", "ssl", "tls"}:
        raise EmailConfigurationError(
            f"{prefix}_SMTP_SECURITY must be 'STARTTLS' or 'SSL/TLS'."
        )
    if "\r" in config.smtp_host or "\n" in config.smtp_host:
        raise EmailConfigurationError(
            f"{prefix}_SMTP_HOST must be a single-line value."
        )
    if "\r" in config.smtp_username or "\n" in config.smtp_username:
        raise EmailConfigurationError(
            f"{prefix}_SMTP_USERNAME must be a single-line value."
        )
    if "\r" in config.smtp_password or "\n" in config.smtp_password:
        raise EmailConfigurationError(
            f"{prefix}_SMTP_PASSWORD must be a single-line value."
        )
    if not _validate_email_address(config.sender_email):
        raise EmailConfigurationError(
            f"{prefix}_EMAIL_FROM_ADDRESS must be a valid email address."
        )
    if not 1 <= config.timeout <= MAX_SMTP_TIMEOUT_SECONDS:
        raise EmailConfigurationError(
            "SMTP_TIMEOUT must be between 1 and "
            f"{MAX_SMTP_TIMEOUT_SECONDS} seconds."
        )
    if "\r" in config.sender_name or "\n" in config.sender_name:
        raise EmailConfigurationError(
            "EMAIL_FROM_NAME must be a single-line value."
        )


def _failure(code, detail):
    return {
        "success": False,
        "error": {"code": code, "detail": detail},
        "provider_message_id": None,
        "channel": "email",
    }


def _with_recipient_outcomes(
    result,
    delivered_addresses,
    failed_addresses,
    retryable_failed_addresses=None,
):
    result["delivered_addresses"] = list(delivered_addresses)
    result["failed_addresses"] = list(failed_addresses)
    if retryable_failed_addresses is not None:
        result["retryable_failed_addresses"] = list(
            retryable_failed_addresses
        )
    return result


def _is_retryable_failure_code(code):
    return code in {
        "network_error",
        "timeout",
        "rate_limited",
        "provider_unavailable",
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


def _recipient_emails(recipient):
    if not isinstance(recipient, dict):
        return None, "invalid_recipient"
    values = recipient.get("email_addresses")
    if not isinstance(values, list) or not values:
        return None, "recipient_email_missing"

    addresses = []
    seen = set()
    for value in values:
        if not isinstance(value, str):
            return None, "recipient_email_invalid"
        address = value.strip()
        if not address or not _validate_email_address(address):
            return None, "recipient_email_invalid"
        normalized = address.casefold()
        if normalized not in seen:
            seen.add(normalized)
            addresses.append(address)
    return addresses, None


def _validate_message_fields(subject, text_body, html_body):
    if not isinstance(subject, str) or "\n" in subject or "\r" in subject:
        raise ValueError("subject must be a single-line string.")
    if not isinstance(text_body, str):
        raise ValueError("text_body must be a string.")
    if html_body is not None and not isinstance(html_body, str):
        raise ValueError("html_body must be a string or None.")


def _select_smtp_failure(failures):
    for failure in failures:
        if failure[0] == "delivery_outcome_unavailable":
            return failure

    return next(
        (
            failure
            for failure in failures
            if _is_retryable_failure_code(failure[0])
        ),
        failures[0],
    )


def _smtp_exception_failure(error):
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return "provider_authentication_failed", (
            "SMTP authentication failed."
        )
    if isinstance(error, socket.timeout):
        return "timeout", "The SMTP server timed out."
    if isinstance(error, (TimeoutError, ConnectionRefusedError)):
        return "network_error", "Unable to connect to the SMTP server."
    if isinstance(error, smtplib.SMTPServerDisconnected):
        return "network_error", "The SMTP server connection was lost."
    if isinstance(error, ssl.SSLError):
        return "provider_unavailable", "The SMTP TLS connection failed."
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        refused_statuses = [
            code
            for code, _message in getattr(error, "recipients", {}).values()
        ]
        if refused_statuses and all(
            code in {450, 451, 421} for code in refused_statuses
        ):
            return "provider_unavailable", "The SMTP server temporarily rejected the recipient."
        return "recipient_rejected", "The SMTP server rejected one or more recipients."
    if isinstance(error, smtplib.SMTPSenderRefused):
        return "provider_error", "The SMTP server rejected the sender."
    if isinstance(error, smtplib.SMTPResponseException):
        status_code = getattr(error, "smtp_code", None)
        if status_code is not None and 400 <= status_code < 500:
            if status_code == 421:
                return "provider_unavailable", "The SMTP server is temporarily unavailable."
            if status_code in {450, 451}:
                return "provider_unavailable", "The SMTP server temporarily rejected the message."
            return "recipient_rejected", "The SMTP server rejected the message."
        if status_code is not None and 500 <= status_code < 600:
            return "provider_error", "The SMTP server rejected the message."
        return "provider_error", "The SMTP server rejected the message."
    if isinstance(error, smtplib.SMTPException):
        return "provider_unavailable", "The SMTP server is temporarily unavailable."
    if isinstance(error, (socket.gaierror, OSError)):
        return "network_error", "Unable to connect to the SMTP server."
    return "provider_error", "The SMTP server returned an error."


def _open_smtp_connection(config):
    context = ssl.create_default_context()
    security = config.smtp_security.lower()

    if security in {"ssl", "tls"}:
        server = smtplib.SMTP_SSL(
            config.smtp_host,
            config.smtp_port,
            timeout=config.timeout,
            context=context,
        )
    else:
        server = smtplib.SMTP(
            config.smtp_host,
            config.smtp_port,
            timeout=config.timeout,
        )
        server.ehlo()
        if not server.has_extn("starttls"):
            raise smtplib.SMTPException("SMTP server does not support STARTTLS.")
        server.starttls(context=context)
        server.ehlo()

    server.login(config.smtp_username, config.smtp_password)
    return server


def _build_mime_message(config, subject, text_body, html_body):
    message = EmailMessage()
    message["From"] = str(
        Address(display_name=config.sender_name, addr_spec=config.sender_email)
    )
    message["Subject"] = subject
    message.set_content(text_body)
    if html_body is not None:
        message.add_alternative(html_body, subtype="html")
    return message


def send_email_message(recipient, subject, text_body, html_body=None):
    destinations = []
    delivered_addresses = []
    failed_addresses = []
    retryable_failed_addresses = []
    try:
        if not is_email_delivery_enabled():
            logger.info("Blocked email because EMAIL_ENABLED is false.")
            return _failure(
                "email_disabled",
                "Email delivery is disabled by EMAIL_ENABLED.",
            )

        destinations, recipient_error = _recipient_emails(recipient)
        if recipient_error:
            details = {
                "invalid_recipient": "A recipient with an email address is required.",
                "recipient_email_missing": (
                    "At least one recipient email address is required."
                ),
                "recipient_email_invalid": (
                    "At least one recipient email address must be valid."
                ),
            }
            return _failure(recipient_error, details[recipient_error])
        failed_addresses = list(destinations)

        config = get_email_configuration(recipient.get("company_id"))
        if not config.enabled:
            return _with_recipient_outcomes(
                _failure(
                    "email_disabled",
                    "Email delivery is disabled by EMAIL_ENABLED.",
                ),
                delivered_addresses,
                failed_addresses,
            )
        _validate_delivery_configuration(config)

        if recipient.get("status") != "active":
            return _with_recipient_outcomes(
                _failure(
                    "recipient_inactive",
                    "Inactive recipients cannot receive email messages.",
                ),
                delivered_addresses,
                failed_addresses,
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
            return _with_recipient_outcomes(
                _failure(
                    "recipient_email_disabled",
                    "Email is disabled for this recipient.",
                ),
                delivered_addresses,
                failed_addresses,
            )

        _validate_message_fields(subject, text_body, html_body)
        mime_template = _build_mime_message(
            config,
            subject,
            text_body,
            html_body,
        )
        failed_addresses = []
        failures = []
        server = None
        try:
            server = _open_smtp_connection(config)
            for destination in destinations:
                message = EmailMessage()
                message["From"] = mime_template["From"]
                message["To"] = destination
                message["Subject"] = subject
                message.set_content(text_body)
                if html_body is not None:
                    message.add_alternative(html_body, subtype="html")

                try:
                    refused = server.sendmail(
                        config.sender_email,
                        [destination],
                        message.as_string(),
                    )
                    if refused:
                        failure = (
                            "recipient_rejected",
                            "The SMTP server rejected the recipient.",
                        )
                        failures.append(failure)
                        failed_addresses.append(destination)
                    else:
                        delivered_addresses.append(destination)
                except Exception as error:
                    failure = _smtp_exception_failure(error)
                    failures.append(failure)
                    failed_addresses.append(destination)
                    if _is_retryable_failure_code(failure[0]):
                        retryable_failed_addresses.append(destination)
                    if isinstance(error, smtplib.SMTPServerDisconnected):
                        try:
                            server = _open_smtp_connection(config)
                        except Exception:
                            server = None
                            break
        except Exception as error:
            failure = _smtp_exception_failure(error)
            failures.extend([failure] * len(destinations))
            for destination in destinations:
                failed_addresses.append(destination)
                if _is_retryable_failure_code(failure[0]):
                    retryable_failed_addresses.append(destination)
        finally:
            if server is not None:
                try:
                    server.quit()
                except Exception:
                    try:
                        server.close()
                    except Exception:
                        pass

        if failures:
            code, detail = _select_smtp_failure(failures)
            logger.warning("SMTP delivery failed (%s).", code)
            return _with_recipient_outcomes(
                _failure(code, detail),
                delivered_addresses,
                failed_addresses,
                retryable_failed_addresses,
            )
        return _with_recipient_outcomes(
            {
                "success": True,
                "error": None,
                "provider_message_id": None,
                "channel": "email",
            },
            delivered_addresses,
            failed_addresses,
            retryable_failed_addresses,
        )
    except EmailConfigurationError as error:
        logger.warning("Email delivery configuration is invalid.")
        return _with_recipient_outcomes(
            _failure("configuration_error", str(error)),
            delivered_addresses,
            failed_addresses,
        )
    except ValueError:
        return _with_recipient_outcomes(
            _failure("invalid_message", "Email message fields are invalid."),
            delivered_addresses,
            failed_addresses,
        )
    except OSError:
        logger.warning("SMTP connection failed.")
        return _with_recipient_outcomes(
            _failure(
                "delivery_outcome_unavailable",
                "SMTP acceptance could not be confirmed; manual review is required.",
            ),
            delivered_addresses,
            failed_addresses,
        )


def send_email_test_message(recipient_email, company_id):
    return send_email_message(
        {
            "email_addresses": [recipient_email],
            "email_enabled": True,
            "status": "active",
            "company_id": company_id,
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
