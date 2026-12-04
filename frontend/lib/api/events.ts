import { apiFetch } from "@/lib/api/client";
import type {
  CategoryCreate,
  CategoryRead,
  DashboardStatsResponse,
  EventCreate,
  EventDetailRead,
  EventListResponse,
  EventQuery,
  EventRead,
  EventUpdate,
  ManagedEventsQuery,
  OrganizerEventListResponse,
  TagCreate,
  TagRead,
} from "@/lib/api/types";

function toSearchParams(query: EventQuery): string {
  const params = new URLSearchParams();

  if (query.page) params.set("page", String(query.page));
  if (query.size) params.set("size", String(query.size));
  if (query.search) params.set("search", query.search);
  if (query.category) params.set("category", query.category);
  if (query.date_from) params.set("date_from", query.date_from);
  if (query.date_to) params.set("date_to", query.date_to);
  if (query.price_min !== undefined) {
    params.set("price_min", String(query.price_min));
  }
  if (query.price_max !== undefined) {
    params.set("price_max", String(query.price_max));
  }
  if (query.sort) params.set("sort", query.sort);
  if (query.order) params.set("order", query.order);

  for (const tag of query.tag ?? []) {
    params.append("tag", tag);
  }

  const serialized = params.toString();
  return serialized ? `?${serialized}` : "";
}

export function getEvents(query: EventQuery = {}): Promise<EventListResponse> {
  return apiFetch<EventListResponse>(`/events${toSearchParams(query)}`);
}

export function getEvent(eventId: string): Promise<EventDetailRead> {
  return apiFetch<EventDetailRead>(`/events/${eventId}`);
}

export function getCategories(): Promise<CategoryRead[]> {
  return apiFetch<CategoryRead[]>("/categories");
}

export function createCategory(payload: CategoryCreate): Promise<CategoryRead> {
  return apiFetch<CategoryRead>("/categories", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getTags(): Promise<TagRead[]> {
  return apiFetch<TagRead[]>("/tags");
}

export function createTag(payload: TagCreate): Promise<TagRead> {
  return apiFetch<TagRead>("/tags", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

function toManagedSearchParams(query: ManagedEventsQuery): string {
  const params = new URLSearchParams();
  if (query.page) params.set("page", String(query.page));
  if (query.size) params.set("size", String(query.size));
  if (query.status) params.set("status", query.status);
  if (query.search) params.set("search", query.search);
  const serialized = params.toString();
  return serialized ? `?${serialized}` : "";
}

export function getManagedEvents(
  query: ManagedEventsQuery = {},
): Promise<OrganizerEventListResponse> {
  return apiFetch<OrganizerEventListResponse>(
    `/events/mine${toManagedSearchParams(query)}`,
  );
}

export function createEvent(payload: EventCreate): Promise<EventRead> {
  return apiFetch<EventRead>("/events", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateEvent(
  eventId: string,
  payload: EventUpdate,
): Promise<EventRead> {
  return apiFetch<EventRead>(`/events/${eventId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteEvent(eventId: string): Promise<void> {
  return apiFetch<void>(`/events/${eventId}`, {
    method: "DELETE",
  });
}

export function getDashboardStats(): Promise<DashboardStatsResponse> {
  return apiFetch<DashboardStatsResponse>("/events/stats");
}
