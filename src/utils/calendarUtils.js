import {
  eachDayOfInterval,
  endOfMonth,
  endOfWeek,
  isValid,
  parseISO,
  startOfMonth,
  startOfWeek
} from "date-fns";
import {
  formatDisplayDate,
  formatDisplayDateTime,
  getDateTimeWallClockEpoch,
  getZonedDateTimeInputValue,
  normalizeDateTimeInput
} from "./dateUtils";

export function getItemExpiryDate(value) {
  if (!value || typeof value !== "string") {
    return null;
  }

  const dateTimeValue = normalizeDateTimeInput(value);
  if (!dateTimeValue) return null;
  const parsedDate = parseISO(dateTimeValue.slice(0, 10));
  return parsedDate && isValid(parsedDate) ? parsedDate : null;
}

export function getCalendarNow(timeZone) {
  if (!timeZone) return null;
  const nowValue = getZonedDateTimeInputValue(new Date(), timeZone);
  return getItemExpiryDate(nowValue);
}

export function getCalendarToday(timeZone) {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit"
  }).formatToParts(new Date());
  const values = Object.fromEntries(
    parts
      .filter(part => part.type !== "literal")
      .map(part => [part.type, Number(part.value)])
  );
  return new Date(values.year, values.month - 1, values.day);
}

export function getItemStatus(expiryDate, timeZone) {
  const expiryDateTime = normalizeDateTimeInput(expiryDate);
  const nowDateTime = timeZone
    ? getZonedDateTimeInputValue(new Date(), timeZone)
    : null;
  if (!expiryDateTime || !nowDateTime) return "Unknown";
  if (expiryDateTime < nowDateTime) return "Expired";

  const expiryTime = getDateTimeWallClockEpoch(expiryDateTime);
  const nowTime = getDateTimeWallClockEpoch(nowDateTime);
  const daysRemaining = Math.ceil((expiryTime - nowTime) / 86400000);
  if (expiryDateTime.slice(0, 10) === nowDateTime.slice(0, 10)) {
    return "Expiring Today";
  }

  if (daysRemaining <= 7) return "Expiring Soon";
  if (daysRemaining <= 30) return "Upcoming";
  return "Active";
}

export function formatCalendarDate(value) {
  const date = value instanceof Date ? value : getItemExpiryDate(value);
  return formatDisplayDate(date);
}

export function formatCalendarDateTime(value, sourceTimeZone) {
  return formatDisplayDateTime(value, "-", sourceTimeZone);
}

export function getMonthDays(month, weekStartsOn = "Sunday") {
  const weekStartsOnValue = weekStartsOn === "Monday" ? 1 : 0;
  const monthStart = startOfMonth(month);
  const monthEnd = endOfMonth(month);

  return eachDayOfInterval({
    start: startOfWeek(monthStart, { weekStartsOn: weekStartsOnValue }),
    end: endOfWeek(monthEnd, { weekStartsOn: weekStartsOnValue })
  });
}
