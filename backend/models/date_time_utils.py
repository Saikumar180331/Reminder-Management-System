from datetime import date, datetime


def as_local_datetime(value):
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, datetime.min.time())
    return parse_local_datetime(value, "date value")


def parse_local_datetime(value, field_name):
    if not isinstance(value, str):
        raise ValueError(
            f"{field_name} must be a local date or datetime in ISO format."
        )

    try:
        if len(value) == 10:
            parsed_date = date.fromisoformat(value)
            if parsed_date.isoformat() != value:
                raise ValueError
            return datetime.combine(parsed_date, datetime.min.time())

        parsed_datetime = datetime.fromisoformat(value)
    except ValueError as error:
        raise ValueError(
            f"{field_name} must be a local date or datetime in ISO format."
        ) from error

    if parsed_datetime.tzinfo is not None:
        raise ValueError(
            f"{field_name} must not include a timezone offset; "
            "use the configured application timezone."
        )

    return parsed_datetime


def format_display_datetime(value, include_time=True):
    if value is None:
        return ""
    if isinstance(value, datetime):
        if include_time:
            return value.strftime("%m/%d/%Y %H:%M:%S")
        return value.strftime("%m/%d/%Y")
    if isinstance(value, date):
        return value.strftime("%m/%d/%Y")
    if not isinstance(value, str):
        raise TypeError("Date values must be date, datetime, string, or None.")

    parsed = parse_local_datetime(value, "date value")
    if include_time:
        return parsed.strftime("%m/%d/%Y %H:%M:%S")
    return parsed.strftime("%m/%d/%Y")
