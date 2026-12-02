"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, CheckCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api/client";
import {
  getNotifications,
  getUnreadNotificationCount,
  markAllNotificationsRead,
  markNotificationRead,
} from "@/lib/api/notifications";
import type { NotificationRead, UnreadCountResponse } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatNotificationType, formatRelativeTime } from "@/lib/format";
import { getWebSocketBaseUrl, useWebSocket } from "@/lib/hooks/use-websocket";
import { cn } from "@/lib/utils";

export function NotificationBell() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const { user, accessToken, status: authStatus } = useAuth();
  const [open, setOpen] = useState(false);

  const isAuthenticated = authStatus === "authenticated" && Boolean(user);

  const unreadQuery = useQuery({
    queryKey: ["notifications", "unread-count"],
    queryFn: getUnreadNotificationCount,
    enabled: isAuthenticated,
  });

  const recentQuery = useQuery({
    queryKey: ["notifications", "recent"],
    queryFn: () => getNotifications({ page: 1, size: 6 }),
    enabled: isAuthenticated,
  });

  const handleLiveNotification = useCallback(
    (payload: NotificationRead) => {
      if (!payload || typeof payload.id !== "string") {
        return;
      }

      queryClient.setQueryData<UnreadCountResponse>(
        ["notifications", "unread-count"],
        (current) => ({
          unread_count: (current?.unread_count ?? 0) + 1,
        }),
      );
      void queryClient.invalidateQueries({ queryKey: ["notifications"] });

      toast(payload.title, {
        description: payload.body,
      });
    },
    [queryClient],
  );

  const wsUrl =
    isAuthenticated && accessToken
      ? `${getWebSocketBaseUrl()}/ws/notifications?token=${encodeURIComponent(accessToken)}`
      : null;

  useWebSocket<NotificationRead>(wsUrl, {
    enabled: Boolean(wsUrl),
    onMessage: handleLiveNotification,
  });

  const markReadMutation = useMutation({
    mutationFn: (notificationId: string) =>
      markNotificationRead(notificationId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["notifications"] });
    },
    onError: (error) => {
      toast.error(
        error instanceof ApiError
          ? error.message
          : "Could not mark notification as read.",
      );
    },
  });

  const markAllMutation = useMutation({
    mutationFn: markAllNotificationsRead,
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["notifications"] });
    },
    onError: (error) => {
      toast.error(
        error instanceof ApiError
          ? error.message
          : "Could not mark notifications as read.",
      );
    },
  });

  if (!isAuthenticated) {
    return null;
  }

  const unreadCount = unreadQuery.data?.unread_count ?? 0;
  const recentItems = recentQuery.data?.items ?? [];
  const badgeLabel = unreadCount > 99 ? "99+" : String(unreadCount);

  function handleItemSelect(item: NotificationRead) {
    setOpen(false);
    if (!item.is_read) {
      markReadMutation.mutate(item.id);
    }
    if (item.type === "event_cancelled") {
      router.push("/bookings");
      return;
    }
    const eventId =
      typeof item.data?.event_id === "string" ? item.data.event_id : null;
    if (eventId) {
      router.push(`/events/${eventId}`);
    } else {
      router.push("/notifications");
    }
  }

  return (
    <DropdownMenu open={open} onOpenChange={setOpen}>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          className="relative"
          aria-label={
            unreadCount > 0
              ? `Notifications (${unreadCount} unread)`
              : "Notifications"
          }
        >
          <Bell className="h-4 w-4" aria-hidden="true" />
          {unreadCount > 0 ? (
            <span
              aria-hidden="true"
              className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-foreground px-1 text-[10px] font-semibold leading-none text-background tabular-nums"
            >
              {badgeLabel}
            </span>
          ) : null}
        </Button>
      </DropdownMenuTrigger>

      <DropdownMenuContent align="end" className="w-80 sm:w-96">
        <DropdownMenuLabel className="flex items-center justify-between gap-2 py-2">
          <span className="text-sm font-medium">Notifications</span>
          {unreadCount > 0 ? (
            <button
              type="button"
              onClick={() => markAllMutation.mutate()}
              disabled={markAllMutation.isPending}
              className="inline-flex items-center gap-1 text-xs font-normal text-muted-foreground transition-colors hover:text-foreground disabled:opacity-50"
            >
              <CheckCheck className="h-3.5 w-3.5" aria-hidden="true" />
              Mark all read
            </button>
          ) : null}
        </DropdownMenuLabel>
        <DropdownMenuSeparator />

        {recentQuery.isLoading ? (
          <div className="space-y-2 p-3">
            <Skeleton className="h-12 w-full" />
            <Skeleton className="h-12 w-full" />
          </div>
        ) : recentQuery.isError ? (
          <div className="flex flex-col items-center gap-2 px-3 py-5 text-center">
            <p className="text-xs text-muted-foreground">
              Could not load recent notifications.
            </p>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => void recentQuery.refetch()}
            >
              Retry
            </Button>
          </div>
        ) : recentItems.length === 0 ? (
          <p className="px-3 py-6 text-center text-xs text-muted-foreground">
            You&apos;re all caught up.
          </p>
        ) : (
          <div className="max-h-80 overflow-y-auto">
            {recentItems.map((item) => (
              <DropdownMenuItem
                key={item.id}
                onSelect={() => handleItemSelect(item)}
                className="flex cursor-pointer flex-col items-start gap-1 px-3 py-2.5"
              >
                <div className="flex w-full items-center justify-between gap-2">
                  <span
                    className={cn(
                      "truncate text-xs",
                      !item.is_read
                        ? "font-semibold text-foreground"
                        : "font-medium text-muted-foreground",
                    )}
                  >
                    {item.title}
                  </span>
                  {!item.is_read ? (
                    <span
                      className="h-2 w-2 shrink-0 rounded-full bg-foreground"
                      aria-label="Unread"
                    />
                  ) : null}
                </div>
                <p className="line-clamp-2 text-xs text-muted-foreground">
                  {item.body}
                </p>
                <span className="text-[11px] text-muted-foreground">
                  {formatNotificationType(item.type)} ·{" "}
                  {formatRelativeTime(item.created_at)}
                </span>
              </DropdownMenuItem>
            ))}
          </div>
        )}

        <DropdownMenuSeparator />
        <DropdownMenuItem asChild className="justify-center font-medium">
          <Link href="/notifications" onClick={() => setOpen(false)}>
            View all notifications
          </Link>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
