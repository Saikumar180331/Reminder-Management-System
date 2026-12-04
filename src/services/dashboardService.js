import { apiFetch } from "./apiClient";

export async function getDashboardSummary({ signal } = {}) {
  const response = await apiFetch("/api/dashboard/summary", { signal });
  const result = await response.json().catch(() => null);
  if (!response.ok || result?.success !== true) {
    throw new Error(
      result?.message || `Dashboard request failed (HTTP ${response.status}).`
    );
  }
  return result.summary;
}
