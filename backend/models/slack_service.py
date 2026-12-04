import logging
import os
import re
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from slack_sdk import WebClient
from slack_sdk.errors import SlackApiError, SlackRequestError

logger = logging.getLogger(__name__)
SLACK_TIMEOUT_SECONDS = 10
SLACK_DISPLAY_TIME_ZONE = ZoneInfo("America/New_York")


class SlackConfigurationError(Exception):
    pass


@dataclass(frozen=True)
class SlackConfiguration:
    enabled: bool
    bot_token: str
    default_channel: str
    company_name: str


def get_slack_configuration():
    raw_enabled = os.getenv("SLACK_ENABLED", "false").strip().lower()
    if raw_enabled in {"1", "true", "yes", "on"}:
        enabled = True
    elif raw_enabled in {"0", "false", "no", "off", ""}:
        enabled = False
    else:
        raise SlackConfigurationError(
            "SLACK_ENABLED must be a boolean value (true or false)."
        )

    return SlackConfiguration(
        enabled=enabled,
        bot_token=os.getenv("SLACK_BOT_TOKEN", "").strip(),
        default_channel=os.getenv("SLACK_DEFAULT_CHANNEL", "").strip(),
        company_name=(
            os.getenv("SLACK_COMPANY_NAME", "Reminder Management System").strip()
            or "Reminder Management System"
        ),
    )


def get_slack_status():
    config = get_slack_configuration()
    return {
        "enabled": config.enabled,
        "bot_token_configured": bool(config.bot_token),
        "default_channel_configured": bool(config.default_channel),
        "authentication": {
            "checked": False,
            "success": None,
            "error": None,
        },
    }


def is_slack_delivery_configured():
    return get_slack_configuration().enabled


def create_slack_client(config=None):
    config = config or get_slack_configuration()
    if not config.bot_token:
        raise SlackConfigurationError("SLACK_BOT_TOKEN is not configured.")
    return WebClient(
        token=config.bot_token,
        timeout=SLACK_TIMEOUT_SECONDS,
    )


def _api_error_result(error):
    response_data = getattr(error, "response", None)
    if response_data is not None:
        try:
            error_code = response_data.get("error", "slack_api_error")
        except AttributeError:
            error_code = "slack_api_error"
    else:
        error_code = "slack_api_error"
    detail = f"Slack API rejected the request ({error_code})."
    logger.warning("Slack API request rejected (%s).", error_code)
    return {
        "success": False,
        "error": {"code": str(error_code), "detail": detail},
        "provider_message_id": None,
    }


def _network_error_result(error):
    error_code = (
        "timeout"
        if isinstance(error, TimeoutError)
        or "timeout" in type(error).__name__.lower()
        or "timeout" in str(error).lower()
        or "timed out" in str(error).lower()
        else "network_error"
    )
    detail = (
        "Slack API request timed out."
        if error_code == "timeout"
        else "Unable to reach the Slack API."
    )
    logger.warning("Slack API request failed (%s).", error_code)
    return {
        "success": False,
        "error": {"code": error_code, "detail": detail},
        "provider_message_id": None,
    }


def _slack_disabled_result(channel=None):
    return {
        "success": False,
        "error": {
            "code": "slack_disabled",
            "detail": "Slack delivery is disabled by SLACK_ENABLED.",
        },
        "provider_message_id": None,
        "channel": channel,
    }


def _post_message(destination, text, client, config):
    try:
        if not config.enabled:
            logger.info("Blocked Slack message because outbound delivery is disabled.")
            return _slack_disabled_result(destination)

        if not config.bot_token:
            raise SlackConfigurationError("SLACK_BOT_TOKEN is not configured.")

        client = client or create_slack_client(config)
        response = client.chat_postMessage(channel=destination, text=text)
        data = getattr(response, "data", response)
        if not data.get("ok"):
            error_code = str(data.get("error") or "slack_api_error")
            logger.warning("Slack chat.postMessage failed (%s).", error_code)
            return {
                "success": False,
                "error": {
                    "code": error_code,
                    "detail": f"Slack rejected the message ({error_code}).",
                },
                "provider_message_id": None,
                "channel": destination,
            }
        return {
            "success": True,
            "error": None,
            "provider_message_id": data.get("ts"),
            "channel": data.get("channel") or destination,
        }
    except SlackConfigurationError as error:
        return {
            "success": False,
            "error": {"code": "configuration_error", "detail": str(error)},
            "provider_message_id": None,
            "channel": destination,
        }
    except SlackApiError as error:
        return {
            **_api_error_result(error),
            "channel": destination,
        }
    except (SlackRequestError, TimeoutError, OSError) as error:
        return {
            **_network_error_result(error),
            "channel": destination,
        }


def verify_slack_auth(client=None):
    try:
        config = get_slack_configuration()
        if not config.bot_token:
            raise SlackConfigurationError("SLACK_BOT_TOKEN is not configured.")
        client = client or create_slack_client(config)
        response = client.auth_test()
        data = getattr(response, "data", response)
        if not data.get("ok"):
            error_code = str(data.get("error") or "slack_api_error")
            logger.warning("Slack auth.test failed (%s).", error_code)
            return {
                "success": False,
                "error": {
                    "code": error_code,
                    "detail": f"Slack authentication failed ({error_code}).",
                },
                "team_name": None,
                "user_name": None,
            }
        return {
            "success": True,
            "error": None,
            "team_name": data.get("team"),
            "user_name": data.get("user"),
        }
    except SlackConfigurationError as error:
        return {
            "success": False,
            "error": {"code": "configuration_error", "detail": str(error)},
            "team_name": None,
            "user_name": None,
        }
    except SlackApiError as error:
        result = _api_error_result(error)
        return {
            "success": False,
            "error": result["error"],
            "team_name": None,
            "user_name": None,
        }
    except (SlackRequestError, TimeoutError, OSError) as error:
        result = _network_error_result(error)
        return {
            "success": False,
            "error": result["error"],
            "team_name": None,
            "user_name": None,
        }


def _format_slack_expiry_date(value, source_timezone):
    if value is None:
        return ""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.strftime("%m/%d/%Y")
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        if len(value) == 10:
            parsed_date = date.fromisoformat(value)
            if parsed_date.isoformat() != value:
                raise ValueError("expiry_date must be an ISO date or datetime.")
            return parsed_date.strftime("%m/%d/%Y")
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    else:
        raise TypeError("expiry_date must be a date, datetime, string, or None.")

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=ZoneInfo(source_timezone))
    return parsed.astimezone(SLACK_DISPLAY_TIME_ZONE).strftime(
        "%m/%d/%Y %H:%M:%S"
    )


def render_template(template, item, source_timezone="America/New_York"):
    expiry_date = _format_slack_expiry_date(
        item.get("expiry_date"),
        source_timezone,
    )
    replacements = {
        "{employee_name}": "",
        "{employee_email}": "",
        "{item_name}": item.get("item_name", ""),
        "{expiry_date}": expiry_date or "",
        "{reminder_interval}": item.get("rule_name", "Expiry reminder"),
        "{company_name}": item.get("company_name") or "",
        "{renewal_cycle_id}": item.get("renewal_cycle_id") or "",
    }
    rendered = template or ""
    for placeholder, value in replacements.items():
        rendered = rendered.replace(placeholder, str(value))
    return rendered


def format_slack_message_dates(
    message,
    source_timezone="America/New_York",
):
    if not isinstance(message, str):
        raise TypeError("Slack message must be a string.")

    def format_date(match):
        value = match.group(0)
        if "T" not in value and " " not in value:
            try:
                parsed_date = date.fromisoformat(value)
            except ValueError:
                return value
            return parsed_date.strftime("%m/%d/%Y")
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return value
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=ZoneInfo(source_timezone))
        return parsed.astimezone(SLACK_DISPLAY_TIME_ZONE).strftime(
            "%m/%d/%Y %H:%M:%S"
        )

    return re.sub(
        r"(?<!\d)\d{4}-\d{2}-\d{2}"
        r"(?:[T ]\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})?)?"
        r"(?!\d)",
        format_date,
        message,
    )


def send_slack_message(recipient, text, client=None):
    try:
        config = get_slack_configuration()
        if not config.enabled:
            return _slack_disabled_result()

        if recipient.get("company_based"):
            destination = recipient.get("destination")
            if not isinstance(destination, str) or not destination.strip():
                raise SlackConfigurationError(
                    "The item's company has no configured Slack destination."
                )
            return _post_message(
                destination.strip(),
                text,
                client,
                config,
            )

        if recipient.get("status") != "active":
            return {
                "success": False,
                "error": {
                    "code": "recipient_inactive",
                    "detail": "Inactive recipients cannot receive Slack messages.",
                },
                "provider_message_id": None,
                "channel": None,
            }
        if not recipient.get("slack_enabled"):
            return {
                "success": False,
                "error": {
                    "code": "recipient_slack_disabled",
                    "detail": "Slack is disabled for this recipient.",
                },
                "provider_message_id": None,
                "channel": None,
            }
        destination = next(
            (
                value.strip()
                for value in (
                    recipient.get("slack_channel"),
                    recipient.get("slack_user_id"),
                    config.default_channel,
                )
                if isinstance(value, str) and value.strip()
            ),
            "",
        )
        if not destination:
            raise SlackConfigurationError(
                "SLACK_DEFAULT_CHANNEL is required when the recipient has no Slack destination."
            )

        return _post_message(destination, text, client, config)
    except SlackConfigurationError as error:
        return {
            "success": False,
            "error": {"code": "configuration_error", "detail": str(error)},
            "provider_message_id": None,
            "channel": None,
        }
    except SlackApiError as error:
        result = _api_error_result(error)
        return {
            **result,
            "channel": None,
        }
    except (SlackRequestError, TimeoutError, OSError) as error:
        result = _network_error_result(error)
        return {
            **result,
            "channel": None,
        }


def send_slack_test_message(client=None):
    try:
        config = get_slack_configuration()
        if not config.enabled:
            return _slack_disabled_result()

        if not config.default_channel:
            raise SlackConfigurationError(
                "SLACK_DEFAULT_CHANNEL is not configured."
            )
        text = (
            f"{config.company_name}: This is a one-time Slack test message "
            "from the Reminder Management System."
        )
        return _post_message(config.default_channel, text, client, config)
    except SlackConfigurationError as error:
        return {
            "success": False,
            "error": {"code": "configuration_error", "detail": str(error)},
            "provider_message_id": None,
            "channel": None,
        }
