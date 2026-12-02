"use client";

import { useQueryClient } from "@tanstack/react-query";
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
  clearAccessToken,
  getAccessToken,
  setAccessToken,
} from "@/lib/auth/session";

type AuthStatus = "loading" | "authenticated" | "anonymous";

type AuthContextValue = {
  user: UserRead | null;
  accessToken: string | null;
  status: AuthStatus;
  login: (auth: AuthSession) => void;
  logout: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const queryClient = useQueryClient();
  const [user, setUser] = useState<UserRead | null>(null);
  const [accessToken, setAccessTokenState] = useState<string | null>(null);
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
          setStatus("anonymous");
          return;
        }

        setAccessToken(session.access_token, session.expires_in);
        setAccessTokenState(session.access_token);
        setUser(session.user);
        setStatus("authenticated");
      })
      .catch(() => {
        if (cancelled) {
          return;
        }

        setUser(null);
        setAccessTokenState(null);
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
        setUser(detail);
        setStatus("authenticated");
      } else {
        clearAccessToken();
        queryClient.clear();
        setAccessTokenState(null);
        setUser(null);
        setStatus("anonymous");
      }
    }

    window.addEventListener(SESSION_UPDATED_EVENT, handleSessionUpdate);
    return () =>
      window.removeEventListener(SESSION_UPDATED_EVENT, handleSessionUpdate);
  }, [queryClient]);

  const login = useCallback(
    (auth: AuthSession) => {
      queryClient.clear();
      setAccessToken(auth.access_token, auth.expires_in);
      setAccessTokenState(auth.access_token);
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
    queryClient.clear();
    setAccessTokenState(null);
    setUser(null);
    setStatus("anonymous");
    window.dispatchEvent(
      new CustomEvent(SESSION_UPDATED_EVENT, { detail: null }),
    );
  }, [queryClient]);

  const value = useMemo(
    () => ({ user, accessToken, status, login, logout }),
    [user, accessToken, status, login, logout],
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
