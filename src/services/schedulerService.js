import { apiFetch } from "./apiClient";
import {
  DISPLAY_TIME_ZONE,
  formatDisplayDateTime,
  normalizeDateTimeInput
} from "../utils/dateUtils";
import {
  createReminderRule as createSettingsReminderRule,
  deleteReminderRule as deleteSettingsReminderRule,
  getReminderRules,
  saveSchedulerSettings as saveSettingsScheduler,
  updateReminderRule as updateSettingsReminderRule
} from "./settingsApiService";

export const SCHEDULER_UPDATED_EVENT = "rms-scheduler-updated";
export const DEFAULT_TIME_ZONE = "America/New_York";

async function request(path, options) {
  const response = await apiFetch(path, options);
  const result = await response.json().catch(() => null);
  if (!response.ok || result?.success !== true) {
    throw new Error(
      result?.message || `Scheduler request failed (HTTP ${response.status}).`
    );
  }
  return result;
}

function emitUpdated() {
  window.dispatchEvent(new Event(SCHEDULER_UPDATED_EVENT));
}

function toQuery(filters = {}) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== null && value !== "") {
      params.set(key, String(value));
    }
  }
  return params.toString();
}

function mapSettings(status) {
  return {
    active: status.enabled,
    timezone: status.timezone || DISPLAY_TIME_ZONE,
    lastExecution: status.last_execution_at,
    executionMode: status.execution_mode || "continuous",
    pollIntervalSeconds: status.poll_interval_seconds || 30,
    backgroundSchedulerEnabled: Boolean(status.background_scheduler_enabled),
    slackDeliveryEnabled: Boolean(status.slack_delivery_enabled)
  };
}

export async function getSchedulerState() {
  const [statusResponse, historyResponse] = await Promise.all([
    request("/api/scheduler/status"),
    getSchedulerHistory({ page: 1, page_size: 1 }).catch(() => ({ records: [] }))
  ]);
  const status = statusResponse.status;
  return {
    settings: mapSettings(status),
    notificationsPaused: status.stop_all_messages,
    executionHistory: Array.isArray(historyResponse.records)
      ? historyResponse.records
      : [],
  };
}

export async function getSchedulerHistory(filters = {}) {
  return request(`/api/scheduler/history?${toQuery({
    page: filters.page || 1,
    page_size: filters.pageSize || filters.page_size || 10,
    start_date: filters.startDate || filters.start_date,
    end_date: filters.endDate || filters.end_date,
    status: filters.status,
    search: filters.search
  })}`);
}

export async function getSchedulerRun(id) {
  const result = await request(
    `/api/scheduler/history/${encodeURIComponent(String(id))}`
  );
  return result.execution;
}

export async function getUpcomingReminders(filters = {}) {
  return request(`/api/scheduler/upcoming?${toQuery({
    page: filters.page || 1,
    page_size: filters.pageSize || filters.page_size || 10,
    start_date: filters.startDate || filters.start_date,
    end_date: filters.endDate || filters.end_date,
    channel: filters.channel && filters.channel !== "All" ? filters.channel : "",
    search: filters.search
  })}`);
}

export async function getUpcomingReminder(itemId, ruleId) {
  const result = await request(
    `/api/scheduler/upcoming/${encodeURIComponent(String(itemId))}/${encodeURIComponent(ruleId)}`
  );
  return result.reminder;
}

export async function runScheduler() {
  const result = await request("/api/scheduler/run", { method: "POST" });
  emitUpdated();
  return result;
}

export async function runSlackReminders() {
  const result = await request("/api/scheduler/run-slack", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ confirm: true })
  });
  emitUpdated();
  return result;
}

export async function saveSchedulerConfiguration(settings) {
  const current = await request("/api/scheduler/status");
  const existing = current.status;
  await saveSettingsScheduler({
    enabled: settings.active ?? existing.enabled,
    stopAllMessages: settings.notificationsPaused ?? existing.stop_all_messages
  });
  emitUpdated();
  return getSchedulerState();
}

export async function saveSchedulerSettings(settings) {
  return saveSchedulerConfiguration(settings);
}

export async function setNotificationsPaused(paused) {
  return saveSchedulerConfiguration({ notificationsPaused: Boolean(paused) });
}

export async function getReminderRule(ruleCode) {
  const rules = await getReminderRules();
  return rules.find(rule => rule.id === String(ruleCode)) || null;
}

export async function addReminderRule(values) {
  const result = await createSettingsReminderRule(values);
  emitUpdated();
  return result;
}

export async function updateReminderRule(id, values) {
  const result = await updateSettingsReminderRule(id, values);
  emitUpdated();
  return result;
}

export async function setReminderRuleEnabled(id, enabled) {
  const rule = await getReminderRule(id);
  if (!rule) {
    throw new Error("Reminder rule not found.");
  }
  return updateReminderRule(id, { ...rule, enabled: Boolean(enabled) });
}

export async function deleteReminderRule(id) {
  await deleteSettingsReminderRule(id);
  emitUpdated();
}

export function getDateKeyInTimeZone(value = new Date(), timeZone = DEFAULT_TIME_ZONE) {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit"
  }).formatToParts(value);
  const values = Object.fromEntries(parts.map(part => [part.type, part.value]));
  return `${values.year}-${values.month}-${values.day}`;
}

export function formatSchedulerDateTime(value, sourceTimeZone = DISPLAY_TIME_ZONE) {
  if (!value) {
    return "Not scheduled";
  }
  return formatDisplayDateTime(value, "Invalid date", sourceTimeZone);
}

function parseLocalDateTime(value) {
  const normalized = normalizeDateTimeInput(value);
  if (!normalized) {
    return null;
  }
  const [dateKey, timeKey] = normalized.split("T");
  const [year, month, day] = dateKey.split("-").map(Number);
  const [hour, minute, second] = timeKey.split(":").map(Number);
  return {
    date: new Date(Date.UTC(year, month - 1, day, hour, minute, second)),
    hasTime: /[T ]\d{2}:\d{2}/.test(String(value))
  };
}

export function getRuleScheduledDate(expiryDate, rule) {
  const parsed = parseLocalDateTime(expiryDate);
  if (!parsed) {
    return null;
  }
  const { date } = parsed;
  if (rule.intervalUnit === "months") {
    const monthIndex = date.getUTCMonth() - Number(rule.intervalValue);
    const year = date.getUTCFullYear() + Math.floor(monthIndex / 12);
    const month = ((monthIndex % 12) + 12) % 12;
    const lastDay = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
    date.setUTCFullYear(year, month, Math.min(date.getUTCDate(), lastDay));
  } else {
    date.setUTCDate(date.getUTCDate() - Number(rule.intervalValue));
  }
  const result = date.toISOString();
  return parsed.hasTime ? result.slice(0, 19) : result.slice(0, 10);
}

export function formatRuleInterval(rule) {
  if (rule.ruleCode === "DAILY") {
    return "Daily Reminder";
  }
  if (rule.intervalUnit === "months") {
    return `${rule.intervalValue} ${Number(rule.intervalValue) === 1 ? "Month" : "Months"} Before`;
  }
  if (Number(rule.intervalValue) === 0) {
    return "On Expiry Date";
  }
  return `${rule.intervalValue} ${Number(rule.intervalValue) === 1 ? "Day" : "Days"} Before`;
}

