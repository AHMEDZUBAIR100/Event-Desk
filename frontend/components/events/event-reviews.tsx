"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  AlertCircle,
  Loader2,
  MessageSquare,
  Pencil,
  Star,
  Trash2,
} from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useForm } from "react-hook-form";
import { toast } from "sonner";
import { z } from "zod";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { ApiError } from "@/lib/api/client";
import {
  createEventReview,
  deleteReview,
  getEventReviews,
  replyToReview,
  updateReview,
} from "@/lib/api/reviews";
import type { ReviewRead, ReviewReplyRead } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatRelativeTime } from "@/lib/format";
import { cn } from "@/lib/utils";

const PAGE_SIZE = 10;

const reviewSchema = z.object({
  rating: z
    .number()
    .int()
    .min(1, "Select a rating between 1 and 5.")
    .max(5, "Select a rating between 1 and 5."),
  comment: z
    .string()
    .trim()
    .min(1, "Please write a short comment.")
    .max(5000, "Comment cannot exceed 5000 characters."),
});

const replySchema = z.object({
  comment: z
    .string()
    .trim()
    .min(1, "Please write a reply.")
    .max(5000, "Reply cannot exceed 5000 characters."),
});

type ReviewFormValues = z.infer<typeof reviewSchema>;

function StarRatingDisplay({
  rating,
  size = "sm",
}: {
  rating: number;
  size?: "sm" | "md";
}) {
  const iconClass = size === "md" ? "h-4 w-4" : "h-3.5 w-3.5";
  return (
    <span
      className="inline-flex items-center gap-0.5"
      aria-label={`${rating} out of 5 stars`}
    >
      {[1, 2, 3, 4, 5].map((star) => (
        <Star
          key={star}
          className={cn(
            iconClass,
            star <= Math.round(rating)
              ? "fill-foreground text-foreground"
              : "text-muted-foreground/40",
          )}
          aria-hidden="true"
        />
      ))}
    </span>
  );
}

function StarRatingSelector({
  value,
  onChange,
  disabled,
}: {
  value: number;
  onChange: (next: number) => void;
  disabled?: boolean;
}) {
  const buttonRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const activeStar = value >= 1 && value <= 5 ? value : 1;

  function selectStar(next: number) {
    onChange(next);
    buttonRefs.current[next - 1]?.focus();
  }

  return (
    <div
      role="radiogroup"
      aria-label="Rating"
      className="inline-flex items-center gap-1"
    >
      {[1, 2, 3, 4, 5].map((star) => {
        const selected = star === value;
        const filled = star <= value;
        return (
          <button
            key={star}
            ref={(el) => {
              buttonRefs.current[star - 1] = el;
            }}
            type="button"
            role="radio"
            aria-checked={selected}
            aria-label={`${star} ${star === 1 ? "star" : "stars"}`}
            tabIndex={star === activeStar ? 0 : -1}
            disabled={disabled}
            onClick={() => onChange(star)}
            onKeyDown={(e) => {
              if (disabled) return;
              if (e.key === "ArrowRight" || e.key === "ArrowUp") {
                e.preventDefault();
                selectStar(Math.min(5, activeStar + 1));
              } else if (e.key === "ArrowLeft" || e.key === "ArrowDown") {
                e.preventDefault();
                selectStar(Math.max(1, activeStar - 1));
              } else if (e.key === "Home") {
                e.preventDefault();
                selectStar(1);
              } else if (e.key === "End") {
                e.preventDefault();
                selectStar(5);
              }
            }}
            className="rounded-sm p-1 transition-transform hover:scale-105 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50"
          >
            <Star
              className={cn(
                "h-5 w-5",
                filled
                  ? "fill-foreground text-foreground"
                  : "text-muted-foreground/40",
              )}
              aria-hidden="true"
            />
          </button>
        );
      })}
    </div>
  );
}

const MENTION_SPLIT_RE =
  /(?<![A-Za-z0-9._%+-])(@(?:[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}|[A-Za-z0-9](?:[A-Za-z0-9._-]{0,62}[A-Za-z0-9])?))/g;

function CommentWithMentions({
  text,
  mentions,
}: {
  text: string;
  mentions?: string[];
}) {
  const mentionSet = mentions
    ? new Set(mentions.map((item) => item.toLowerCase()))
    : null;
  const parts = text.split(MENTION_SPLIT_RE);
  return (
    <p className="mt-2 whitespace-pre-line text-sm leading-6 text-muted-foreground">
      {parts.map((part, index) => {
        if (part.startsWith("@")) {
          const normalized = part
            .slice(1)
            .replace(/[._-]+$/, "")
            .toLowerCase();
          if (!mentionSet || mentionSet.has(normalized)) {
            return (
              <span
                key={index}
                className="font-medium text-foreground underline decoration-border underline-offset-2"
              >
                {part}
              </span>
            );
          }
        }
        return <span key={index}>{part}</span>;
      })}
    </p>
  );
}

function ReviewsSkeleton() {
  return (
    <div className="space-y-4">
      {[1, 2].map((item) => (
        <div key={item} className="rounded-lg border p-5">
          <div className="flex items-center justify-between">
            <Skeleton className="h-4 w-32" />
            <Skeleton className="h-4 w-20" />
          </div>
          <Skeleton className="mt-3 h-4 w-full" />
          <Skeleton className="mt-2 h-4 w-3/4" />
        </div>
      ))}
    </div>
  );
}

export function EventReviews({
  eventId,
  organizerId,
}: {
  eventId: string;
  organizerId: string;
}) {
  const queryClient = useQueryClient();
  const { user, status: authStatus } = useAuth();
  const [page, setPage] = useState(1);

  const [submitError, setSubmitError] = useState<string | null>(null);
  const [replyingToId, setReplyingToId] = useState<string | null>(null);
  const [replyComment, setReplyComment] = useState("");
  const [replyError, setReplyError] = useState<string | null>(null);

  const [editingTarget, setEditingTarget] = useState<{
    id: string;
    isReply: boolean;
    rating: number;
    comment: string;
  } | null>(null);
  const [editError, setEditError] = useState<string | null>(null);

  const [deleteTarget, setDeleteTarget] = useState<{
    id: string;
    isReply: boolean;
  } | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [alreadyReviewed, setAlreadyReviewed] = useState(false);

  useEffect(() => {
    setAlreadyReviewed(false);
  }, [eventId, user?.id]);

  const reviewsQuery = useQuery({
    queryKey: ["reviews", eventId, page, user?.id ?? "anon"],
    queryFn: () => getEventReviews(eventId, { page, size: PAGE_SIZE }),
    enabled: Boolean(eventId),
    placeholderData: keepPreviousData,
  });

  const form = useForm<ReviewFormValues>({
    resolver: zodResolver(reviewSchema),
    defaultValues: {
      rating: 5,
      comment: "",
    },
  });

  const createMutation = useMutation({
    mutationFn: (values: ReviewFormValues) =>
      createEventReview(eventId, {
        rating: values.rating,
        comment: values.comment,
      }),
    onMutate: () => {
      setSubmitError(null);
    },
    onSuccess: () => {
      form.reset({ rating: 5, comment: "" });
      setPage(1);
      setAlreadyReviewed(true);
      toast.success("Review submitted");
      void queryClient.invalidateQueries({ queryKey: ["reviews", eventId] });
    },
    onError: (error) => {
      if (error instanceof ApiError && error.status === 409) {
        setAlreadyReviewed(true);
        setSubmitError(null);
        toast.info("You have already reviewed this event.");
        return;
      }
      setSubmitError(
        error instanceof ApiError
          ? error.message
          : "Could not submit your review. Please try again.",
      );
    },
  });

  const replyMutation = useMutation({
    mutationFn: ({
      reviewId,
      comment,
    }: {
      reviewId: string;
      comment: string;
    }) => replyToReview(reviewId, { comment }),
    onMutate: () => {
      setReplyError(null);
    },
    onSuccess: () => {
      setReplyingToId(null);
      setReplyComment("");
      toast.success("Reply posted");
      void queryClient.invalidateQueries({ queryKey: ["reviews", eventId] });
    },
    onError: (error) => {
      setReplyError(
        error instanceof ApiError
          ? error.message
          : "Could not post reply. Please try again.",
      );
    },
  });

  const updateMutation = useMutation({
    mutationFn: (target: {
      id: string;
      isReply: boolean;
      rating: number;
      comment: string;
    }) =>
      updateReview(
        target.id,
        target.isReply
          ? { comment: target.comment }
          : { rating: target.rating, comment: target.comment },
      ),
    onMutate: () => {
      setEditError(null);
    },
    onSuccess: () => {
      setEditingTarget(null);
      toast.success("Review updated");
      void queryClient.invalidateQueries({ queryKey: ["reviews", eventId] });
    },
    onError: (error) => {
      setEditError(
        error instanceof ApiError
          ? error.message
          : "Could not update review. Please try again.",
      );
    },
  });

  const deleteMutation = useMutation({
    mutationFn: ({ id }: { id: string; isReply: boolean }) => deleteReview(id),
    onMutate: () => {
      setDeleteError(null);
    },
    onSuccess: (_data, variables) => {
      if (!variables.isReply) {
        setAlreadyReviewed(false);
      }
      setDeleteTarget(null);
      toast.success(variables.isReply ? "Reply deleted" : "Review deleted");
      void queryClient.invalidateQueries({ queryKey: ["reviews", eventId] });
    },
    onError: (error) => {
      setDeleteError(
        error instanceof ApiError
          ? error.message
          : "Could not delete review. Please try again.",
      );
    },
  });

  const items = reviewsQuery.data?.items ?? [];
  const total = reviewsQuery.data?.total ?? 0;
  const averageRating = reviewsQuery.data?.average_rating ?? null;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  const userHasReviewed =
    alreadyReviewed ||
    Boolean(reviewsQuery.data?.viewer_has_reviewed) ||
    Boolean(user && items.some((review) => review.user_id === user.id));
  const viewerCanReview =
    Boolean(reviewsQuery.data?.viewer_can_review) && !userHasReviewed;
  const canReply = Boolean(
    user && (user.role === "admin" || user.id === organizerId),
  );

  function canManage(authorId: string): boolean {
    if (!user) return false;
    return user.role === "admin" || user.id === authorId;
  }

  function handleReplySubmit(reviewId: string, e: React.FormEvent) {
    e.preventDefault();
    const parsed = replySchema.safeParse({ comment: replyComment });
    if (!parsed.success) {
      setReplyError(parsed.error.issues[0]?.message ?? "Please write a reply.");
      return;
    }
    replyMutation.mutate({ reviewId, comment: parsed.data.comment });
  }

  function handleEditSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!editingTarget) return;
    if (editingTarget.isReply) {
      const parsed = replySchema.safeParse({ comment: editingTarget.comment });
      if (!parsed.success) {
        setEditError(
          parsed.error.issues[0]?.message ?? "Comment must not be blank.",
        );
        return;
      }
      updateMutation.mutate({
        ...editingTarget,
        comment: parsed.data.comment,
      });
    } else {
      const parsed = reviewSchema.safeParse({
        rating: editingTarget.rating,
        comment: editingTarget.comment,
      });
      if (!parsed.success) {
        setEditError(
          parsed.error.issues[0]?.message ?? "Please review your changes.",
        );
        return;
      }
      updateMutation.mutate({
        ...editingTarget,
        rating: parsed.data.rating,
        comment: parsed.data.comment,
      });
    }
  }

  return (
    <section className="mt-12 border-t pt-10" aria-labelledby="reviews-heading">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2
            id="reviews-heading"
            className="text-section-title tracking-tight"
          >
            Reviews
          </h2>
          <div className="mt-1.5 flex items-center gap-2 text-sm text-muted-foreground">
            {averageRating !== null ? (
              <>
                <StarRatingDisplay rating={averageRating} size="md" />
                <span className="font-medium tabular-nums text-foreground">
                  {averageRating.toFixed(1)}
                </span>
                <span>
                  ({total} {total === 1 ? "review" : "reviews"})
                </span>
              </>
            ) : (
              <span>No reviews yet</span>
            )}
          </div>
        </div>
      </div>

      {/* Create review form */}
      <div className="mt-6">
        {authStatus === "loading" ||
        (Boolean(user) && reviewsQuery.isLoading) ? (
          <Skeleton className="h-28 w-full rounded-lg" />
        ) : !user ? (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border px-5 py-4">
            <p className="text-sm text-muted-foreground">
              Booked tickets for this event? Sign in to share a review.
            </p>
            <Button variant="secondary" size="sm" asChild>
              <Link
                href={`/login?next=${encodeURIComponent(`/events/${eventId}`)}`}
              >
                Sign in to review
              </Link>
            </Button>
          </div>
        ) : userHasReviewed ? (
          <div className="rounded-lg border px-5 py-3.5 text-xs text-muted-foreground">
            You have already reviewed this event. You can edit or delete your
            review below.
          </div>
        ) : !viewerCanReview ? (
          <div className="rounded-lg border px-5 py-3.5 text-xs text-muted-foreground">
            Only attendees with a confirmed booking for this event can submit a
            review.
          </div>
        ) : (
          <form
            onSubmit={form.handleSubmit((values) => createMutation.mutate(values))}
            className="rounded-lg border p-5"
          >
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div>
                <p className="text-sm font-medium">Write a review</p>
                <p className="text-xs text-muted-foreground">
                  Available to attendees with a confirmed booking. Use @handle
                  to mention someone.
                </p>
              </div>
              <StarRatingSelector
                value={form.watch("rating")}
                onChange={(next) =>
                  form.setValue("rating", next, { shouldValidate: true })
                }
                disabled={createMutation.isPending}
              />
            </div>

            {submitError ? (
              <Alert variant="destructive" className="mt-4">
                <AlertCircle className="h-4 w-4" />
                <AlertDescription>{submitError}</AlertDescription>
              </Alert>
            ) : null}

            <div className="mt-4 space-y-2">
              <Label htmlFor="review-comment" className="sr-only">
                Review comment
              </Label>
              <Textarea
                id="review-comment"
                placeholder="Share what you thought about the event…"
                aria-invalid={Boolean(form.formState.errors.comment)}
                aria-describedby={
                  form.formState.errors.comment
                    ? "review-comment-error"
                    : undefined
                }
                disabled={createMutation.isPending}
                {...form.register("comment")}
              />
              {form.formState.errors.comment ? (
                <p
                  id="review-comment-error"
                  role="alert"
                  className="text-xs font-medium text-destructive"
                >
                  {form.formState.errors.comment.message}
                </p>
              ) : null}
            </div>

            <div className="mt-4 flex justify-end">
              <Button
                type="submit"
                size="sm"
                disabled={createMutation.isPending}
              >
                {createMutation.isPending ? (
                  <>
                    <Loader2 className="h-4 w-4 animate-spin" />
                    Submitting…
                  </>
                ) : (
                  "Post review"
                )}
              </Button>
            </div>
          </form>
        )}
      </div>

      {/* Reviews list */}
      <div className="mt-6 space-y-4">
        {reviewsQuery.isLoading ? (
          <ReviewsSkeleton />
        ) : reviewsQuery.isError ? (
          <Alert variant="destructive">
            <AlertCircle className="h-4 w-4" />
            <AlertDescription>
              Could not load reviews for this event.
            </AlertDescription>
          </Alert>
        ) : items.length === 0 ? (
          <div className="rounded-lg border border-dashed px-6 py-14 text-center">
            <p className="text-sm font-medium">No reviews yet</p>
            <p className="mt-1 text-xs text-muted-foreground">
              Reviews from confirmed attendees will appear here.
            </p>
          </div>
        ) : (
          items.map((review: ReviewRead) => {
            const isEditingReview =
              editingTarget !== null &&
              !editingTarget.isReply &&
              editingTarget.id === review.id;
            const replies = review.replies ?? [];

            return (
              <article key={review.id} className="rounded-lg border p-5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-medium">
                        {review.author.full_name}
                      </span>
                      {review.rating !== null && review.rating !== undefined ? (
                        <StarRatingDisplay rating={review.rating} />
                      ) : null}
                    </div>
                    <time
                      dateTime={review.created_at}
                      className="mt-0.5 block text-xs text-muted-foreground"
                    >
                      {formatRelativeTime(review.created_at)}
                    </time>
                  </div>

                  <div className="flex items-center gap-1">
                    {canReply && !isEditingReview ? (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={() => {
                          setReplyError(null);
                          setReplyComment("");
                          setReplyingToId(
                            replyingToId === review.id ? null : review.id,
                          );
                        }}
                      >
                        <MessageSquare className="h-3.5 w-3.5" />
                        Reply
                      </Button>
                    ) : null}
                    {canManage(review.user_id) && !isEditingReview ? (
                      <>
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          aria-label="Edit review"
                          onClick={() => {
                            setEditError(null);
                            setEditingTarget({
                              id: review.id,
                              isReply: false,
                              rating: review.rating ?? 5,
                              comment: review.comment,
                            });
                          }}
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </Button>
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon"
                          aria-label="Delete review"
                          onClick={() => {
                            setDeleteError(null);
                            setDeleteTarget({ id: review.id, isReply: false });
                          }}
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </Button>
                      </>
                    ) : null}
                  </div>
                </div>

                {isEditingReview && editingTarget ? (
                  <form onSubmit={handleEditSubmit} className="mt-4 space-y-3">
                    <StarRatingSelector
                      value={editingTarget.rating}
                      onChange={(next) =>
                        setEditingTarget({ ...editingTarget, rating: next })
                      }
                      disabled={updateMutation.isPending}
                    />
                    <Textarea
                      value={editingTarget.comment}
                      onChange={(e) =>
                        setEditingTarget({
                          ...editingTarget,
                          comment: e.target.value,
                        })
                      }
                      disabled={updateMutation.isPending}
                      aria-label="Edit review comment"
                      aria-invalid={Boolean(editError)}
                      aria-describedby={
                        editError ? `edit-${editingTarget.id}-error` : undefined
                      }
                    />
                    {editError ? (
                      <p
                        id={`edit-${editingTarget.id}-error`}
                        role="alert"
                        className="text-xs font-medium text-destructive"
                      >
                        {editError}
                      </p>
                    ) : null}
                    <div className="flex items-center justify-end gap-2">
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        onClick={() => setEditingTarget(null)}
                        disabled={updateMutation.isPending}
                      >
                        Cancel
                      </Button>
                      <Button
                        type="submit"
                        size="sm"
                        disabled={updateMutation.isPending}
                      >
                        {updateMutation.isPending ? "Saving…" : "Save changes"}
                      </Button>
                    </div>
                  </form>
                ) : (
                  <CommentWithMentions
                    text={review.comment}
                    mentions={review.mentions}
                  />
                )}

                {/* Reply form (one-level only, organizer/admin) */}
                {replyingToId === review.id ? (
                  <form
                    onSubmit={(e) => handleReplySubmit(review.id, e)}
                    className="mt-4 rounded-md border bg-muted/30 p-4"
                  >
                    <Label htmlFor={`reply-${review.id}`}>
                      Reply as {user?.role === "admin" ? "admin" : "organizer"}
                    </Label>
                    <Textarea
                      id={`reply-${review.id}`}
                      className="mt-2 min-h-[76px]"
                      placeholder="Write a reply…"
                      value={replyComment}
                      onChange={(e) => setReplyComment(e.target.value)}
                      disabled={replyMutation.isPending}
                      aria-invalid={Boolean(replyError)}
                      aria-describedby={
                        replyError ? `reply-${review.id}-error` : undefined
                      }
                    />
                    {replyError ? (
                      <p
                        id={`reply-${review.id}-error`}
                        role="alert"
                        className="mt-1.5 text-xs font-medium text-destructive"
                      >
                        {replyError}
                      </p>
                    ) : null}
                    <div className="mt-3 flex justify-end gap-2">
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        onClick={() => setReplyingToId(null)}
                        disabled={replyMutation.isPending}
                      >
                        Cancel
                      </Button>
                      <Button
                        type="submit"
                        size="sm"
                        disabled={replyMutation.isPending}
                      >
                        {replyMutation.isPending ? "Posting…" : "Post reply"}
                      </Button>
                    </div>
                  </form>
                ) : null}

                {/* Nested one-level replies */}
                {replies.length > 0 ? (
                  <div className="mt-4 space-y-3 border-l-2 pl-4">
                    {replies.map((reply: ReviewReplyRead) => {
                      const isEditingReply =
                        editingTarget !== null &&
                        editingTarget.isReply &&
                        editingTarget.id === reply.id;

                      return (
                        <div key={reply.id} className="pt-1">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="text-xs font-medium">
                                {reply.author.full_name}
                              </span>
                              <Badge>
                                {reply.author.role === "admin"
                                  ? "Admin"
                                  : "Organizer"}
                              </Badge>
                              <time
                                dateTime={reply.created_at}
                                className="text-xs text-muted-foreground"
                              >
                                {formatRelativeTime(reply.created_at)}
                              </time>
                            </div>
                            {canManage(reply.user_id) && !isEditingReply ? (
                              <div className="flex items-center gap-1.5">
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="icon"
                                  className="h-10 w-10 sm:h-9 sm:w-9"
                                  aria-label="Edit reply"
                                  onClick={() => {
                                    setEditError(null);
                                    setEditingTarget({
                                      id: reply.id,
                                      isReply: true,
                                      rating: 5,
                                      comment: reply.comment,
                                    });
                                  }}
                                >
                                  <Pencil className="h-3.5 w-3.5" />
                                </Button>
                                <Button
                                  type="button"
                                  variant="ghost"
                                  size="icon"
                                  className="h-10 w-10 sm:h-9 sm:w-9"
                                  aria-label="Delete reply"
                                  onClick={() => {
                                    setDeleteError(null);
                                    setDeleteTarget({
                                      id: reply.id,
                                      isReply: true,
                                    });
                                  }}
                                >
                                  <Trash2 className="h-3.5 w-3.5" />
                                </Button>
                              </div>
                            ) : null}
                          </div>

                          {isEditingReply && editingTarget ? (
                            <form
                              onSubmit={handleEditSubmit}
                              className="mt-2 space-y-2"
                            >
                              <Textarea
                                className="min-h-[72px]"
                                value={editingTarget.comment}
                                onChange={(e) =>
                                  setEditingTarget({
                                    ...editingTarget,
                                    comment: e.target.value,
                                  })
                                }
                                disabled={updateMutation.isPending}
                                aria-label="Edit reply comment"
                                aria-invalid={Boolean(editError)}
                                aria-describedby={
                                  editError
                                    ? `edit-${editingTarget.id}-error`
                                    : undefined
                                }
                              />
                              {editError ? (
                                <p
                                  id={`edit-${editingTarget.id}-error`}
                                  role="alert"
                                  className="text-xs font-medium text-destructive"
                                >
                                  {editError}
                                </p>
                              ) : null}
                              <div className="flex justify-end gap-2">
                                <Button
                                  type="button"
                                  variant="secondary"
                                  size="sm"
                                  onClick={() => setEditingTarget(null)}
                                  disabled={updateMutation.isPending}
                                >
                                  Cancel
                                </Button>
                                <Button
                                  type="submit"
                                  size="sm"
                                  disabled={updateMutation.isPending}
                                >
                                  {updateMutation.isPending
                                    ? "Saving…"
                                    : "Save reply"}
                                </Button>
                              </div>
                            </form>
                          ) : (
                            <CommentWithMentions
                              text={reply.comment}
                              mentions={reply.mentions}
                            />
                          )}
                        </div>
                      );
                    })}
                  </div>
                ) : null}
              </article>
            );
          })
        )}
      </div>

      {/* Pagination */}
      {totalPages > 1 ? (
        <>
          <Separator className="mt-6" />
          <nav
            aria-label="Reviews pagination"
            className="mt-4 flex items-center justify-between text-xs text-muted-foreground"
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
        </>
      ) : null}

      {/* Delete confirmation dialog */}
      <Dialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => {
          if (!open && !deleteMutation.isPending) {
            setDeleteTarget(null);
            setDeleteError(null);
          }
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>
              Delete {deleteTarget?.isReply ? "reply" : "review"}?
            </DialogTitle>
            <DialogDescription>
              {deleteTarget?.isReply
                ? "This reply will be removed from the discussion."
                : "This review and any replies under it will be removed."}
            </DialogDescription>
          </DialogHeader>
          {deleteError ? (
            <Alert variant="destructive">
              <AlertCircle className="h-4 w-4" />
              <AlertDescription>{deleteError}</AlertDescription>
            </Alert>
          ) : null}
          <DialogFooter>
            <Button
              type="button"
              variant="secondary"
              onClick={() => setDeleteTarget(null)}
              disabled={deleteMutation.isPending}
            >
              Keep
            </Button>
            <Button
              type="button"
              variant="destructive"
              onClick={() => {
                if (deleteTarget) {
                  deleteMutation.mutate({
                    id: deleteTarget.id,
                    isReply: deleteTarget.isReply,
                  });
                }
              }}
              disabled={deleteMutation.isPending}
            >
              {deleteMutation.isPending ? "Deleting…" : "Delete"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </section>
  );
}
