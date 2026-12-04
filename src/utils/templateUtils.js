import { getOrganizationName } from "./settingsUtils";
import { DISPLAY_TIME_ZONE, formatDisplayDateTime } from "./dateUtils";

export const NOTIFICATION_TEMPLATES_STORAGE_KEY = "rms_notification_templates";
export const NOTIFICATION_TEMPLATES_UPDATED_EVENT = "rms-notification-templates-updated";

export const SUPPORTED_TEMPLATE_PLACEHOLDERS = [
  {
    key: "employee_name",
    placeholder: "{employee_name}",
    description: "Employee's name",
    source: "Employees Module"
  },
  {
    key: "employee_email",
    placeholder: "{employee_email}",
    description: "Employee's email address",
    source: "Employees Module"
  },
  {
    key: "item_name",
    placeholder: "{item_name}",
    description: "Expiring item name",
    source: "Items Module"
  },
  {
    key: "expiry_date",
    placeholder: "{expiry_date}",
    description: "Item expiry date",
    source: "Items Module"
  },
  {
    key: "reminder_interval",
    placeholder: "{reminder_interval}",
    description: "Due reminder interval",
    source: "Scheduler Module"
  },
  {
    key: "company_name",
    placeholder: "{company_name}",
    description: "Company name",
    source: "Items Module"
  }
];

export const DEFAULT_NOTIFICATION_TEMPLATES = {
  email: {
    name: "Email Template",
    enabled: true,
    subject: "Reminder: Your {item_name} is expiring soon",
    body: `Dear {employee_name},

This is a reminder that your {item_name} is approaching its expiry date.

- Item: {item_name}
- Expiry Date: {expiry_date}
- Reminder: {reminder_interval}
Please take the necessary action before the expiry date.

Regards,

{company_name}`
  },
  sms: {
    name: "SMS Template",
    enabled: true,
    subject: "",
    body: "Hello {employee_name}, your {item_name} will expire on {expiry_date}. Please renew it before the expiry date. Reminder: {reminder_interval}. – {company_name}"
  },
  slack: {
    name: "Slack Template",
    enabled: true,
    subject: "",
    body: `Hello Team,

🏢 *Company Name:* {company_name}

📢 *Subject:* This is a reminder that your {item_name} is approaching its expiry date.

📦 *Item:* {item_name}

📅 *Expiry Date:* {expiry_date}

⏰ *Reminder:* {reminder_interval}

Please take the necessary action before the expiry date.

Regards,
Reminder Management System`
  }
};

const CHANNELS = Object.keys(DEFAULT_NOTIFICATION_TEMPLATES);
const PLACEHOLDER_BY_KEY = new Map(
  SUPPORTED_TEMPLATE_PLACEHOLDERS.map(entry => [entry.key, entry])
);

export const SETTINGS_PREVIEW_PLACEHOLDERS = [
  "employee_name",
  "item_name",
  "expiry_date",
  "reminder_interval",
  "company_name"
];

function cloneDefaults() {
  return Object.fromEntries(
    CHANNELS.map(channel => [
      channel,
      { ...DEFAULT_NOTIFICATION_TEMPLATES[channel] }
    ])
  );
}

function readStoredTemplates() {
  const savedTemplates = localStorage.getItem(NOTIFICATION_TEMPLATES_STORAGE_KEY);
  if (!savedTemplates) {
    return cloneDefaults();
  }

  const parsed = JSON.parse(savedTemplates);
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new Error("Saved notification templates are invalid.");
  }

  const templates = cloneDefaults();
  for (const channel of CHANNELS) {
    if (parsed[channel] === undefined) {
      continue;
    }

    const savedTemplate = parsed[channel];
    if (!savedTemplate || typeof savedTemplate !== "object" || Array.isArray(savedTemplate)) {
      throw new Error(`Saved ${channel} template is invalid.`);
    }
    const template = { ...templates[channel], ...savedTemplate };
    if (
      typeof template.name !== "string" ||
      typeof template.body !== "string" ||
      typeof template.enabled !== "boolean" ||
      (channel === "email" && typeof template.subject !== "string")
    ) {
      throw new Error(`Saved ${channel} template has invalid fields.`);
    }
    templates[channel] = template;
  }
  return templates;
}

export function getNotificationTemplates() {
  return readStoredTemplates();
}

export function getNotificationTemplate(channel) {
  validateChannel(channel);
  return readStoredTemplates()[channel];
}

function validateChannel(channel) {
  if (!CHANNELS.includes(channel)) {
    throw new Error(`Unsupported notification channel: ${channel}.`);
  }
}

export function validateNotificationTemplate(
  channel,
  template,
  { allowUnknownPlaceholders = false } = {}
) {
  validateChannel(channel);
  const errors = [];

  if (!template || typeof template !== "object") {
    return ["Enter a valid template."];
  }

  if (typeof template.name !== "string" || !template.name.trim()) {
    errors.push("Template name is required.");
  }

  if (channel === "email" && (typeof template.subject !== "string" || !template.subject.trim())) {
    errors.push("Email subject is required.");
  }

  if (typeof template.body !== "string" || !template.body.trim()) {
    errors.push("Message body is required.");
  }

  const fields = (channel === "email"
    ? [template.subject, template.body]
    : [template.body]
  ).filter(field => typeof field === "string");

  if (!allowUnknownPlaceholders) {
    for (const field of fields) {
      const placeholders = field.match(/\{[^{}]*\}/g) || [];
      for (const placeholder of placeholders) {
        if (!PLACEHOLDER_BY_KEY.has(placeholder.slice(1, -1))) {
          errors.push(`Unsupported placeholder ${placeholder}.`);
        }
      }

      const withoutPlaceholders = field.replace(/\{[^{}]*\}/g, "");
      if (/[{}]/.test(withoutPlaceholders)) {
        errors.push("A placeholder has unmatched braces.");
      }
    }
  }
  return [...new Set(errors)];
}

function writeTemplates(templates) {
  localStorage.setItem(
    NOTIFICATION_TEMPLATES_STORAGE_KEY,
    JSON.stringify(templates)
  );
  window.dispatchEvent(new CustomEvent(NOTIFICATION_TEMPLATES_UPDATED_EVENT));
}

export function saveNotificationTemplate(channel, template) {
  const errors = validateNotificationTemplate(channel, template);
  if (errors.length > 0) {
    throw new Error(errors.join(" "));
  }

  const templates = readStoredTemplates();
  templates[channel] = {
    ...template,
    name: template.name.trim(),
    subject: channel === "email" ? template.subject.trim() : ""
  };
  writeTemplates(templates);
  return templates;
}

export function resetNotificationTemplate(channel) {
  validateChannel(channel);
  const templates = readStoredTemplates();
  templates[channel] = { ...DEFAULT_NOTIFICATION_TEMPLATES[channel] };
  writeTemplates(templates);
  return templates;
}

function safeText(value, fallback) {
  if (typeof value !== "string" && typeof value !== "number") {
    return fallback;
  }

  const text = String(value).trim();
  return text || fallback;
}

function formatExpiryDate(value, timeZone) {
  return formatDisplayDateTime(value, "Not available", timeZone);
}

export function generateNotification(
  template,
  employee,
  item,
  reminderInterval,
  companyName = getOrganizationName(),
  allowedPlaceholders = null,
  timeZone = DISPLAY_TIME_ZONE
) {
  const values = {
    employee_name: safeText(employee?.name || employee?.employee_name, "there"),
    employee_email: safeText(employee?.email, "Not available"),
    item_name: safeText(item?.item_name || item?.name, "Not available"),
    expiry_date: formatExpiryDate(item?.expiry_date, timeZone),
    reminder_interval: safeText(reminderInterval, "Not specified"),
    company_name: safeText(companyName, "Reminder Management System")
  };
  const allowed = allowedPlaceholders
    ? new Set(allowedPlaceholders)
    : null;
  const replace = value => String(value || "").replace(
    /\{([a-z_]+)\}/g,
    (placeholder, key) => (
      Object.hasOwn(values, key) && (!allowed || allowed.has(key))
        ? values[key]
        : placeholder
    )
  );
  const subject = replace(template?.subject || "");
  const message = replace(template?.body || "");

  return { subject, message, body: message };
}
