import {
  clearAccessToken,
  getAccessToken,
  hasActiveSession,
  refreshSessionOnce,
  SESSION_UPDATED_EVENT,
} from "@/lib/auth/session";

const API_BASE = "/api/v1";

export { SESSION_UPDATED_EVENT };

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export async function readErrorMessage(
  response: Response,
): Promise<string> {
  try {
    const payload = (await response.json()) as {
      detail?: string | { msg?: string }[];
    };

    if (typeof payload.detail === "string") {
      return payload.detail;
    }

    if (Array.isArray(payload.detail)) {
      return payload.detail
        .map((item) => item.msg)
        .filter(Boolean)
        .join("; ");
    }
  } catch {
    // Fall through to the status text.
  }

  return response.statusText || "Something went wrong. Please try again.";
}

async function refreshAccessToken(): Promise<boolean> {
  try {
    const session = await refreshSessionOnce();
    return Boolean(session);
  } catch {
    return false;
  }
}

export async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
  allowRetry = true,
): Promise<T> {
  if (
    hasActiveSession() &&
    !getAccessToken() &&
    !path.startsWith("/auth/")
  ) {
    await refreshAccessToken();
  }

  const headers = new Headers(init.headers);
  headers.set("X-Requested-With", "EventDesk");
  const accessToken = getAccessToken();

  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    credentials: "same-origin",
  });

  if (
    response.status === 401 &&
    allowRetry &&
    !path.startsWith("/auth/") &&
    (await refreshAccessToken())
  ) {
    return apiFetch<T>(path, init, false);
  }

  if (!response.ok) {
    if (response.status === 401 && !path.startsWith("/auth/")) {
      clearAccessToken();
    }
    throw new ApiError(response.status, await readErrorMessage(response));
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}
