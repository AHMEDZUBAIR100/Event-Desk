import {
  ApiError,
  apiFetch,
  readErrorMessage,
} from "@/lib/api/client";
import type {
  AuthSession,
  LoginRequest,
  RegisterRequest,
  UserRead,
  UserUpdateMe,
} from "@/lib/api/types";
import {
  refreshSessionOnce,
  SessionRefreshError,
} from "@/lib/auth/session";

async function authRequest<T>(
  path: string,
  init: RequestInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("X-Requested-With", "EventDesk");

  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const response = await fetch(path, {
    ...init,
    headers,
    credentials: "same-origin",
    cache: "no-store",
  });

  if (!response.ok) {
    throw new ApiError(response.status, await readErrorMessage(response));
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}

export function login(payload: LoginRequest): Promise<AuthSession> {
  return authRequest<AuthSession>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function register(payload: RegisterRequest): Promise<UserRead> {
  return apiFetch<UserRead>("/auth/register", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function restoreSession(): Promise<AuthSession | null> {
  try {
    return await refreshSessionOnce();
  } catch (error) {
    if (error instanceof SessionRefreshError) {
      if (error.status === 401) {
        return null;
      }
      throw new ApiError(error.status, error.message);
    }

    throw error;
  }
}

export async function logout(accessToken: string | null): Promise<void> {
  const headers = new Headers({
    "X-Requested-With": "EventDesk",
  });

  if (accessToken) {
    headers.set("Authorization", `Bearer ${accessToken}`);
  }

  const response = await fetch("/api/auth/logout", {
    method: "POST",
    headers,
    credentials: "same-origin",
    cache: "no-store",
  });

  if (!response.ok) {
    throw new ApiError(response.status, await readErrorMessage(response));
  }
}

export function updateMe(payload: UserUpdateMe): Promise<UserRead> {
  return apiFetch<UserRead>("/users/me", {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}
