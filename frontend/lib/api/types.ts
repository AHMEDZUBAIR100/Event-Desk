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
export type EventCreate = components["schemas"]["EventCreate"];
export type EventUpdate = components["schemas"]["EventUpdate"];
export type EventStatus = components["schemas"]["EventStatus"];
export type OrganizerEventRead = components["schemas"]["OrganizerEventRead"];
export type OrganizerEventListResponse =
  components["schemas"]["OrganizerEventListResponse"];
export type EventSalesStat = components["schemas"]["EventSalesStat"];
export type DailySalesPoint = components["schemas"]["DailySalesPoint"];
export type DashboardStatsResponse =
  components["schemas"]["DashboardStatsResponse"];
export type EventSortField = components["schemas"]["EventSortField"];
export type SortOrder = components["schemas"]["SortOrder"];
export type CategoryRead = components["schemas"]["CategoryRead"];
export type CategoryCreate = components["schemas"]["CategoryCreate"];
export type TagRead = components["schemas"]["TagRead"];
export type TagCreate = components["schemas"]["TagCreate"];

export type BookingCreate = components["schemas"]["BookingCreate"];
export type BookingRead = components["schemas"]["BookingRead"];
export type BookingListResponse = components["schemas"]["BookingListResponse"];
export type BookingStatus = components["schemas"]["BookingStatus"];
export type BookingEventSummary = components["schemas"]["BookingEventSummary"];
export type BookingUserSummary = components["schemas"]["BookingUserSummary"];
export type EventBookingRead = components["schemas"]["EventBookingRead"];
export type EventBookingListResponse =
  components["schemas"]["EventBookingListResponse"];

export type AdminUserUpdate = components["schemas"]["AdminUserUpdate"];
export type AdminUserListResponse =
  components["schemas"]["AdminUserListResponse"];
export type UserUpdateMe = components["schemas"]["UserUpdateMe"];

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

export type ManagedEventsQuery = {
  page?: number;
  size?: number;
  status?: EventStatus;
  search?: string;
};

export type AdminUsersQuery = {
  include_deleted?: boolean;
  limit?: number;
  offset?: number;
};

export type AuditLogsQuery = {
  page?: number;
  size?: number;
  actor_id?: string;
  action?: string;
  entity_type?: string;
  date_from?: string;
  date_to?: string;
};
