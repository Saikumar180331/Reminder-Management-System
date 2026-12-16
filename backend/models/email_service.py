import html
import ipaddress
import logging
import os
import re
import smtplib
import socket
import ssl
from dataclasses import dataclass, field
from datetime import date, datetime
from email.message import EmailMessage
from email.errors import HeaderParseError
from email.headerregistry import Address
from email.utils import formataddr


logger = logging.getLogger(__name__)
SMTP_DEFAULT_TIMEOUT_SECONDS = 20
SMTP_MAX_TIMEOUT_SECONDS = 300
DEFAULT_SMTP_SENDER_NAME = "Reminder Management System"
COMPANY_SMTP_PREFIXES = ("COMPANY_1", "COMPANY_2")
MAX_COMPANY_ID = 2147483647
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
    smtp_prefix: str
    smtp_host: str
    smtp_port: int | None
    smtp_username: str = field(repr=False)
    smtp_password: str = field(repr=False)
    smtp_security: str
    sender_email: str
    sender_name: str
    timeout: int = SMTP_DEFAULT_TIMEOUT_SECONDS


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


def get_company_smtp_prefix(company_id):
    if (
        isinstance(company_id, bool)
        or not isinstance(company_id, int)
        or not 1 <= company_id <= MAX_COMPANY_ID
    ):
        raise EmailConfigurationError(
            "A valid database company ID is required for email delivery."
        )

    company_prefixes = {}
    for prefix in COMPANY_SMTP_PREFIXES:
        id_name = f"{prefix}_ID"
        id_value = os.getenv(id_name, "").strip()
        if not id_value:
            continue
        if not id_value.isascii() or not id_value.isdecimal():
            raise EmailConfigurationError(
                f"{id_name} must be a positive database company ID."
            )
        mapped_id = int(id_value)
        if not 1 <= mapped_id <= MAX_COMPANY_ID:
            raise EmailConfigurationError(
                f"{id_name} must be a positive database company ID."
            )
        if mapped_id in company_prefixes:
            raise EmailConfigurationError(
                "COMPANY_1_ID and COMPANY_2_ID must be different."
            )
        company_prefixes[mapped_id] = prefix

    try:
        return company_prefixes[company_id]
    except KeyError as error:
        raise EmailConfigurationError(
            "No company-specific SMTP configuration is mapped to this company."
        ) from error


def get_email_configuration(company_id):
    smtp_prefix = get_company_smtp_prefix(company_id)
    port_name = f"{smtp_prefix}_SMTP_PORT"
    port_value = os.getenv(port_name, "").strip()
    try:
        smtp_port = int(port_value) if port_value else None
    except ValueError as error:
        raise EmailConfigurationError(
            f"{port_name} must be an integer."
        ) from error

    timeout_value = os.getenv("SMTP_TIMEOUT", "").strip()
    if not timeout_value:
        timeout_value = str(SMTP_DEFAULT_TIMEOUT_SECONDS)
    try:
        timeout = int(timeout_value)
    except ValueError as error:
        raise EmailConfigurationError(
            "SMTP_TIMEOUT must be an integer."
        ) from error
    if not 1 <= timeout <= SMTP_MAX_TIMEOUT_SECONDS:
        raise EmailConfigurationError(
            "SMTP_TIMEOUT must be between 1 and "
            f"{SMTP_MAX_TIMEOUT_SECONDS} seconds."
        )

    sender_name = os.getenv("EMAIL_FROM_NAME", "").strip()
    return EmailConfiguration(
        enabled=is_email_delivery_enabled(),
        company_id=company_id,
        smtp_prefix=smtp_prefix,
        smtp_host=os.getenv(f"{smtp_prefix}_SMTP_HOST", "").strip(),
        smtp_port=smtp_port,
        smtp_username=os.getenv(f"{smtp_prefix}_SMTP_USERNAME", "").strip(),
        smtp_password=os.getenv(f"{smtp_prefix}_SMTP_PASSWORD", ""),
        smtp_security=os.getenv(
            f"{smtp_prefix}_SMTP_SECURITY",
            "",
        ).strip().lower(),
        sender_email=os.getenv(
            f"{smtp_prefix}_EMAIL_FROM_ADDRESS",
            "",
        ).strip(),
        sender_name=sender_name or DEFAULT_SMTP_SENDER_NAME,
        timeout=timeout,
    )


def get_email_status(company_id):
    config = get_email_configuration(company_id)
    return {
        "company_id": config.company_id,
        "enabled": config.enabled,
        "smtp_host_configured": bool(config.smtp_host),
        "smtp_port_configured": config.smtp_port is not None,
        "smtp_username_configured": bool(config.smtp_username),
        "smtp_password_configured": bool(config.smtp_password),
        "smtp_security_configured": bool(config.smtp_security),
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


def _validate_smtp_host(value):
    if not isinstance(value, str) or not value or len(value) > 253:
        return False
    try:
        ipaddress.ip_address(value)
        return True
    except ValueError:
        pass
    if re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", value):
        return False

    hostname = value[:-1] if value.endswith(".") else value
    labels = hostname.split(".")
    return bool(hostname) and all(
        len(label) <= 63
        and re.fullmatch(
            r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?",
            label,
        )
        for label in labels
    )


def is_valid_email_address(value):
    return _validate_email_address(value)


def _validate_delivery_configuration(config):
    required_settings = {
        f"{config.smtp_prefix}_SMTP_HOST": config.smtp_host,
        f"{config.smtp_prefix}_SMTP_PORT": config.smtp_port,
        f"{config.smtp_prefix}_SMTP_USERNAME": config.smtp_username,
        f"{config.smtp_prefix}_SMTP_PASSWORD": config.smtp_password,
        f"{config.smtp_prefix}_SMTP_SECURITY": config.smtp_security,
        f"{config.smtp_prefix}_EMAIL_FROM_ADDRESS": config.sender_email,
    }
    missing = []
    for name, value in required_settings.items():
        if value is None or (
            isinstance(value, str) and not value.strip()
        ):
            missing.append(name)
    if missing:
        raise EmailConfigurationError(
            "Missing required email setting(s): " + ", ".join(missing) + "."
        )
    if not _validate_smtp_host(config.smtp_host):
        raise EmailConfigurationError(
            f"{config.smtp_prefix}_SMTP_HOST must be a valid hostname or IP address."
        )
    if not 1 <= config.smtp_port <= 65535:
        raise EmailConfigurationError(
            f"{config.smtp_prefix}_SMTP_PORT must be between 1 and 65535."
        )
    if config.smtp_security not in {"starttls", "implicit_tls"}:
        raise EmailConfigurationError(
            f"{config.smtp_prefix}_SMTP_SECURITY must be "
            "'starttls' or 'implicit_tls'."
        )
    for name, credential in (
        (f"{config.smtp_prefix}_SMTP_USERNAME", config.smtp_username),
        (f"{config.smtp_prefix}_SMTP_PASSWORD", config.smtp_password),
    ):
        if not credential.isascii() or any(
            ord(character) < 32 or ord(character) == 127
            for character in credential
        ):
            raise EmailConfigurationError(
                f"{name} must contain printable ASCII characters."
            )
    if not _validate_email_address(config.sender_email):
        raise EmailConfigurationError(
            f"{config.smtp_prefix}_EMAIL_FROM_ADDRESS must be a valid email address."
        )
    if not 1 <= config.timeout <= SMTP_MAX_TIMEOUT_SECONDS:
        raise EmailConfigurationError(
            "SMTP_TIMEOUT must be between 1 and "
            f"{SMTP_MAX_TIMEOUT_SECONDS} seconds."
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


def _with_recipient_outcomes(result, delivered_addresses, failed_addresses):
    result["delivered_addresses"] = list(delivered_addresses)
    result["failed_addresses"] = list(failed_addresses)
    return result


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
            continue
        address = value.strip()
        normalized = address.casefold()
        if (
            address
            and _validate_email_address(address)
            and normalized not in seen
        ):
            seen.add(normalized)
            addresses.append(address)
    if not addresses:
        return None, "recipient_email_invalid"
    return addresses, None


def _validate_message_fields(subject, text_body, html_body):
    if not isinstance(subject, str) or "\n" in subject or "\r" in subject:
        raise ValueError("subject must be a single-line string.")
    if not isinstance(text_body, str):
        raise ValueError("text_body must be a string.")
    if html_body is not None and not isinstance(html_body, str):
        raise ValueError("html_body must be a string or None.")


def _smtp_failure(error):
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return (
            "provider_authentication_failed",
            "SMTP authentication failed.",
        )
    if isinstance(error, (socket.timeout, TimeoutError)):
        return "timeout", "The SMTP server connection timed out."
    if isinstance(error, ssl.SSLError):
        return "tls_error", "A secure connection to the SMTP server failed."
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        codes = [
            response[0]
            for response in error.recipients.values()
            if isinstance(response, tuple) and response
        ]
        if any(400 <= code < 500 for code in codes):
            return (
                "provider_unavailable",
                "The SMTP server temporarily refused a recipient.",
            )
        return "recipient_rejected", "The SMTP server refused a recipient."
    if isinstance(error, smtplib.SMTPNotSupportedError):
        return (
            "tls_error",
            "The SMTP server does not support the required security mode.",
        )
    if isinstance(error, smtplib.SMTPResponseException):
        if 400 <= error.smtp_code < 500:
            return (
                "provider_unavailable",
                "The SMTP server temporarily rejected the message.",
            )
        return "provider_error", "The SMTP server rejected the message."
    if isinstance(error, (smtplib.SMTPServerDisconnected, OSError)):
        return "network_error", "Unable to reach the SMTP server."
    return "provider_error", "SMTP email delivery failed."


def _smtp_connection(config):
    if config.smtp_security == "implicit_tls":
        return smtplib.SMTP_SSL(
            config.smtp_host,
            config.smtp_port,
            timeout=config.timeout,
            context=ssl.create_default_context(),
        )
    return smtplib.SMTP(
        config.smtp_host,
        config.smtp_port,
        timeout=config.timeout,
    )


def send_email_message(recipient, subject, text_body, html_body=None):
    server = None
    destinations = []
    delivered_addresses = []
    failed_addresses = []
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
        expected_prefix = recipient.get("smtp_config_prefix")
        if (
            expected_prefix is not None
            and expected_prefix != config.smtp_prefix
        ):
            raise EmailConfigurationError(
                "The company SMTP mapping changed before delivery."
            )
        _validate_delivery_configuration(config)
        _validate_message_fields(subject, text_body, html_body)
        server = _smtp_connection(config)
        server.ehlo()
        if config.smtp_security == "starttls":
            if not server.has_extn("starttls"):
                raise smtplib.SMTPNotSupportedError(
                    "STARTTLS is not supported by this server."
                )
            server.starttls(context=ssl.create_default_context())
            server.ehlo()
        server.login(config.smtp_username, config.smtp_password)

        failures = []
        for destination in destinations:
            message = EmailMessage()
            message["From"] = formataddr(
                (config.sender_name, config.sender_email),
                charset="utf-8",
            )
            message["To"] = destination
            message["Subject"] = subject
            message.set_content(text_body)
            if html_body is not None:
                message.add_alternative(html_body, subtype="html")
            try:
                refused = server.send_message(
                    message,
                    from_addr=config.sender_email,
                    to_addrs=[destination],
                )
            except smtplib.SMTPRecipientsRefused as error:
                failures.append(_smtp_failure(error))
                continue
            if refused:
                failures.append(
                    _smtp_failure(smtplib.SMTPRecipientsRefused(refused))
                )
                continue
            delivered_addresses.append(destination)
            failed_addresses.remove(destination)
        if failures:
            code, detail = failures[0]
            logger.warning("SMTP email delivery failed (%s).", code)
            return _with_recipient_outcomes(
                _failure(code, detail),
                delivered_addresses,
                failed_addresses,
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
    except (smtplib.SMTPException, OSError, ssl.SSLError) as error:
        code, detail = _smtp_failure(error)
        logger.warning("SMTP email delivery failed (%s).", code)
        return _with_recipient_outcomes(
            _failure(code, detail),
            delivered_addresses,
            failed_addresses,
        )
    finally:
        if server is not None:
            try:
                server.quit()
            except (smtplib.SMTPException, OSError, ssl.SSLError) as error:
                logger.debug(
                    "SMTP QUIT failed (%s); closing the connection directly.",
                    type(error).__name__,
                )
            finally:
                try:
                    server.close()
                except (smtplib.SMTPException, OSError, ssl.SSLError) as error:
                    logger.debug(
                        "SMTP connection close failed (%s).",
                        type(error).__name__,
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
