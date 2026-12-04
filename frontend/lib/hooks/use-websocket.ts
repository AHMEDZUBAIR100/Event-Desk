"use client";

import { useEffect, useRef, useState } from "react";

export type WebSocketStatus = "idle" | "connecting" | "open" | "closed";

export type UseWebSocketOptions<T> = {
  enabled?: boolean;
  authToken?: string | null;
  onMessage?: (data: T) => void;
  maxRetries?: number;
  baseDelayMs?: number;
  maxDelayMs?: number;
  pingIntervalMs?: number;
};

export type UseWebSocketResult = {
  status: WebSocketStatus;
  reconnectCount: number;
};

export function getWebSocketBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_WS_URL;
  if (configured) {
    return configured.replace(/\/+$/, "");
  }

  if (typeof window === "undefined") {
    return "ws://localhost:8000";
  }

  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.hostname}:8000`;
}

export function useWebSocket<T = unknown>(
  url: string | null,
  options: UseWebSocketOptions<T> = {},
): UseWebSocketResult {
  const {
    enabled = true,
    authToken = null,
    onMessage,
    maxRetries = 10,
    baseDelayMs = 1_000,
    maxDelayMs = 30_000,
    pingIntervalMs = 30_000,
  } = options;

  const [status, setStatus] = useState<WebSocketStatus>("idle");
  const [reconnectCount, setReconnectCount] = useState(0);

  const onMessageRef = useRef(onMessage);
  const authTokenRef = useRef(authToken);
  const socketRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    onMessageRef.current = onMessage;
  }, [onMessage]);

  useEffect(() => {
    authTokenRef.current = authToken;
    const ws = socketRef.current;
    if (ws && ws.readyState === WebSocket.OPEN && authToken) {
      ws.send(JSON.stringify({ type: "auth", token: authToken }));
    }
  }, [authToken]);

  useEffect(() => {
    if (!enabled || !url) {
      setStatus("idle");
      return;
    }

    let disposed = false;
    let socket: WebSocket | null = null;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    let pingTimer: ReturnType<typeof setInterval> | null = null;
    let attempt = 0;

    function clearTimers() {
      if (reconnectTimer !== null) {
        clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
      if (pingTimer !== null) {
        clearInterval(pingTimer);
        pingTimer = null;
      }
    }

    function connect() {
      if (disposed || !url) {
        return;
      }

      setStatus("connecting");
      const ws = new WebSocket(url);
      socket = ws;
      socketRef.current = ws;

      ws.onopen = () => {
        if (disposed) {
          ws.close(1000);
          return;
        }
        attempt = 0;
        if (authTokenRef.current) {
          ws.send(
            JSON.stringify({ type: "auth", token: authTokenRef.current }),
          );
        }
        setStatus("open");

        if (pingTimer !== null) {
          clearInterval(pingTimer);
        }
        pingTimer = setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) {
            ws.send("ping");
          }
        }, pingIntervalMs);
      };

      ws.onmessage = (event: MessageEvent<string>) => {
        if (disposed) {
          return;
        }
        if (event.data === "pong") {
          return;
        }
        try {
          const parsed = JSON.parse(event.data) as T;
          onMessageRef.current?.(parsed);
        } catch {
          // Ignore non-JSON frames.
        }
      };

      ws.onerror = () => {
        // Close triggers onclose where reconnect scheduling lives.
        if (
          ws.readyState === WebSocket.OPEN ||
          ws.readyState === WebSocket.CONNECTING
        ) {
          ws.close();
        }
      };

      ws.onclose = (event: CloseEvent) => {
        if (pingTimer !== null) {
          clearInterval(pingTimer);
          pingTimer = null;
        }
        if (disposed) {
          return;
        }
        setStatus("closed");

        // Do not retry on explicit policy/auth rejection (1008).
        if (event.code === 1008 || attempt >= maxRetries) {
          return;
        }

        const exponential = Math.min(
          maxDelayMs,
          baseDelayMs * Math.pow(2, attempt),
        );
        const jitter = Math.floor(Math.random() * Math.min(1_000, exponential * 0.25));
        attempt += 1;
        setReconnectCount((prev) => prev + 1);
        reconnectTimer = setTimeout(connect, exponential + jitter);
      };
    }

    connect();

    return () => {
      disposed = true;
      clearTimers();
      if (socket && socket.readyState !== WebSocket.CLOSED) {
        socket.close(1000, "Component unmounted");
      }
      socket = null;
      socketRef.current = null;
    };
  }, [url, enabled, maxRetries, baseDelayMs, maxDelayMs, pingIntervalMs]);

  return { status, reconnectCount };
}
