import { apiFetch } from "./apiClient";

async function request(path) {
  const response = await apiFetch(path);
  const result = await response.json().catch(() => null);
  if (!response.ok || result?.success !== true) {
    throw new Error(
      result?.message || `Calendar request failed (HTTP ${response.status}).`
    );
  }
  return result;
}

export async function getCalendarSettings() {
  const result = await request("/api/settings/general");
  const settings = result.settings;
  if (
    !settings
    || typeof settings.timezone !== "string"
    || typeof settings.date_format !== "string"
    || typeof settings.week_starts_on !== "string"
  ) {
    throw new Error("Flask returned incomplete calendar settings.");
  }

  return {
    timezone: settings.timezone,
    dateFormat: "MM/DD/YYYY",
    weekStartsOn: settings.week_starts_on
  };
}

export async function getCalendarFilters() {
  const result = await request("/api/calendar/filters");
  if (!Array.isArray(result.categories)) {
    throw new Error("Flask returned invalid calendar filters.");
  }
  return result.categories;
}

export async function getCalendarEmployees() {
  const response = await apiFetch("/api/employees");
  const employees = await response.json().catch(() => null);
  if (!response.ok || !Array.isArray(employees)) {
    throw new Error(
      employees?.message || `Employee request failed (HTTP ${response.status}).`
    );
  }
  return employees;
}

export async function getCalendarEvents(startDate, endDate) {
  const params = new URLSearchParams({
    start_date: startDate,
    end_date: endDate
  });
  const result = await request(`/api/calendar/events?${params.toString()}`);
  if (!Array.isArray(result.events)) {
    throw new Error("Flask returned invalid calendar events.");
  }
  return result.events;
}

export async function getCalendarUpcoming(startDate) {
  const params = new URLSearchParams({ start_date: startDate });
  const result = await request(`/api/calendar/upcoming?${params.toString()}`);
  if (!Array.isArray(result.events)) {
    throw new Error("Flask returned invalid upcoming calendar events.");
  }
  return result.events;
}