"use client";

import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  AlertCircle,
  CalendarDays,
  Loader2,
  MapPin,
  Ticket,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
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
import { FilterPills } from "@/components/ui/filter-pills";
import { Skeleton } from "@/components/ui/skeleton";
import { cancelBooking, getMyBookings } from "@/lib/api/bookings";
import { ApiError } from "@/lib/api/client";
import type { BookingRead, BookingStatus } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatEventDate, formatPrice } from "@/lib/format";

const PAGE_SIZE = 10;

type StatusFilter = "all" | BookingStatus;

const statusFilters: { value: StatusFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "confirmed", label: "Confirmed" },
  { value: "cancelled", label: "Cancelled" },
];

function BookingRowSkeleton() {
  return (
    <div className="rounded-lg border p-5">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start sm:justify-between">
        <div className="space-y-2">
          <Skeleton className="h-5 w-24 rounded-full" />
          <Skeleton className="h-5 w-64" />
          <Skeleton className="h-4 w-48" />
        </div>
        <div className="flex items-center gap-3">
          <Skeleton className="h-5 w-20" />
          <Skeleton className="h-9 w-28" />
        </div>
      </div>
    </div>
  );
}

function formatBookingStatus(status: BookingStatus): string {
  return status.charAt(0).toUpperCase() + status.slice(1);
}

export function MyBookings() {
  const queryClient = useQueryClient();
  const { status: authStatus } = useAuth();
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [bookingToCancel, setBookingToCancel] = useState<BookingRead | null>(
    null,
  );
  const [cancelError, setCancelError] = useState<string | null>(null);

  const queryParams = {
    page,
    size: PAGE_SIZE,
    status: statusFilter === "all" ? undefined : statusFilter,
  };

  const bookingsQuery = useQuery({
    queryKey: ["bookings", queryParams],
    queryFn: () => getMyBookings(queryParams),
    enabled: authStatus === "authenticated",
    placeholderData: keepPreviousData,
  });

  const cancelMutation = useMutation({
    mutationFn: (bookingId: string) => cancelBooking(bookingId),
    onMutate: () => {
      setCancelError(null);
    },
    onSuccess: (cancelled) => {
      toast.success("Booking cancelled and tickets released");
      setBookingToCancel(null);
      void queryClient.invalidateQueries({ queryKey: ["bookings"] });
      void queryClient.invalidateQueries({ queryKey: ["events"] });
      void queryClient.invalidateQueries({
        queryKey: ["event", cancelled.event_id],
      });
    },
    onError: (error) => {
      setCancelError(
        error instanceof ApiError
          ? error.message
          : "Could not cancel this booking. Please try again.",
      );
    },
  });

  const total = bookingsQuery.data?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const items = bookingsQuery.data?.items ?? [];
  const isLoading = authStatus === "loading" || bookingsQuery.isLoading;

  const errorMessage =
    bookingsQuery.error instanceof ApiError
      ? bookingsQuery.error.message
      : "Your bookings could not be loaded.";

  function handleFilterChange(next: StatusFilter) {
    setStatusFilter(next);
    setPage(1);
  }

  if (authStatus === "anonymous") {
    return (
      <div className="page-shell">
        <div className="rounded-lg border border-dashed px-6 py-14 text-center">
          <Ticket
            className="mx-auto h-6 w-6 text-muted-foreground"
            aria-hidden="true"
          />
          <h1 className="mt-3 text-base font-medium">Sign in required</h1>
          <p className="mx-auto mt-1 max-w-sm text-sm leading-relaxed text-muted-foreground">
            Sign in to view and manage your ticket bookings.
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
      <div className="max-w-2xl">
        <h1 className="text-page-title tracking-tight">My bookings</h1>
        <p className="mt-2 text-sm leading-relaxed text-muted-foreground sm:text-base">
          Review your reserved tickets and cancel bookings if your plans change.
        </p>
      </div>

      <div className="mt-8 flex flex-wrap items-center justify-between gap-4 border-b pb-4">
        <FilterPills
          options={statusFilters}
          value={statusFilter}
          onChange={handleFilterChange}
          ariaLabel="Filter bookings by status"
        />

        <p className="text-sm text-muted-foreground" aria-live="polite">
          {isLoading
            ? "Loading bookings…"
            : `${total} ${total === 1 ? "booking" : "bookings"}`}
        </p>
      </div>

      {bookingsQuery.isError ? (
        <Alert variant="destructive" className="mt-6">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Could not load bookings</AlertTitle>
          <AlertDescription>
            <p>{errorMessage}</p>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              className="mt-3"
              onClick={() => void bookingsQuery.refetch()}
            >
              Try again
            </Button>
          </AlertDescription>
        </Alert>
      ) : null}

      {isLoading ? (
        <div className="mt-6 space-y-4">
          {Array.from({ length: 3 }).map((_, index) => (
            <BookingRowSkeleton key={index} />
          ))}
        </div>
      ) : null}

      {!isLoading && !bookingsQuery.isError && total === 0 ? (
        <div className="mt-10 rounded-lg border border-dashed px-6 py-14 text-center">
          <Ticket
            className="mx-auto h-6 w-6 text-muted-foreground"
            aria-hidden="true"
          />
          <p className="mt-3 text-sm font-medium">
            {statusFilter === "all"
              ? "No bookings yet"
              : `No ${statusFilter} bookings`}
          </p>
          <p className="mx-auto mt-1 max-w-sm text-sm leading-relaxed text-muted-foreground">
            {statusFilter === "all"
              ? "Browse upcoming events to reserve your first tickets."
              : "Switch the filter to see your other bookings."}
          </p>
          <div className="mt-5">
            {statusFilter === "all" ? (
              <Button size="sm" asChild>
                <Link href="/events">Browse events</Link>
              </Button>
            ) : (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => handleFilterChange("all")}
              >
                Show all bookings
              </Button>
            )}
          </div>
        </div>
      ) : null}

      {!isLoading && !bookingsQuery.isError && items.length > 0 ? (
        <ul className="mt-6 space-y-4">
          {items.map((booking) => {
            const isCancelled = booking.status === "cancelled";
            const startsAtMs = new Date(booking.event.starts_at).getTime();
            const hasStarted =
              !Number.isNaN(startsAtMs) && startsAtMs <= Date.now();
            const isEventPublished = booking.event.status === "published";
            const canCancel = !isCancelled && isEventPublished && !hasStarted;

            return (
              <li
                key={booking.id}
                className="rounded-lg border p-5 transition-colors"
              >
                <div className="flex flex-col gap-5 sm:flex-row sm:items-start sm:justify-between">
                  <div className="min-w-0 space-y-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant={isCancelled ? "outline" : "default"}>
                        {formatBookingStatus(booking.status)}
                      </Badge>
                      {booking.event.category ? (
                        <Badge variant="outline">
                          {booking.event.category.name}
                        </Badge>
                      ) : null}
                    </div>

                    <h2 className="text-[17px] font-medium leading-snug tracking-tight">
                      <Link
                        href={`/events/${booking.event.id}`}
                        className="underline-offset-4 hover:underline"
                      >
                        {booking.event.title}
                      </Link>
                    </h2>

                    <div className="flex flex-wrap gap-x-5 gap-y-1.5 text-xs text-muted-foreground">
                      <span className="inline-flex items-center gap-1.5">
                        <CalendarDays
                          className="h-3.5 w-3.5 shrink-0"
                          aria-hidden="true"
                        />
                        {formatEventDate(booking.event.starts_at)}
                      </span>
                      <span className="inline-flex items-center gap-1.5">
                        <MapPin
                          className="h-3.5 w-3.5 shrink-0"
                          aria-hidden="true"
                        />
                        {booking.event.venue}
                      </span>
                    </div>
                  </div>

                  <div className="flex flex-row items-center justify-between gap-4 border-t pt-4 sm:flex-col sm:items-end sm:border-t-0 sm:pt-0">
                    <div className="text-left sm:text-right">
                      <p className="text-sm font-semibold tabular-nums">
                        {formatPrice(booking.total_price)}
                      </p>
                      <p className="text-xs text-muted-foreground">
                        {booking.quantity}{" "}
                        {booking.quantity === 1 ? "ticket" : "tickets"}
                      </p>
                    </div>

                    {!isCancelled ? (
                      canCancel ? (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          onClick={() => {
                            setCancelError(null);
                            setBookingToCancel(booking);
                          }}
                        >
                          Cancel booking
                        </Button>
                      ) : (
                        <div className="flex flex-col items-end gap-1">
                          <Button
                            type="button"
                            variant="secondary"
                            size="sm"
                            disabled
                          >
                            Cancel booking
                          </Button>
                          <p className="text-[11px] text-muted-foreground">
                            {!isEventPublished
                              ? "Event is not published."
                              : "Cannot cancel after event start."}
                          </p>
                        </div>
                      )
                    ) : null}
                  </div>
                </div>
              </li>
            );
          })}
        </ul>
      ) : null}

      {!bookingsQuery.isError && total > PAGE_SIZE ? (
        <nav
          className="mt-10 flex items-center justify-between border-t pt-5"
          aria-label="Pagination"
        >
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={page <= 1}
            onClick={() => setPage((current) => Math.max(1, current - 1))}
          >
            Previous
          </Button>
          <p className="text-sm text-muted-foreground">
            Page {page} of {totalPages}
          </p>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={page >= totalPages}
            onClick={() =>
              setPage((current) => Math.min(totalPages, current + 1))
            }
          >
            Next
          </Button>
        </nav>
      ) : null}

      <Dialog
        open={Boolean(bookingToCancel)}
        onOpenChange={(open) => {
          if (!open && !cancelMutation.isPending) {
            setBookingToCancel(null);
            setCancelError(null);
          }
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Cancel this booking?</DialogTitle>
            <DialogDescription>
              {bookingToCancel
                ? `This will cancel your reservation for ${bookingToCancel.quantity} ${bookingToCancel.quantity === 1 ? "ticket" : "tickets"} to "${bookingToCancel.event.title}" (${formatPrice(bookingToCancel.total_price)}) and return the seats to the event pool.`
                : ""}
            </DialogDescription>
          </DialogHeader>

          {cancelError ? (
            <Alert variant="destructive">
              <AlertCircle className="h-4 w-4" />
              <AlertDescription>{cancelError}</AlertDescription>
            </Alert>
          ) : null}

          <DialogFooter>
            <Button
              type="button"
              variant="secondary"
              disabled={cancelMutation.isPending}
              onClick={() => {
                setBookingToCancel(null);
                setCancelError(null);
              }}
            >
              Keep booking
            </Button>
            <Button
              type="button"
              variant="destructive"
              disabled={!bookingToCancel || cancelMutation.isPending}
              onClick={() => {
                if (bookingToCancel) {
                  cancelMutation.mutate(bookingToCancel.id);
                }
              }}
            >
              {cancelMutation.isPending ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Cancelling…
                </>
              ) : (
                "Confirm cancellation"
              )}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
