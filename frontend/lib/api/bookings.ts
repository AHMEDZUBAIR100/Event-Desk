import { apiFetch } from "@/lib/api/client";
import type {
  BookingCreate,
  BookingListResponse,
  BookingRead,
  BookingsQuery,
  EventBookingListResponse,
} from "@/lib/api/types";

function toBookingSearchParams(query: BookingsQuery): string {
  const params = new URLSearchParams();

  if (query.page) params.set("page", String(query.page));
  if (query.size) params.set("size", String(query.size));
  if (query.status) params.set("status", query.status);

  const serialized = params.toString();
  return serialized ? `?${serialized}` : "";
}

export function createBooking(
  eventId: string,
  payload: BookingCreate,
): Promise<BookingRead> {
  return apiFetch<BookingRead>(`/events/${eventId}/bookings`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function getMyBookings(
  query: BookingsQuery = {},
): Promise<BookingListResponse> {
  return apiFetch<BookingListResponse>(
    `/bookings/me${toBookingSearchParams(query)}`,
  );
}

export function getBooking(bookingId: string): Promise<BookingRead> {
  return apiFetch<BookingRead>(`/bookings/${bookingId}`);
}

export function cancelBooking(bookingId: string): Promise<BookingRead> {
  return apiFetch<BookingRead>(`/bookings/${bookingId}`, {
    method: "DELETE",
  });
}

export function getEventBookings(
  eventId: string,
  query: BookingsQuery = {},
): Promise<EventBookingListResponse> {
  return apiFetch<EventBookingListResponse>(
    `/events/${eventId}/bookings${toBookingSearchParams(query)}`,
  );
}
