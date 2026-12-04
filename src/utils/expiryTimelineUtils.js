import { SETTINGS_STORAGE_KEY } from "./settingsUtils.js";
import {
  DISPLAY_TIME_ZONE,
  formatDisplayDateTime,
  getDateTimeInputValue,
  normalizeDateTimeInput
} from "./dateUtils.js";

export const EXPIRY_TIMELINE_CATEGORIES = [
  { id: "six-months", title: "Expiring in 6 Months", months: 6, color: "blue", priority: "Low" },
  { id: "five-months", title: "Expiring in 5 Months", months: 5, color: "indigo", priority: "Low" },
  { id: "four-months", title: "Expiring in 4 Months", months: 4, color: "violet", priority: "Low" },
  { id: "three-months", title: "Expiring in 3 Months", months: 3, color: "cyan", priority: "Medium" },
  { id: "two-months", title: "Expiring in 2 Months", months: 2, color: "amber", priority: "Medium" },
  { id: "one-month", title: "Expiring in 1 Month", months: 1, color: "orange", priority: "High" },
  { id: "fourteen-days", title: "Expiring in 14 Days", days: 14, color: "rose", priority: "High" },
  { id: "tomorrow", title: "Expiring Tomorrow (1 Day Before)", days: 1, color: "red", priority: "Critical" },
  { id: "today", title: "Expiring Today (Expiry Date)", days: 0, color: "slate", priority: "Critical" }
];

const DAY_MS = 24 * 60 * 60 * 1000;
const COMPLETED_STATUSES = new Set([
  "complete",
  "completed",
  "done",
  "closed",
  "paid",
  "renewed",
  "cancelled",
  "canceled",
  "archived",
  "deleted",
  "inactive",
  "deactivated"
]);

function parseDateKey(value) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(value || ""));
  if (!match) {
    return null;
  }

  const [, year, month, day] = match;
  const date = new Date(Date.UTC(Number(year), Number(month) - 1, Number(day)));
  return date.toISOString().slice(0, 10) === value ? date : null;
}

function formatDateKey(date) {
  return date.toISOString().slice(0, 10);
}

function expiryDateTimeToEpoch(value) {
  const [dateKey, timeKey] = value.split("T");
  const [year, month, day] = dateKey.split("-").map(Number);
  const [hour, minute, second] = timeKey.split(":").map(Number);
  return Date.UTC(year, month - 1, day, hour, minute, second);
}

function addCalendarMonths(dateKey, monthCount) {
  const date = parseDateKey(dateKey);
  if (!date) {
    return null;
  }

  const monthIndex = date.getUTCMonth() + monthCount;
  const year = date.getUTCFullYear() + Math.floor(monthIndex / 12);
  const month = ((monthIndex % 12) + 12) % 12;
  const finalDay = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  const day = Math.min(date.getUTCDate(), finalDay);

  return formatDateKey(new Date(Date.UTC(year, month, day)));
}

function addCalendarDays(dateKey, dayCount) {
  const date = parseDateKey(dateKey);
  if (!date) {
    return null;
  }

  date.setUTCDate(date.getUTCDate() + dayCount);
  return formatDateKey(date);
}

function getDateInTimeZone(date, timeZone) {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit"
  }).formatToParts(date);
  const values = Object.fromEntries(parts.map(part => [part.type, part.value]));
  return `${values.year}-${values.month}-${values.day}`;
}

export function getConfiguredTimeZone() {
  try {
    const savedSettings = localStorage.getItem(SETTINGS_STORAGE_KEY);
    if (!savedSettings) {
      return "UTC";
    }

    const settings = JSON.parse(savedSettings);
    const timeZone = settings?.general?.timezone || "UTC";
    new Intl.DateTimeFormat("en-US", { timeZone }).format();
    return timeZone;
  } catch (error) {
    console.error("Unable to read the configured expiry timeline timezone:", error);
    return "UTC";
  }
}

export function isExcludedTimelineItem(item) {
  const statuses = [
    item.status,
    item.lifecycle_status,
    item.completion_status,
    item.payment_status,
    typeof item.completed === "string" ? item.completed : "",
    typeof item.deleted === "string" ? item.deleted : ""
  ].map(value => String(value || "").trim().toLowerCase());
  const excludedFlags = [
    item.deleted,
    item.is_deleted,
    item.isDeleted,
    item.is_completed,
    item.isCompleted,
    item.completed,
    item.is_active === false,
    item.isActive === false,
    item.active === false,
    item.is_archived,
    item.isArchived,
    item.is_paid,
    item.isPaid,
    item.paid,
    item.is_renewed,
    item.isRenewed,
    item.renewed,
    item.is_closed,
    item.isClosed,
    item.closed
  ];

  return (
    statuses.some(status => COMPLETED_STATUSES.has(status)) ||
    excludedFlags.some(value => value === true || value === 1 || value === "true") ||
    Boolean(
      item.deleted_at ||
      item.deletedAt ||
      item.completed_at ||
      item.completedAt ||
      item.archived_at ||
      item.archivedAt
    )
  );
}

function getTimelineCategory(expiryDateTime, today, todayTime) {
  const expiryDate = expiryDateTime.slice(0, 10);
  if (expiryDate === today) {
    return "today";
  }
  if (expiryDate === addCalendarDays(today, 1)) {
    return "tomorrow";
  }
  if (expiryDateTime <= `${addCalendarDays(today, 14)}${todayTime}`) {
    return "fourteen-days";
  }

  for (let months = 1; months <= 6; months += 1) {
    const lowerBoundary = months === 1
      ? `${addCalendarDays(today, 14)}${todayTime}`
      : `${addCalendarMonths(today, months - 1)}${todayTime}`;
    const upperBoundary = `${addCalendarMonths(today, months)}${todayTime}`;

    if (expiryDateTime > lowerBoundary && expiryDateTime <= upperBoundary) {
      return [
        null,
        "one-month",
        "two-months",
        "three-months",
        "four-months",
        "five-months",
        "six-months"
      ][months];
    }
  }

  return null;
}

function getUniqueItemId(item) {
  const value = item.item_id || item.id;
  return value === undefined || value === null || String(value).trim() === ""
    ? ""
    : String(value).trim();
}

export function classifyExpiringItems(items, {
  now = new Date(),
  timeZone = getConfiguredTimeZone()
} = {}) {
  if (!Array.isArray(items)) {
    throw new Error("Expiry timeline requires a valid item list.");
  }

  const today = getDateInTimeZone(now, timeZone);
  const nowDateTime = getDateTimeInputValue(now, timeZone);
  const todayTime = nowDateTime.slice(10);
  const threeMonthBoundary = `${addCalendarMonths(today, 3)}${todayTime}`;
  const buckets = Object.fromEntries(
    EXPIRY_TIMELINE_CATEGORIES.map(category => [category.id, []])
  );
  const seenItemIds = new Set();
  const duplicateIds = new Set();
  let invalidItemIdCount = 0;
  let invalidExpiryDateCount = 0;

  for (const item of items) {
    if (!item || typeof item !== "object" || Array.isArray(item)) {
      invalidItemIdCount += 1;
      continue;
    }

    const itemId = getUniqueItemId(item);
    if (!itemId) {
      invalidItemIdCount += 1;
      continue;
    }
    if (seenItemIds.has(itemId)) {
      duplicateIds.add(itemId);
      continue;
    }
    seenItemIds.add(itemId);

    if (isExcludedTimelineItem(item)) {
      continue;
    }

    const expiryDateTime = normalizeDateTimeInput(item.expiry_date);
    if (!expiryDateTime) {
      invalidExpiryDateCount += 1;
      continue;
    }

    const expiryDate = expiryDateTime.slice(0, 10);
    if (!parseDateKey(expiryDate)) {
      invalidExpiryDateCount += 1;
      continue;
    }

    const expiryTime = expiryDateTimeToEpoch(expiryDateTime);
    const nowTime = expiryDateTimeToEpoch(nowDateTime);
    if (expiryTime < nowTime) {
      continue;
    }
    const remainingDays = Math.ceil((expiryTime - nowTime) / DAY_MS);
    const categoryId = getTimelineCategory(
      expiryDateTime,
      today,
      todayTime
    );
    if (!categoryId) {
      continue;
    }

    const category = EXPIRY_TIMELINE_CATEGORIES.find(
      entry => entry.id === categoryId
    );
    buckets[categoryId].push({
      ...item,
      timelineItemId: itemId,
      categoryId,
      remainingDays,
      expiryDateTime,
      priority: category.priority
    });
  }

  for (const category of EXPIRY_TIMELINE_CATEGORIES) {
    buckets[category.id].sort((first, second) =>
      first.expiry_date.localeCompare(second.expiry_date) ||
      String(first.item_name || "").localeCompare(String(second.item_name || ""))
    );
  }

  const categorizedItems = EXPIRY_TIMELINE_CATEGORIES.flatMap(
    category => buckets[category.id]
  );

  const totalExpiringWithin = days => categorizedItems.filter(
    item => item.remainingDays <= days
  ).length;

  return {
    today,
    timeZone,
    categories: EXPIRY_TIMELINE_CATEGORIES.map(category => ({
      ...category,
      items: buckets[category.id],
      count: buckets[category.id].length
    })),
    categorizedItems,
    duplicateIds: [...duplicateIds],
    invalidItemIdCount,
    invalidExpiryDateCount,
    uniqueItemCount: seenItemIds.size,
    summary: {
      totalUpcomingExpirations: categorizedItems.length,
      expiringWithin30Days: totalExpiringWithin(30),
      expiringWithin3Months: categorizedItems.filter(
        item => item.expiryDateTime <= threeMonthBoundary
      ).length,
      expiringToday: buckets.today.length
    }
  };
}

export function formatTimelineDate(dateKey, sourceTimeZone = DISPLAY_TIME_ZONE) {
  return formatDisplayDateTime(dateKey, "Invalid date", sourceTimeZone);
}

export function getTimelineItemStatus(remainingDays, categoryId) {
  if (categoryId === "today") {
    return "Expiring Today";
  }
  if (categoryId === "tomorrow") {
    return "Expiring Tomorrow";
  }
  if (remainingDays <= 14) {
    return "Expiring Soon";
  }
  if (remainingDays <= 30) {
    return "Upcoming";
  }
  return "Active";
}
