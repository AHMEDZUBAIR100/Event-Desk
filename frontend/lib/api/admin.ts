import { apiFetch } from "@/lib/api/client";
import type {
  AdminUserListResponse,
  AdminUsersQuery,
  AdminUserUpdate,
  AuditLogListResponse,
  AuditLogsQuery,
  UserRead,
} from "@/lib/api/types";

function toAdminUsersSearchParams(query: AdminUsersQuery): string {
  const params = new URLSearchParams();
  if (typeof query.include_deleted === "boolean") {
    params.set("include_deleted", String(query.include_deleted));
  }
  if (typeof query.limit === "number") {
    params.set("limit", String(query.limit));
  }
  if (typeof query.offset === "number") {
    params.set("offset", String(query.offset));
  }
  const serialized = params.toString();
  return serialized ? `?${serialized}` : "";
}

function toAuditLogsSearchParams(query: AuditLogsQuery): string {
  const params = new URLSearchParams();
  if (query.page) params.set("page", String(query.page));
  if (query.size) params.set("size", String(query.size));
  if (query.actor_id) params.set("actor_id", query.actor_id);
  if (query.action) params.set("action", query.action);
  if (query.entity_type) params.set("entity_type", query.entity_type);
  if (query.date_from) params.set("date_from", query.date_from);
  if (query.date_to) params.set("date_to", query.date_to);
  const serialized = params.toString();
  return serialized ? `?${serialized}` : "";
}

export function getAdminUsers(
  query: AdminUsersQuery = {},
): Promise<AdminUserListResponse> {
  return apiFetch<AdminUserListResponse>(
    `/admin/users${toAdminUsersSearchParams(query)}`,
  );
}

export function updateAdminUser(
  userId: string,
  payload: AdminUserUpdate,
): Promise<UserRead> {
  return apiFetch<UserRead>(`/admin/users/${userId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function getAuditLogs(
  query: AuditLogsQuery = {},
): Promise<AuditLogListResponse> {
  return apiFetch<AuditLogListResponse>(
    `/audit-logs${toAuditLogsSearchParams(query)}`,
  );
}
