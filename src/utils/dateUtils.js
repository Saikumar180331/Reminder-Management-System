export const DISPLAY_TIME_ZONE = "America/New_York";

function dateParts(value) {
  if (value instanceof Date) {
    if (Number.isNaN(value.getTime())) {
      return null;
    }

    return {
      year: value.getFullYear(),
      month: value.getMonth() + 1,
      day: value.getDate()
    };
  }

  if (typeof value !== "string") {
    return null;
  }

  const match = /^(\d{4})-(\d{2})-(\d{2})(?:$|[T ])/.exec(value);
  if (!match) {
    return null;
  }

  const [, yearText, monthText, dayText] = match;
  const year = Number(yearText);
  const month = Number(monthText);
  const day = Number(dayText);
  const leapYear = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  const monthLengths = [
    31,
    leapYear ? 29 : 28,
    31,
    30,
    31,
    30,
    31,
    31,
    30,
    31,
    30,
    31
  ];

  if (year < 1 || month < 1 || month > 12 || day < 1 || day > monthLengths[month - 1]) {
    return null;
  }

  return { year, month, day };
}

export function isValidDateKey(value) {
  return typeof value === "string" && /^\d{4}-\d{2}-\d{2}$/.test(value) && dateParts(value) !== null;
}

export function normalizeDateInput(value) {
  if (typeof value !== "string") {
    return null;
  }

  const trimmed = value.trim();
  if (isValidDateKey(trimmed)) {
    return trimmed;
  }

  const match = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(trimmed);
  if (!match) {
    return null;
  }

  const [, month, day, year] = match;
  const normalized = `${year}-${month.padStart(2, "0")}-${day.padStart(2, "0")}`;
  return isValidDateKey(normalized) ? normalized : null;
}

export function formatDisplayDate(value, fallback = "-") {
  const parts = dateParts(value);
  if (!parts) {
    return fallback;
  }

  const month = String(parts.month).padStart(2, "0");
  const day = String(parts.day).padStart(2, "0");
  return `${month}/${day}/${String(parts.year).padStart(4, "0")}`;
}

function dateTimeParts(value, timeZone) {
  if (value instanceof Date) {
    if (Number.isNaN(value.getTime())) {
      return null;
    }

    if (timeZone) {
      return {
        ...Object.fromEntries(
        new Intl.DateTimeFormat("en-US", {
          timeZone,
          year: "numeric",
          month: "2-digit",
          day: "2-digit",
          hour: "2-digit",
          minute: "2-digit",
          second: "2-digit",
          hourCycle: "h23"
        }).formatToParts(value)
          .filter(part => part.type !== "literal")
          .map(part => [part.type, Number(part.value)])
        ),
        hasTime: true
      };
    }

    return {
      year: value.getFullYear(),
      month: value.getMonth() + 1,
      day: value.getDate(),
      hour: value.getHours(),
      minute: value.getMinutes(),
      second: value.getSeconds(),
      hasTime: true
    };
  }

  if (typeof value !== "string") {
    return null;
  }

  const localMatch = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.\d{1,6})?)?)?$/.exec(value);
  if (localMatch) {
    const [, yearText, monthText, dayText, hourText, minuteText, secondText] = localMatch;
    const hasTime = hourText !== undefined;
    const parts = {
      year: Number(yearText),
      month: Number(monthText),
      day: Number(dayText),
      hour: Number(hourText || 0),
      minute: Number(minuteText || 0),
      second: Number(secondText || 0),
      hasTime
    };
    const key = `${yearText}-${monthText}-${dayText}`;
    if (
      !isValidDateKey(key)
      || parts.hour > 23
      || parts.minute > 59
      || parts.second > 59
    ) {
      return null;
    }
    return parts;
  }

  const awareMatch = /^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2}))$/.exec(value);
  if (!awareMatch) {
    return null;
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return null;
  }
  if (!timeZone) {
    const wall = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})/.exec(value);
    return {
      year: Number(wall[1]),
      month: Number(wall[2]),
      day: Number(wall[3]),
      hour: Number(wall[4]),
      minute: Number(wall[5]),
      second: Number(wall[6])
    };
  }
  return dateTimeParts(parsed, timeZone);
}

function pad(value) {
  return String(value).padStart(2, "0");
}

function getZonedParts(value, timeZone) {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23"
  }).formatToParts(value);
  return Object.fromEntries(
    parts
      .filter(part => part.type !== "literal")
      .map(part => [part.type, Number(part.value)])
  );
}

function localDateTimeToInstant(parts, timeZone) {
  const target = Date.UTC(
    parts.year,
    parts.month - 1,
    parts.day,
    parts.hour,
    parts.minute,
    parts.second
  );
  let timestamp = target;

  try {
    for (let attempt = 0; attempt < 4; attempt += 1) {
      const zonedParts = getZonedParts(new Date(timestamp), timeZone);
      const represented = Date.UTC(
        zonedParts.year,
        zonedParts.month - 1,
        zonedParts.day,
        zonedParts.hour,
        zonedParts.minute,
        zonedParts.second
      );
      const correction = target - represented;
      if (correction === 0) {
        return new Date(timestamp);
      }
      timestamp += correction;
    }
  } catch {
    return null;
  }

  return null;
}

export function formatDisplayDateTime(
  value,
  fallback = "-",
  sourceTimeZone = DISPLAY_TIME_ZONE
) {
  let parts;
  if (value instanceof Date) {
    parts = dateTimeParts(value, DISPLAY_TIME_ZONE);
  } else if (typeof value === "string" && /[+-]\d{2}:\d{2}$|Z$/i.test(value)) {
    parts = dateTimeParts(value, DISPLAY_TIME_ZONE);
  } else {
    parts = dateTimeParts(value);
    if (parts?.hasTime && sourceTimeZone !== DISPLAY_TIME_ZONE) {
      const instant = localDateTimeToInstant(parts, sourceTimeZone);
      parts = instant ? dateTimeParts(instant, DISPLAY_TIME_ZONE) : null;
    }
  }
  if (!parts) {
    return fallback;
  }
  const date = `${pad(parts.month)}/${pad(parts.day)}/${String(parts.year).padStart(4, "0")}`;
  return parts.hasTime
    ? `${date} ${pad(parts.hour)}:${pad(parts.minute)}:${pad(parts.second)}`
    : date;
}

export function normalizeDateTimeInput(value) {
  if (typeof value !== "string") {
    return null;
  }
  const trimmed = value.trim();
  if (/(?:Z|[+-]\d{2}:\d{2})$/i.test(trimmed)) {
    return null;
  }
  const parts = dateTimeParts(trimmed);
  if (!parts) {
    const usDateMatch = /^(\d{1,2})\/(\d{1,2})\/(\d{4})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?$/.exec(trimmed);
    if (!usDateMatch) {
      return null;
    }
    const [, month, day, year, hour = "0", minute = "0", second = "0"] = usDateMatch;
    const dateKey = `${year}-${month.padStart(2, "0")}-${day.padStart(2, "0")}`;
    const timeParts = [Number(hour), Number(minute), Number(second)];
    if (
      !isValidDateKey(dateKey)
      || timeParts[0] > 23
      || timeParts[1] > 59
      || timeParts[2] > 59
    ) {
      return null;
    }
    return `${dateKey}T${pad(timeParts[0])}:${pad(timeParts[1])}:${pad(timeParts[2])}`;
  }
  return `${String(parts.year).padStart(4, "0")}-${pad(parts.month)}-${pad(parts.day)}T${pad(parts.hour)}:${pad(parts.minute)}:${pad(parts.second)}`;
}

export function getDateTimeInputValue(value, timeZone) {
  const parts = dateTimeParts(value, timeZone);
  if (!parts) {
    return "";
  }
  return `${String(parts.year).padStart(4, "0")}-${pad(parts.month)}-${pad(parts.day)}T${pad(parts.hour)}:${pad(parts.minute)}:${pad(parts.second)}`;
}

export function getDateTimeWallClockEpoch(value) {
  const parts = dateTimeParts(value);
  if (!parts) {
    return null;
  }
  return Date.UTC(
    parts.year,
    parts.month - 1,
    parts.day,
    parts.hour,
    parts.minute,
    parts.second
  );
}

export function getZonedDateTimeInputValue(value = new Date(), timeZone = "UTC") {
  return getDateTimeInputValue(value, timeZone);
}

export function parseDateTimeLocal(value) {
  const normalized = normalizeDateTimeInput(value);
  if (!normalized) {
    return null;
  }
  const [dateKey, timeKey] = normalized.split("T");
  const [year, month, day] = dateKey.split("-").map(Number);
  const [hour, minute, second] = timeKey.split(":").map(Number);
  const parsed = new Date(year, month - 1, day, hour, minute, second);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

export function formatDatesInText(value, sourceTimeZone = DISPLAY_TIME_ZONE) {
  if (typeof value !== "string") {
    return value;
  }

  return value.replace(
    /\b\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})?)?\b/g,
    dateTime => /[T ]/.test(dateTime)
      ? formatDisplayDateTime(dateTime, dateTime, sourceTimeZone)
      : (isValidDateKey(dateTime) ? formatDisplayDate(dateTime) : dateTime)
  );
}
