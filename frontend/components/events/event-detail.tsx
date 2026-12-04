"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  ArrowLeft,
  CalendarDays,
  CheckCircle2,
  Loader2,
  MapPin,
  Minus,
  Plus,
  Tag,
} from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { toast } from "sonner";

import { EventReviews } from "@/components/events/event-reviews";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { createBooking } from "@/lib/api/bookings";
import { ApiError } from "@/lib/api/client";
import { getEvent } from "@/lib/api/events";
import type { BookingRead, EventDetailRead } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";
import {
  formatAvailability,
  formatEventDate,
  formatPrice,
} from "@/lib/format";
import { getWebSocketBaseUrl, useWebSocket } from "@/lib/hooks/use-websocket";
import { cn } from "@/lib/utils";

export function EventDetailSkeleton() {
  return (
    <div className="page-shell">
      <Skeleton className="h-4 w-24" />
      <div className="mt-8 grid gap-10 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div>
          <Skeleton className="h-5 w-24 rounded-full" />
          <Skeleton className="mt-4 h-9 w-3/4" />
          <Skeleton className="mt-3 h-4 w-40" />
          <div className="mt-8 border-y py-6">
            <Skeleton className="h-4 w-full" />
          </div>
          <Skeleton className="mt-8 h-4 w-full" />
          <Skeleton className="mt-2 h-4 w-full" />
          <Skeleton className="mt-2 h-4 w-2/3" />
        </div>
        <div>
          <Skeleton className="h-4 w-24" />
          <Skeleton className="mt-3 h-8 w-40" />
          <Skeleton className="mt-6 h-10 w-full" />
        </div>
      </div>
    </div>
  );
}

export function EventDetail() {
  const params = useParams<{ id: string }>();
  const eventId = params.id;
  const queryClient = useQueryClient();
  const { user, status: authStatus } = useAuth();

  const [quantity, setQuantity] = useState(1);
  const [bookingError, setBookingError] = useState<string | null>(null);
  const [recentBooking, setRecentBooking] = useState<BookingRead | null>(null);
  const [availabilityPulseKey, setAvailabilityPulseKey] = useState(0);

  const query = useQuery({
    queryKey: ["event", eventId],
    queryFn: () => getEvent(eventId),
    enabled: Boolean(eventId),
    retry: false,
  });

  const handleAvailabilityMessage = useCallback(
    (payload: {
      type?: string;
      event_id?: string;
      tickets_available?: number;
    }) => {
      if (
        payload.type !== "tickets_available" ||
        typeof payload.tickets_available !== "number"
      ) {
        return;
      }
      const nextAvailable = payload.tickets_available;
      queryClient.setQueryData<EventDetailRead>(
        ["event", eventId],
        (current) => {
          if (!current || current.tickets_available === nextAvailable) {
            return current;
          }
          setAvailabilityPulseKey((key) => key + 1);
          return {
            ...current,
            tickets_available: nextAvailable,
          };
        },
      );
      void queryClient.invalidateQueries({ queryKey: ["events"] });
    },
    [eventId, queryClient],
  );

  const wsUrl =
    eventId && query.data
      ? `${getWebSocketBaseUrl()}/ws/events/${eventId}`
      : null;

  const { status: wsStatus } = useWebSocket<{
    type?: string;
    event_id?: string;
    tickets_available?: number;
  }>(wsUrl, {
    enabled: Boolean(wsUrl),
    onMessage: handleAvailabilityMessage,
  });

  const availableTickets = query.data?.tickets_available ?? 0;

  useEffect(() => {
    if (availableTickets > 0) {
      setQuantity((current) => Math.min(Math.max(1, current), availableTickets));
    } else {
      setQuantity(1);
    }
  }, [availableTickets]);

  const bookMutation = useMutation({
    mutationFn: (requestedQuantity: number) =>
      createBooking(eventId, { quantity: requestedQuantity }),
    onMutate: () => {
      setBookingError(null);
    },
    onSuccess: (booking) => {
      setRecentBooking(booking);
      setQuantity(1);
      toast.success(
        `Booked ${booking.quantity} ${booking.quantity === 1 ? "ticket" : "tickets"}`,
      );
      void queryClient.invalidateQueries({ queryKey: ["event", eventId] });
      void queryClient.invalidateQueries({ queryKey: ["events"] });
      void queryClient.invalidateQueries({ queryKey: ["bookings"] });
    },
    onError: (error) => {
      const message =
        error instanceof ApiError
          ? error.message
          : "Could not complete your booking. Please try again.";
      setBookingError(message);

      if (error instanceof ApiError && error.status === 409) {
        void queryClient.invalidateQueries({ queryKey: ["event", eventId] });
        void queryClient.invalidateQueries({ queryKey: ["events"] });
      }
    },
  });

  if (query.isLoading) {
    return <EventDetailSkeleton />;
  }

  if (query.isError || !query.data) {
    const notFound =
      query.error instanceof ApiError && query.error.status === 404;

    return (
      <div className="page-shell">
        <Button variant="ghost" size="sm" asChild className="-ml-3">
          <Link href="/events">
            <ArrowLeft className="h-4 w-4" />
            All events
          </Link>
        </Button>
        <Alert variant="destructive" className="mt-8 max-w-xl">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>
            {notFound ? "Event not found" : "Could not load this event"}
          </AlertTitle>
          <AlertDescription>
            {notFound
              ? "This event may have been removed or is no longer published."
              : "Please try again in a moment."}
          </AlertDescription>
        </Alert>
      </div>
    );
  }

  const event = query.data;
  const soldOut = event.tickets_available <= 0;
  const eventStartsAtMs = new Date(event.starts_at).getTime();
  const hasStarted =
    !Number.isNaN(eventStartsAtMs) && eventStartsAtMs <= Date.now();
  const isBookable =
    event.status === "published" && !soldOut && !hasStarted;
  const unitPrice = Number(event.price);
  const totalAmount = Number.isFinite(unitPrice)
    ? formatPrice(((Math.round(unitPrice * 100) * quantity) / 100).toFixed(2))
    : formatPrice(event.price);

  function updateQuantity(next: number) {
    setBookingError(null);
    if (event.tickets_available <= 0) {
      setQuantity(1);
      return;
    }
    const clamped = Math.min(Math.max(1, next), event.tickets_available);
    setQuantity(clamped);
  }

  function handleBookingSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!isBookable || bookMutation.isPending) return;
    bookMutation.mutate(quantity);
  }

  return (
    <div className="page-shell">
      <Button variant="ghost" size="sm" asChild className="-ml-3">
        <Link href="/events">
          <ArrowLeft className="h-4 w-4" />
          All events
        </Link>
      </Button>

      <div className="mt-6 grid gap-10 lg:grid-cols-[minmax(0,1fr)_320px] lg:gap-16">
        <article>
          <div className="flex flex-wrap items-center gap-2">
            {event.status === "cancelled" ? (
              <Badge variant="default">Cancelled</Badge>
            ) : event.status === "completed" ? (
              <Badge variant="secondary">Completed</Badge>
            ) : null}
            {event.category ? (
              <Badge>{event.category.name}</Badge>
            ) : (
              <Badge>Event</Badge>
            )}
            {event.tags?.map((tag) => (
              <Badge key={tag.id}>
                <Tag className="mr-1 h-3 w-3" aria-hidden="true" />
                {tag.name}
              </Badge>
            ))}
          </div>

          <h1 className="mt-4 text-page-title tracking-tight">
            {event.title}
          </h1>
          <p className="mt-2 text-sm text-muted-foreground">
            Hosted by {event.organizer.full_name}
          </p>

          <dl className="mt-8 grid gap-x-8 gap-y-5 border-y py-6 sm:grid-cols-3">
            <div>
              <dt className="text-xs text-muted-foreground">Date</dt>
              <dd className="mt-1 flex items-start gap-2 text-sm">
                <CalendarDays
                  className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground"
                  aria-hidden="true"
                />
                {formatEventDate(event.starts_at)}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">Venue</dt>
              <dd className="mt-1 flex items-start gap-2 text-sm">
                <MapPin
                  className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground"
                  aria-hidden="true"
                />
                {event.venue}
              </dd>
            </div>
            <div>
              <dt className="text-xs text-muted-foreground">Price</dt>
              <dd className="mt-1 text-sm">
                {formatPrice(event.price)}
                <span className="ml-1 text-muted-foreground">per ticket</span>
              </dd>
            </div>
          </dl>

          <section className="mt-8">
            <h2 className="text-section-title tracking-tight">
              About this event
            </h2>
            <p className="mt-3 max-w-2xl whitespace-pre-line text-[15px] leading-7 text-muted-foreground">
              {event.description}
            </p>
          </section>

          <EventReviews eventId={event.id} organizerId={event.organizer_id} />
        </article>

        <aside className="lg:sticky lg:top-8 lg:self-start">
          <div className="rounded-lg border p-6">
            <div className="flex items-center justify-between gap-2">
              <p className="text-xs text-muted-foreground">Availability</p>
              {wsStatus === "open" ? (
                <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-muted-foreground">
                  <span
                    className="h-1.5 w-1.5 rounded-full bg-foreground"
                    aria-hidden="true"
                  />
                  Live
                </span>
              ) : null}
            </div>
            <p
              key={availabilityPulseKey}
              aria-live="polite"
              className={cn(
                "mt-1.5 rounded-sm text-2xl font-semibold tracking-tight tabular-nums",
                availabilityPulseKey > 0 && "ticket-count-flash",
              )}
            >
              {formatAvailability(
                event.tickets_available,
                event.total_tickets,
              )}
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              {event.status === "cancelled"
                ? "This event has been cancelled."
                : event.status === "completed"
                  ? "This event has completed."
                  : hasStarted
                    ? "This event has already started."
                    : soldOut
                      ? "This event has no tickets remaining."
                      : `${formatPrice(event.price)} per ticket`}
            </p>

            <Separator className="my-5" />

            {recentBooking ? (
              <Alert className="mb-5">
                <CheckCircle2 className="h-4 w-4" />
                <AlertTitle>Booking confirmed</AlertTitle>
                <AlertDescription className="space-y-2">
                  <p>
                    Reserved {recentBooking.quantity}{" "}
                    {recentBooking.quantity === 1 ? "ticket" : "tickets"} for{" "}
                    {formatPrice(recentBooking.total_price)}.
                  </p>
                  <Link
                    href="/bookings"
                    className="inline-block text-xs font-medium text-foreground underline underline-offset-4"
                  >
                    View in My bookings
                  </Link>
                </AlertDescription>
              </Alert>
            ) : null}

            {bookingError ? (
              <Alert id="booking-error" variant="destructive" className="mb-5">
                <AlertCircle className="h-4 w-4" />
                <AlertDescription>{bookingError}</AlertDescription>
              </Alert>
            ) : null}

            {!isBookable ? (
              <div className="space-y-3">
                <Button type="button" className="w-full" disabled>
                  {event.status === "cancelled"
                    ? "Event cancelled"
                    : event.status === "completed"
                      ? "Event completed"
                      : hasStarted
                        ? "Event has started"
                        : soldOut
                          ? "Sold out"
                          : "Unavailable"}
                </Button>
                <p className="text-xs leading-relaxed text-muted-foreground">
                  {event.status === "cancelled"
                    ? "This event was cancelled by the organizer and is not accepting bookings."
                    : event.status === "completed"
                      ? "This event has already concluded. You can still read or leave reviews below."
                      : hasStarted
                        ? "Booking closes once an event begins."
                        : "Explore other upcoming events in the catalogue."}
                </p>
              </div>
            ) : authStatus === "loading" ? (
              <Skeleton className="h-10 w-full" />
            ) : !user ? (
              <div className="space-y-3">
                <Button asChild className="w-full">
                  <Link
                    href={`/login?next=${encodeURIComponent(`/events/${event.id}`)}`}
                  >
                    Sign in to book tickets
                  </Link>
                </Button>
                <p className="text-xs leading-relaxed text-muted-foreground">
                  Sign in or{" "}
                  <Link
                    href="/register"
                    className="underline underline-offset-4 hover:text-foreground"
                  >
                    create an account
                  </Link>{" "}
                  to reserve your seats.
                </p>
              </div>
            ) : (
              <form onSubmit={handleBookingSubmit} className="space-y-5">
                <div className="space-y-2">
                  <Label htmlFor="ticket-quantity">Tickets</Label>
                  <div className="flex items-center gap-2">
                    <Button
                      type="button"
                      variant="secondary"
                      size="icon"
                      onClick={() => updateQuantity(quantity - 1)}
                      disabled={quantity <= 1 || bookMutation.isPending}
                      aria-label="Decrease ticket quantity"
                    >
                      <Minus className="h-4 w-4" />
                    </Button>
                    <Input
                      id="ticket-quantity"
                      type="number"
                      inputMode="numeric"
                      min={1}
                      max={event.tickets_available}
                      value={quantity}
                      aria-invalid={Boolean(bookingError)}
                      aria-describedby={bookingError ? "booking-error" : undefined}
                      disabled={bookMutation.isPending}
                      onChange={(e) => {
                        const parsed = Number.parseInt(e.target.value, 10);
                        if (!Number.isNaN(parsed)) {
                          updateQuantity(parsed);
                        }
                      }}
                      className="text-center tabular-nums"
                    />
                    <Button
                      type="button"
                      variant="secondary"
                      size="icon"
                      onClick={() => updateQuantity(quantity + 1)}
                      disabled={
                        quantity >= event.tickets_available ||
                        bookMutation.isPending
                      }
                      aria-label="Increase ticket quantity"
                    >
                      <Plus className="h-4 w-4" />
                    </Button>
                  </div>
                </div>

                <div className="flex items-baseline justify-between border-t pt-4">
                  <span className="text-sm text-muted-foreground">Total</span>
                  <span className="text-lg font-semibold tabular-nums">
                    {totalAmount}
                  </span>
                </div>

                <Button
                  type="submit"
                  className="w-full"
                  disabled={bookMutation.isPending}
                >
                  {bookMutation.isPending ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin" />
                      Reserving…
                    </>
                  ) : (
                    `Book ${quantity} ${quantity === 1 ? "ticket" : "tickets"}`
                  )}
                </Button>
              </form>
            )}
          </div>
        </aside>
      </div>
    </div>
  );
}
