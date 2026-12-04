import { apiFetch } from "./apiClient";

async function request(path, { signal, method } = {}) {
  const response = await apiFetch(path, { signal, method });
  const result = await response.json().catch(() => null);
  if (!response.ok || result?.success !== true) {
    throw new Error(
      result?.message || `Reminder Log request failed (HTTP ${response.status}).`
    );
  }
  return result;
}

function makeQuery(filters = {}) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters)) {
    if (value !== undefined && value !== null && value !== "") {
      params.set(key, String(value));
    }
  }
  return params.toString();
}

export async function getReminderLogs(filters = {}, options = {}) {
  return request(`/api/reminder-logs?${makeQuery(filters)}`, options);
}

export async function getReminderLog(id, options = {}) {
  const result = await request(
    `/api/reminder-logs/${encodeURIComponent(String(id))}`,
    options
  );
  return result.reminder;
}

export async function getReminderLogFilters(options = {}) {
  const result = await request("/api/reminder-logs/filters", options);
  return result.filters;
}
