"use client";

import { useQueryClient } from "@tanstack/react-query";
import { usePathname, useRouter } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";
import { toast } from "sonner";

import {
  logout as logoutRequest,
  restoreSession,
} from "@/lib/api/auth";
import type { AuthSession, UserRead } from "@/lib/api/types";
import { ApiError, SESSION_UPDATED_EVENT } from "@/lib/api/client";
import {
  broadcastLogout,
  broadcastSession,
  clearAccessToken,
  getAccessToken,
  getAccessTokenExpiresAt,
  refreshSessionOnce,
  setAccessToken,
} from "@/lib/auth/session";

type AuthStatus = "loading" | "authenticated" | "anonymous";

type AuthContextValue = {
  user: UserRead | null;
  accessToken: string | null;
  status: AuthStatus;
  login: (auth: AuthSession) => void;
  logout: () => Promise<void>;
  updateUser: (nextUser: UserRead) => void;
};

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

const PROTECTED_ROUTE_PREFIXES = [
  "/bookings",
  "/notifications",
  "/dashboard",
  "/admin",
];

function isProtectedPath(pathname: string | null): boolean {
  if (!pathname) return false;
  return PROTECTED_ROUTE_PREFIXES.some(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`),
  );
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const queryClient = useQueryClient();
  const [user, setUser] = useState<UserRead | null>(null);
  const [accessToken, setAccessTokenState] = useState<string | null>(null);
  const [tokenExpiresAt, setTokenExpiresAt] = useState<number | null>(null);
  const [status, setStatus] = useState<AuthStatus>("loading");

  useEffect(() => {
    let cancelled = false;

    restoreSession()
      .then((session) => {
        if (cancelled) {
          return;
        }

        if (!session) {
          setUser(null);
          setAccessTokenState(null);
          setTokenExpiresAt(null);
          setStatus("anonymous");
          return;
        }

        setAccessToken(session.access_token, session.expires_in, session.user);
        setAccessTokenState(session.access_token);
        setTokenExpiresAt(getAccessTokenExpiresAt());
        setUser(session.user);
        setStatus("authenticated");
      })
      .catch(() => {
        if (cancelled) {
          return;
        }

        setUser(null);
        setAccessTokenState(null);
        setTokenExpiresAt(null);
        setStatus("anonymous");
      });

    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    function handleSessionUpdate(event: Event) {
      const detail = (event as CustomEvent<UserRead | null>).detail;

      if (detail) {
        setAccessTokenState(getAccessToken());
        setTokenExpiresAt(getAccessTokenExpiresAt() || null);
        setUser(detail);
        setStatus("authenticated");
      } else {
        clearAccessToken();
        queryClient.clear();
        setAccessTokenState(null);
        setTokenExpiresAt(null);
        setUser(null);
        setStatus("anonymous");
      }
    }

    window.addEventListener(SESSION_UPDATED_EVENT, handleSessionUpdate);
    return () =>
      window.removeEventListener(SESSION_UPDATED_EVENT, handleSessionUpdate);
  }, [queryClient]);

  useEffect(() => {
    if (status !== "authenticated" || !tokenExpiresAt) {
      return;
    }

    const delayMs = Math.max(5_000, tokenExpiresAt - Date.now() - 30_000);
    const timer = setTimeout(() => {
      void refreshSessionOnce().catch(() => {
        // Transient failures are retried on the next API request.
      });
    }, delayMs);

    return () => {
      clearTimeout(timer);
    };
  }, [status, tokenExpiresAt]);

  const login = useCallback(
    (auth: AuthSession) => {
      queryClient.clear();
      setAccessToken(auth.access_token, auth.expires_in, auth.user);
      broadcastSession(auth);
      setAccessTokenState(auth.access_token);
      setTokenExpiresAt(getAccessTokenExpiresAt());
      setUser(auth.user);
      setStatus("authenticated");
    },
    [queryClient],
  );

  const logout = useCallback(async () => {
    try {
      await logoutRequest(getAccessToken());
    } catch (error) {
      // The server did not confirm the revocation. Keep the local session and
      // the HttpOnly cookie intact so the user can retry.
      toast.error(
        error instanceof ApiError
          ? error.message
          : "Could not sign out. Please try again.",
      );
      return;
    }

    clearAccessToken();
    broadcastLogout();
    queryClient.clear();
    setAccessTokenState(null);
    setTokenExpiresAt(null);
    setUser(null);
    setStatus("anonymous");
    window.dispatchEvent(
      new CustomEvent(SESSION_UPDATED_EVENT, { detail: null }),
    );
    if (isProtectedPath(pathname)) {
      router.replace("/events");
    }
  }, [pathname, queryClient, router]);

  const updateUser = useCallback((nextUser: UserRead) => {
    setUser(nextUser);
  }, []);

  const value = useMemo(
    () => ({ user, accessToken, status, login, logout, updateUser }),
    [user, accessToken, status, login, logout, updateUser],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);

  if (!context) {
    throw new Error("useAuth must be used inside AuthProvider.");
  }

  return context;
}
