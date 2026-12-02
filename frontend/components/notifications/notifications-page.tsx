"use client";

import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { AlertCircle, Bell, CheckCheck, ExternalLink } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { FilterPills } from "@/components/ui/filter-pills";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api/client";
import {
  getNotifications,
  getUnreadNotificationCount,
  markAllNotificationsRead,
  markNotificationRead,
  markNotificationUnread,
} from "@/lib/api/notifications";
import type { NotificationRead, NotificationType } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatNotificationType, formatRelativeTime } from "@/lib/format";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 15;

type TypeFilter = "all" | NotificationType;

const typeFilters: { value: TypeFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "booking_confirmed", label: "Booking confirmed" },
  { value: "event_cancelled", label: "Event cancelled" },
  { value: "new_review", label: "New review" },
  { value: "mention", label: "Mention" },
];

function NotificationSkeletonRow() {
  return (
    <div className="rounded-lg border p-5">
      <div className="flex items-start justify-between gap-4">
        <div className="space-y-2">
          <Skeleton className="h-4 w-32" />
          <Skeleton className="h-5 w-64" />
          <Skeleton className="h-4 w-80" />
        </div>
        <Skeleton className="h-8 w-24" />
      </div>
    </div>
  );
}

export function NotificationsPageClient() {
  const queryClient = useQueryClient();
  const { status: authStatus } = useAuth();
  const [page, setPage] = useState(1);
  const [typeFilter, setTypeFilter] = useState<TypeFilter>("all");
  const [unreadOnly, setUnreadOnly] = useState(false);

  const isAuthenticated = authStatus === "authenticated";

  const queryParams = {
    page,
    size: PAGE_SIZE,
    type: typeFilter === "all" ? undefined : typeFilter,
    is_read: unreadOnly ? false : undefined,
  };

  const notificationsQuery = useQuery({
    queryKey: ["notifications", "page", queryParams],
    queryFn: () => getNotifications(queryParams),
    enabled: isAuthenticated,
    placeholderData: keepPreviousData,
  });

  const unreadQuery = useQuery({
    queryKey: ["notifications", "unread-count"],
    queryFn: getUnreadNotificationCount,
    enabled: isAuthenticated,
  });

  const toggleReadMutation = useMutation({
    mutationFn: ({ id, nextRead }: { id: string; nextRead: boolean }) =>
      nextRead ? markNotificationRead(id) : markNotificationUnread(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["notifications"] });
    },
    onError: (error) => {
      toast.error(
        error instanceof ApiError
          ? error.message
          : "Could not update notification status.",
      );
    },
  });

  const markAllMutation = useMutation({
    mutationFn: markAllNotificationsRead,
    onSuccess: (res) => {
      if (res.updated_count > 0) {
        toast.success(
          `Marked ${res.updated_count} ${res.updated_count === 1 ? "notification" : "notifications"} as read`,
        );
      }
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

  const items = notificationsQuery.data?.items ?? [];
  const total = notificationsQuery.data?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const unreadCount = unreadQuery.data?.unread_count ?? 0;
  const isLoading = authStatus === "loading" || notificationsQuery.isLoading;

  if (authStatus === "anonymous") {
    return (
      <div className="page-shell">
        <div className="rounded-lg border border-dashed px-6 py-14 text-center">
          <Bell
            className="mx-auto h-6 w-6 text-muted-foreground"
            aria-hidden="true"
          />
          <h1 className="mt-3 text-base font-medium">Sign in required</h1>
          <p className="mx-auto mt-1 max-w-sm text-sm leading-relaxed text-muted-foreground">
            Sign in to view your notifications and manage read status.
          </p>
          <div className="mt-5">
            <Button size="sm" asChild>
              <Link href="/login">Sign in</Link>
            </Button>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="page-shell">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-page-title tracking-tight">Notifications</h1>
          <p className="mt-1.5 text-sm text-muted-foreground">
            {unreadCount > 0
              ? `${unreadCount} unread ${unreadCount === 1 ? "notification" : "notifications"}`
              : "All caught up."}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            variant={unreadOnly ? "default" : "secondary"}
            size="sm"
            aria-pressed={unreadOnly}
            onClick={() => {
              setUnreadOnly((prev) => !prev);
              setPage(1);
            }}
          >
            Unread only
          </Button>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={unreadCount === 0 || markAllMutation.isPending}
            onClick={() => markAllMutation.mutate()}
          >
            <CheckCheck className="h-4 w-4" aria-hidden="true" />
            Mark all as read
          </Button>
        </div>
      </div>

      {/* Type filter pills */}
      <FilterPills
        className="mt-6"
        options={typeFilters}
        value={typeFilter}
        onChange={(next) => {
          setTypeFilter(next);
          setPage(1);
        }}
        ariaLabel="Filter notifications by type"
      />

      <Separator className="my-6" />

      {isLoading ? (
        <div className="space-y-4">
          {[1, 2, 3].map((row) => (
            <NotificationSkeletonRow key={row} />
          ))}
        </div>
      ) : notificationsQuery.isError ? (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Could not load notifications</AlertTitle>
          <AlertDescription>
            {notificationsQuery.error instanceof ApiError
              ? notificationsQuery.error.message
              : "Please refresh the page to try again."}
          </AlertDescription>
        </Alert>
      ) : items.length === 0 ? (
        <div className="rounded-lg border border-dashed px-6 py-14 text-center">
          <Bell
            className="mx-auto h-6 w-6 text-muted-foreground"
            aria-hidden="true"
          />
          <p className="mt-3 text-sm font-medium">No notifications found</p>
          <p className="mt-1 text-xs text-muted-foreground">
            {typeFilter !== "all" || unreadOnly
              ? "Try clearing your active filters."
              : "Updates for your bookings, events, and mentions will appear here."}
          </p>
        </div>
      ) : (
        <div className="space-y-3">
          {items.map((item: NotificationRead) => {
            const eventId =
              typeof item.data?.event_id === "string"
                ? item.data.event_id
                : null;
            const actionLink =
              item.type === "event_cancelled"
                ? { href: "/bookings", label: "View my bookings" }
                : eventId
                  ? { href: `/events/${eventId}`, label: "View event" }
                  : null;
            const isUpdatingThis =
              toggleReadMutation.isPending &&
              toggleReadMutation.variables?.id === item.id;

            return (
              <article
                key={item.id}
                className={cn(
                  "rounded-lg border p-5 transition-colors",
                  !item.is_read && "bg-muted/30",
                )}
              >
                <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      {!item.is_read ? (
                        <span
                          className="h-2 w-2 rounded-full bg-foreground"
                          aria-label="Unread"
                        />
                      ) : null}
                      <Badge>{formatNotificationType(item.type)}</Badge>
                      <time
                        dateTime={item.created_at}
                        className="text-xs text-muted-foreground"
                      >
                        {formatRelativeTime(item.created_at)}
                      </time>
                    </div>
                    <h2
                      className={cn(
                        "mt-2 text-sm",
                        !item.is_read
                          ? "font-semibold text-foreground"
                          : "font-medium text-muted-foreground",
                      )}
                    >
                      {item.title}
                    </h2>
                    <p className="mt-1 text-sm text-muted-foreground">
                      {item.body}
                    </p>
                    {actionLink ? (
                      <Link
                        href={actionLink.href}
                        className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-foreground underline underline-offset-4"
                      >
                        {actionLink.label}
                        <ExternalLink className="h-3 w-3" aria-hidden="true" />
                      </Link>
                    ) : null}
                  </div>

                  <div className="shrink-0">
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={isUpdatingThis}
                      onClick={() =>
                        toggleReadMutation.mutate({
                          id: item.id,
                          nextRead: !item.is_read,
                        })
                      }
                    >
                      {item.is_read ? "Mark unread" : "Mark read"}
                    </Button>
                  </div>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {totalPages > 1 ? (
        <nav
          aria-label="Notifications pagination"
          className="mt-8 flex items-center justify-between border-t pt-4 text-xs text-muted-foreground"
        >
          <span>
            Page {page} of {totalPages}
          </span>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={page <= 1}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
            >
              Previous
            </Button>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={page >= totalPages}
              onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            >
              Next
            </Button>
          </div>
        </nav>
      ) : null}
    </div>
  );
}
