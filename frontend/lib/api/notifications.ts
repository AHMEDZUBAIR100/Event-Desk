import { apiFetch } from "@/lib/api/client";
import type {
  MarkAllReadResponse,
  NotificationListResponse,
  NotificationRead,
  NotificationsQuery,
  UnreadCountResponse,
} from "@/lib/api/types";

function toNotificationsSearchParams(query: NotificationsQuery): string {
  const params = new URLSearchParams();

  if (query.page) params.set("page", String(query.page));
  if (query.size) params.set("size", String(query.size));
  if (query.type) params.set("type", query.type);
  if (typeof query.is_read === "boolean") {
    params.set("is_read", String(query.is_read));
  }

  const serialized = params.toString();
  return serialized ? `?${serialized}` : "";
}

export function getNotifications(
  query: NotificationsQuery = {},
): Promise<NotificationListResponse> {
  return apiFetch<NotificationListResponse>(
    `/notifications${toNotificationsSearchParams(query)}`,
  );
}

export function getUnreadNotificationCount(): Promise<UnreadCountResponse> {
  return apiFetch<UnreadCountResponse>("/notifications/unread-count");
}

export function markNotificationRead(
  notificationId: string,
): Promise<NotificationRead> {
  return apiFetch<NotificationRead>(`/notifications/${notificationId}/read`, {
    method: "PATCH",
  });
}

export function markNotificationUnread(
  notificationId: string,
): Promise<NotificationRead> {
  return apiFetch<NotificationRead>(`/notifications/${notificationId}/unread`, {
    method: "PATCH",
  });
}

export function markAllNotificationsRead(): Promise<MarkAllReadResponse> {
  return apiFetch<MarkAllReadResponse>("/notifications/read-all", {
    method: "PATCH",
  });
}
