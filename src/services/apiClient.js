const configuredApiBase = import.meta.env.VITE_API_BASE_URL?.trim();

export const API_BASE_URL = (
  configuredApiBase ||
  (import.meta.env.PROD
    ? ""
    : `${window.location.protocol}//${window.location.hostname}:5000`)
).replace(/\/+$/, "");

export const SESSION_EXPIRED_EVENT = "reminder-session-expired";

const unsafeMethods = new Set(["POST", "PUT", "PATCH", "DELETE"]);
const publicAuthPaths = new Set([
  "/api/auth/login",
  "/api/auth/register",
  "/api/auth/check-session"
]);

let csrfToken = null;
let csrfTokenRequest = null;

export function clearCsrfToken() {
  csrfToken = null;
  csrfTokenRequest = null;
}

async function getCsrfToken() {
  if (csrfToken) {
    return csrfToken;
  }

  if (!csrfTokenRequest) {
    csrfTokenRequest = (async () => {
      if (!API_BASE_URL) {
        throw new Error(
          "The API base URL is not configured for this deployment."
        );
      }
      let response;
      try {
        response = await fetch(`${API_BASE_URL}/api/csrf-token`, {
          method: "GET",
          credentials: "include",
          headers: {
            Accept: "application/json"
          }
        });
      } catch {
        throw new Error(
          "Network interruption: unable to reach the API. Check your connection and retry."
        );
      }

      const result = await response.json().catch(() => null);
      if (!response.ok) {
        throw new Error(
          result?.message || `CSRF token request failed (HTTP ${response.status}).`
        );
      }
      if (typeof result?.csrf_token !== "string" || !result.csrf_token) {
        throw new Error("Flask returned an invalid CSRF token response.");
      }

      csrfToken = result.csrf_token;
      return csrfToken;
    })().finally(() => {
      csrfTokenRequest = null;
    });
  }

  return csrfTokenRequest;
}

export async function apiFetch(path, options = {}) {
  if (!API_BASE_URL) {
    throw new Error(
      "The API base URL is not configured for this deployment."
    );
  }

  const method = (options.method || "GET").toUpperCase();
  const headers = new Headers(options.headers || {});

  if (unsafeMethods.has(method)) {
    headers.set("X-CSRFToken", await getCsrfToken());
  }

  let response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      method,
      headers,
      credentials: "include"
    });
  } catch {
    throw new Error(
      "Network interruption: unable to reach the API. Check your connection and retry."
    );
  }

  if (response.status === 401 && !publicAuthPaths.has(path)) {
    window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
  }

  if (response.status === 400) {
    const result = await response.clone().json().catch(() => null);
    if (result?.code === "csrf_failed") {
      clearCsrfToken();
    }
  }

  return response;
}
