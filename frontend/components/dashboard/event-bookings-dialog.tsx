"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { AlertCircle } from "lucide-react";
import { useState } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { FilterPills } from "@/components/ui/filter-pills";
import { Skeleton } from "@/components/ui/skeleton";
import { getEventBookings } from "@/lib/api/bookings";
import { ApiError } from "@/lib/api/client";
import type { BookingStatus, OrganizerEventRead } from "@/lib/api/types";
import { formatEventDate, formatPrice } from "@/lib/format";

const PAGE_SIZE = 10;

type StatusFilter = "all" | BookingStatus;

const statusFilters: { value: StatusFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "confirmed", label: "Confirmed" },
  { value: "cancelled", label: "Cancelled" },
];

export function EventBookingsDialog({
  open,
  onOpenChange,
  event,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  event: OrganizerEventRead | null;
}) {
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");

  const eventId = event?.id ?? "";
  const queryParams = {
    page,
    size: PAGE_SIZE,
    status: statusFilter === "all" ? undefined : statusFilter,
  };

  const bookingsQuery = useQuery({
    queryKey: ["event-bookings", eventId, queryParams],
    queryFn: () => getEventBookings(eventId, queryParams),
    enabled: open && Boolean(eventId),
    placeholderData: keepPreviousData,
  });

  const items = bookingsQuery.data?.items ?? [];
  const total = bookingsQuery.data?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <Dialog
      open={open}
      onOpenChange={(nextOpen) => {
        if (!nextOpen) {
          setPage(1);
          setStatusFilter("all");
        }
        onOpenChange(nextOpen);
      }}
    >
      <DialogContent className="max-h-[85vh] max-w-2xl overflow-y-auto">
        <DialogHeader>
          <DialogTitle>Bookings · {event?.title}</DialogTitle>
          <DialogDescription>
            {event
              ? `${event.tickets_sold} of ${event.total_tickets} tickets sold · ${formatPrice(event.revenue)} revenue`
              : "Event bookings"}
          </DialogDescription>
        </DialogHeader>

        <FilterPills
          options={statusFilters}
          value={statusFilter}
          onChange={(st) => {
            setStatusFilter(st);
            setPage(1);
          }}
          ariaLabel="Filter bookings by status"
        />

        {bookingsQuery.isLoading ? (
          <div className="space-y-3">
            <Skeleton className="h-14 w-full" />
            <Skeleton className="h-14 w-full" />
          </div>
        ) : bookingsQuery.isError ? (
          <Alert variant="destructive">
            <AlertCircle className="h-4 w-4" />
            <AlertDescription>
              {bookingsQuery.error instanceof ApiError
                ? bookingsQuery.error.message
                : "Could not load event bookings."}
            </AlertDescription>
          </Alert>
        ) : items.length === 0 ? (
          <div className="rounded-md border border-dashed px-6 py-14 text-center text-xs text-muted-foreground">
            No bookings match this filter.
          </div>
        ) : (
          <div className="divide-y rounded-md border">
            {items.map((booking) => (
              <div
                key={booking.id}
                className="flex flex-col gap-2 p-4 sm:flex-row sm:items-center sm:justify-between"
              >
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium">
                    {booking.user.full_name}
                  </p>
                  <p className="truncate text-xs text-muted-foreground">
                    {booking.user.email}
                  </p>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {formatEventDate(booking.created_at)}
                  </p>
                </div>

                <div className="flex items-center gap-3">
                  <Badge>
                    {booking.status.charAt(0).toUpperCase() +
                      booking.status.slice(1)}
                  </Badge>
                  <div className="text-right">
                    <p className="text-sm font-medium tabular-nums">
                      {booking.quantity}{" "}
                      {booking.quantity === 1 ? "ticket" : "tickets"}
                    </p>
                    <p className="text-xs text-muted-foreground tabular-nums">
                      {formatPrice(booking.total_price)}
                    </p>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}

        {totalPages > 1 ? (
          <nav
            aria-label="Event bookings pagination"
            className="flex items-center justify-between pt-2 text-xs text-muted-foreground"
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
      </DialogContent>
    </Dialog>
  );
}
