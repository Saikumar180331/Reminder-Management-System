import { apiFetch } from "./apiClient";
import {
  SETTINGS_STORAGE_KEY,
  SETTINGS_UPDATED_EVENT
} from "../utils/settingsUtils";

const SETTINGS_URL = "/api/settings";

async function request(path, options) {
  const response = await apiFetch(`${SETTINGS_URL}${path}`, options);
  const result = await response.json().catch(() => null);
  if (!response.ok || result?.success !== true) {
    throw new Error(
      result?.message || `Settings request failed (HTTP ${response.status}).`
    );
  }
  return result;
}

function jsonOptions(method, body) {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body)
  };
}

function mapGeneral(settings) {
  return {
    organizationName: settings.organization_name || "",
    timezone: settings.timezone,
    dateFormat: "MM/DD/YYYY",
    language: settings.language,
    weekStartsOn: settings.week_starts_on
  };
}

function mapNotifications(settings) {
  return {
    emailEnabled: settings.email_enabled,
    inAppEnabled: settings.in_app_enabled,
    browserEnabled: settings.browser_enabled,
    dailyDigest: settings.daily_digest
  };
}

function mapReminders(settings) {
  const supportedRuleCodes = new Set([
    "3_MONTHS",
    "2_MONTHS",
    "1_MONTH",
    "DAILY",
    "EXPIRY_DAY"
  ]);
  return {
    enabled: settings.reminders_enabled,
    includeExpired: settings.include_expired,
    daysBefore: settings.default_reminder_days,
    rules: settings.rules.filter(rule => supportedRuleCodes.has(rule.rule_code)).map(rule => ({
      ruleCode: rule.rule_code,
      name: rule.name,
      intervalUnit: rule.interval_unit,
      intervalValue: rule.interval_value,
      enabled: rule.enabled
    }))
  };
}

function mapReminderRule(rule) {
  return {
    id: rule.rule_code,
    ruleCode: rule.rule_code,
    name: rule.name,
    intervalUnit: rule.interval_unit,
    intervalValue: rule.interval_value,
    enabled: rule.enabled
  };
}

function mapPreferences(preferences) {
  return {
    account: { displayName: preferences.display_name || "" },
    appearance: {
      theme: preferences.theme || "system",
      compactMode: preferences.compact_mode
    }
  };
}

function mapScheduler(settings) {
  return {
    enabled: settings.enabled,
    stopAllMessages: settings.stop_all_messages,
    lastExecutionAt: settings.last_execution_at
  };
}

function mapTemplate(template) {
  return {
    id: template.id,
    channel: template.channel,
    name: template.name,
    subject: template.subject || "",
    body: template.body,
    enabled: template.enabled,
    updatedAt: template.updated_at
  };
}

export async function getSettingsSnapshot() {
  const [
    generalResponse,
    notificationResponse,
    reminderResponse,
    preferenceResponse,
    schedulerResponse
  ] = await Promise.all([
    request("/general"),
    request("/notifications"),
    request("/reminders"),
    request("/admin-preferences"),
    request("/scheduler")
  ]);
  const preferences = mapPreferences(preferenceResponse.preferences);

  return {
    general: mapGeneral(generalResponse.settings),
    notifications: mapNotifications(notificationResponse.settings),
    reminders: mapReminders(reminderResponse.settings),
    ...preferences,
    scheduler: mapScheduler(schedulerResponse.settings)
  };
}

export async function saveGeneralSettings(settings) {
  const result = await request(
    "/general",
    jsonOptions("PUT", {
      organization_name: settings.organizationName,
      timezone: settings.timezone,
      date_format: settings.dateFormat,
      language: settings.language,
      week_starts_on: settings.weekStartsOn
    })
  );
  return mapGeneral(result.settings);
}

export async function saveNotificationSettings(settings) {
  const result = await request(
    "/notifications",
    jsonOptions("PUT", {
      email_enabled: settings.emailEnabled,
      in_app_enabled: settings.inAppEnabled,
      browser_enabled: settings.browserEnabled,
      daily_digest: settings.dailyDigest
    })
  );
  return mapNotifications(result.settings);
}

export async function saveReminderSettings(settings) {
  const result = await request(
    "/reminders",
    jsonOptions("PUT", {
      reminders_enabled: settings.enabled,
      include_expired: settings.includeExpired,
      default_reminder_days: settings.daysBefore,
      rules: settings.rules.map(rule => ({
        rule_code: rule.ruleCode,
        enabled: rule.enabled
      }))
    })
  );
  return mapReminders(result.settings);
}

export async function getReminderRules() {
  const result = await request("/reminders");
  const supportedRuleCodes = new Set([
    "3_MONTHS",
    "2_MONTHS",
    "1_MONTH",
    "DAILY",
    "EXPIRY_DAY"
  ]);
  return result.settings.rules
    .filter(rule => supportedRuleCodes.has(rule.rule_code))
    .map(mapReminderRule);
}

export async function createReminderRule(rule) {
  const result = await request(
    "/reminder-rules",
    jsonOptions("POST", {
      name: rule.name,
      interval_unit: rule.intervalUnit,
      interval_value: rule.intervalValue,
      enabled: rule.enabled
    })
  );
  return mapReminderRule(result.rule);
}

export async function updateReminderRule(ruleCode, rule) {
  const result = await request(
    `/reminder-rules/${encodeURIComponent(ruleCode)}`,
    jsonOptions("PUT", {
      name: rule.name,
      interval_unit: rule.intervalUnit,
      interval_value: rule.intervalValue,
      enabled: rule.enabled
    })
  );
  return mapReminderRule(result.rule);
}

export async function deleteReminderRule(ruleCode) {
  await request(
    `/reminder-rules/${encodeURIComponent(ruleCode)}`,
    { method: "DELETE" }
  );
}

export async function saveAdminPreferences(settings) {
  const payload = {};
  if (Object.hasOwn(settings, "displayName")) {
    payload.display_name = settings.displayName;
  }
  if (Object.hasOwn(settings, "theme")) {
    payload.theme = settings.theme;
  }
  if (Object.hasOwn(settings, "compactMode")) {
    payload.compact_mode = settings.compactMode;
  }
  const result = await request(
    "/admin-preferences",
    jsonOptions("PUT", payload)
  );
  return mapPreferences(result.preferences);
}

export async function saveSchedulerSettings(settings) {
  const result = await request(
    "/scheduler",
    jsonOptions("PUT", {
      enabled: settings.enabled,
      stop_all_messages: settings.stopAllMessages
    })
  );
  return mapScheduler(result.settings);
}

export async function getNotificationTemplates() {
  const result = await request("/notification-templates");
  return result.templates.map(mapTemplate);
}

export async function getNotificationTemplate(channel) {
  const result = await request(`/notification-templates/${encodeURIComponent(channel)}`);
  return mapTemplate(result.template);
}

export async function saveNotificationTemplate(channel, template) {
  const payload = {
    name: template.name,
    body: template.body,
    enabled: template.enabled
  };
  if (channel === "email") {
    payload.subject = template.subject;
  }
  const result = await request(
    `/notification-templates/${encodeURIComponent(channel)}`,
    jsonOptions("PUT", payload)
  );
  return mapTemplate(result.template);
}

export function writeSettingsCompatibilityCache(settings) {
  const cache = {
    general: settings.general,
    notifications: settings.notifications,
    reminders: settings.reminders,
    account: settings.account,
    appearance: settings.appearance,
    scheduler: settings.scheduler
  };
  localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(cache));
  window.dispatchEvent(
    new CustomEvent(SETTINGS_UPDATED_EVENT, { detail: cache })
  );
}
