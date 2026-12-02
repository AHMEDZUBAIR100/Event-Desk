import type { components } from "@/types/api";

export type AuthResponse = components["schemas"]["AuthResponse"];
export type LoginRequest = components["schemas"]["LoginRequest"];
export type RegisterRequest = components["schemas"]["RegisterRequest"];
export type UserRead = components["schemas"]["UserRead"];
export type UserRole = components["schemas"]["UserRole"];

export type AuthSession = {
  access_token: string;
  expires_in: number;
  user: UserRead;
};

export type EventRead = components["schemas"]["EventRead"];
export type EventDetailRead = components["schemas"]["EventDetailRead"];
export type EventListResponse = components["schemas"]["EventListResponse"];
export type EventSortField = components["schemas"]["EventSortField"];
export type SortOrder = components["schemas"]["SortOrder"];
export type CategoryRead = components["schemas"]["CategoryRead"];
export type TagRead = components["schemas"]["TagRead"];

export type BookingCreate = components["schemas"]["BookingCreate"];
export type BookingRead = components["schemas"]["BookingRead"];
export type BookingListResponse = components["schemas"]["BookingListResponse"];
export type BookingStatus = components["schemas"]["BookingStatus"];
export type BookingEventSummary = components["schemas"]["BookingEventSummary"];

export type ReviewAuthorRef = components["schemas"]["ReviewAuthorRef"];
export type ReviewCreate = components["schemas"]["ReviewCreate"];
export type ReviewReplyCreate = components["schemas"]["ReviewReplyCreate"];
export type ReviewUpdate = components["schemas"]["ReviewUpdate"];
export type ReviewReplyRead = components["schemas"]["ReviewReplyRead"];
export type ReviewRead = components["schemas"]["ReviewRead"];
export type ReviewListResponse = components["schemas"]["ReviewListResponse"];

export type NotificationType = components["schemas"]["NotificationType"];
export type NotificationRead = components["schemas"]["NotificationRead"];
export type NotificationListResponse =
  components["schemas"]["NotificationListResponse"];
export type UnreadCountResponse = components["schemas"]["UnreadCountResponse"];
export type MarkAllReadResponse = components["schemas"]["MarkAllReadResponse"];

export type AuditActorRef = components["schemas"]["AuditActorRef"];
export type AuditLogRead = components["schemas"]["AuditLogRead"];
export type AuditLogListResponse =
  components["schemas"]["AuditLogListResponse"];

export type EventQuery = {
  page?: number;
  size?: number;
  search?: string;
  category?: string;
  tag?: string[];
  date_from?: string;
  date_to?: string;
  price_min?: number;
  price_max?: number;
  sort?: EventSortField;
  order?: SortOrder;
};

export type BookingsQuery = {
  page?: number;
  size?: number;
  status?: BookingStatus;
};

export type NotificationsQuery = {
  page?: number;
  size?: number;
  type?: NotificationType;
  is_read?: boolean;
};

export type ReviewsQuery = {
  page?: number;
  size?: number;
};
