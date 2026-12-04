import { apiFetch } from "./apiClient";

export async function previewItemRenewal(itemId, payload) {
  const response = await apiFetch(`/api/items/${itemId}/renewal/preview`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const result = await response.json();
  if (!response.ok) {
    throw new Error(result.message || "Unable to calculate renewal date.");
  }
  return result.preview;
}

export async function confirmItemRenewal(itemId, payload) {
  const response = await apiFetch(`/api/items/${itemId}/renewal/confirm`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const result = await response.json();
  if (!response.ok) {
    throw new Error(result.message || "Unable to confirm renewal.");
  }
  return result;
}
