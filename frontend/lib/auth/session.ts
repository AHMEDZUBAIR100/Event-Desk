import type { AuthSession, UserRead } from "@/lib/api/types";

const EXPIRY_SKEW_MS = 5_000;
const AUTH_CHANNEL_NAME = "eventdesk-auth";
const AUTH_LOCK_NAME = "eventdesk-auth-refresh";

export const SESSION_UPDATED_EVENT = "eventdesk:session-updated";

export class SessionRefreshError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "SessionRefreshError";
    this.status = status;
  }
}

type AuthBroadcastMessage =
  | {
      type: "session";
      access_token: string;
      expires_in: number;
      user: UserRead;
      updatedAt: number;
    }
  | {
      type: "logout";
      updatedAt: number;
    };

let accessToken: string | null = null;
let accessTokenExpiresAt = 0;
let activeSession = false;
let currentUser: UserRead | null = null;
let lastSyncedAt = 0;
let refreshInFlight: Promise<AuthSession | null> | null = null;
let authChannel: BroadcastChannel | null = null;
let channelInitialized = false;

function dispatchSessionUpdated(user: UserRead | null): void {
  if (typeof window === "undefined") {
    return;
  }
  window.dispatchEvent(
    new CustomEvent(SESSION_UPDATED_EVENT, { detail: user }),
  );
}

function getAuthChannel(): BroadcastChannel | null {
  if (typeof window === "undefined" || typeof BroadcastChannel === "undefined") {
    return null;
  }

  if (!channelInitialized) {
    channelInitialized = true;
    authChannel = new BroadcastChannel(AUTH_CHANNEL_NAME);
    authChannel.onmessage = (event: MessageEvent<AuthBroadcastMessage>) => {
      const msg = event.data;
      if (!msg || typeof msg !== "object") {
        return;
      }

      if (msg.type === "session") {
        setAccessToken(msg.access_token, msg.expires_in, msg.user);
        lastSyncedAt = Math.max(lastSyncedAt, msg.updatedAt);
        dispatchSessionUpdated(msg.user);
      } else if (msg.type === "logout") {
        clearAccessToken();
        lastSyncedAt = Math.max(lastSyncedAt, msg.updatedAt);
        dispatchSessionUpdated(null);
      }
    };
  }

  return authChannel;
}

// Initialize listener eagerly in browser contexts so sibling tabs receive broadcasts.
if (typeof window !== "undefined") {
  getAuthChannel();
}

export function setAccessToken(
  token: string,
  expiresInSeconds: number,
  user?: UserRead | null,
): void {
  accessToken = token;
  accessTokenExpiresAt = Date.now() + expiresInSeconds * 1000;
  activeSession = true;
  if (user !== undefined) {
    currentUser = user;
  }
}

export function getAccessToken(): string | null {
  if (!accessToken) {
    return null;
  }

  if (Date.now() >= accessTokenExpiresAt - EXPIRY_SKEW_MS) {
    return null;
  }

  return accessToken;
}

export function getAccessTokenExpiresAt(): number {
  return accessTokenExpiresAt;
}

export function hasActiveSession(): boolean {
  return activeSession;
}

export function clearAccessToken(): void {
  accessToken = null;
  accessTokenExpiresAt = 0;
  activeSession = false;
  currentUser = null;
}

export function broadcastSession(session: AuthSession): void {
  const now = Date.now();
  lastSyncedAt = Math.max(lastSyncedAt, now);
  getAuthChannel()?.postMessage({
    type: "session",
    access_token: session.access_token,
    expires_in: session.expires_in,
    user: session.user,
    updatedAt: now,
  } satisfies AuthBroadcastMessage);
}

export function broadcastLogout(): void {
  const now = Date.now();
  lastSyncedAt = Math.max(lastSyncedAt, now);
  getAuthChannel()?.postMessage({
    type: "logout",
    updatedAt: now,
  } satisfies AuthBroadcastMessage);
}

async function withRefreshLock<T>(fn: () => Promise<T>): Promise<T> {
  if (typeof navigator !== "undefined" && navigator.locks?.request) {
    return navigator.locks.request(AUTH_LOCK_NAME, fn);
  }
  return fn();
}

async function readRefreshError(response: Response): Promise<string> {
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
    // Fall through to statusText.
  }
  return response.statusText || "Session refresh failed.";
}

async function performRefreshOnce(startedAt: number): Promise<AuthSession | null> {
  return withRefreshLock(async () => {
    if (lastSyncedAt >= startedAt) {
      const freshToken = getAccessToken();
      if (freshToken && currentUser) {
        return {
          access_token: freshToken,
          expires_in: Math.max(
            1,
            Math.floor((accessTokenExpiresAt - Date.now()) / 1000),
          ),
          user: currentUser,
        };
      }
      if (!activeSession) {
        return null;
      }
    }

    const response = await fetch("/api/auth/refresh", {
      method: "POST",
      headers: {
        "X-Requested-With": "EventDesk",
      },
      credentials: "same-origin",
      cache: "no-store",
    });

    if (response.status === 401) {
      clearAccessToken();
      broadcastLogout();
      dispatchSessionUpdated(null);
      return null;
    }

    if (!response.ok) {
      throw new SessionRefreshError(
        response.status,
        await readRefreshError(response),
      );
    }

    const auth = (await response.json()) as AuthSession;
    setAccessToken(auth.access_token, auth.expires_in, auth.user);
    broadcastSession(auth);
    dispatchSessionUpdated(auth.user);
    return auth;
  });
}

export function refreshSessionOnce(): Promise<AuthSession | null> {
  if (!refreshInFlight) {
    const startedAt = Date.now();
    refreshInFlight = performRefreshOnce(startedAt).finally(() => {
      refreshInFlight = null;
    });
  }
  return refreshInFlight;
}
