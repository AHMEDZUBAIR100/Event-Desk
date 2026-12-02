import { apiFetch } from "@/lib/api/client";
import type {
  ReviewCreate,
  ReviewListResponse,
  ReviewRead,
  ReviewReplyCreate,
  ReviewsQuery,
  ReviewUpdate,
} from "@/lib/api/types";

function toReviewsSearchParams(query: ReviewsQuery): string {
  const params = new URLSearchParams();
  if (query.page) params.set("page", String(query.page));
  if (query.size) params.set("size", String(query.size));
  const serialized = params.toString();
  return serialized ? `?${serialized}` : "";
}

export function getEventReviews(
  eventId: string,
  query: ReviewsQuery = {},
): Promise<ReviewListResponse> {
  return apiFetch<ReviewListResponse>(
    `/events/${eventId}/reviews${toReviewsSearchParams(query)}`,
  );
}

export function createEventReview(
  eventId: string,
  payload: ReviewCreate,
): Promise<ReviewRead> {
  return apiFetch<ReviewRead>(`/events/${eventId}/reviews`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function replyToReview(
  reviewId: string,
  payload: ReviewReplyCreate,
): Promise<ReviewRead> {
  return apiFetch<ReviewRead>(`/reviews/${reviewId}/replies`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function updateReview(
  reviewId: string,
  payload: ReviewUpdate,
): Promise<ReviewRead> {
  return apiFetch<ReviewRead>(`/reviews/${reviewId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export function deleteReview(reviewId: string): Promise<void> {
  return apiFetch<void>(`/reviews/${reviewId}`, {
    method: "DELETE",
  });
}
