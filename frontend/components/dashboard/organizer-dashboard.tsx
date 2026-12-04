"use client";

import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import {
  AlertCircle,
  CalendarPlus,
  CheckCircle2,
  ExternalLink,
  Pencil,
  Search,
  Send,
  Trash2,
  Users,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { EventBookingsDialog } from "@/components/dashboard/event-bookings-dialog";
import { EventFormDialog } from "@/components/dashboard/event-form-dialog";
import { StatsCharts } from "@/components/dashboard/stats-charts";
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
import { Input } from "@/components/ui/input";
import { Separator } from "@/components/ui/separator";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError } from "@/lib/api/client";
import { deleteEvent, getManagedEvents, updateEvent } from "@/lib/api/events";
import type { EventStatus, OrganizerEventRead } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatEventDate, formatPrice } from "@/lib/format";
import { useDebouncedValue } from "@/lib/hooks/use-debounced-value";

const PAGE_SIZE = 10;

type StatusFilter = "all" | EventStatus;

const statusFilters: { value: StatusFilter; label: string }[] = [
  { value: "all", label: "All" },
  { value: "draft", label: "Draft" },
  { value: "published", label: "Published" },
  { value: "cancelled", label: "Cancelled" },
  { value: "completed", label: "Completed" },
];

function formatStatus(status: EventStatus): string {
  return status.charAt(0).toUpperCase() + status.slice(1);
}

export function OrganizerDashboard() {
  const queryClient = useQueryClient();
  const { user, status: authStatus } = useAuth();
  const [page, setPage] = useState(1);
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("all");
  const [search, setSearch] = useState("");
  const debouncedSearch = useDebouncedValue(search, 250);

  const [formOpen, setFormOpen] = useState(false);
  const [editingEvent, setEditingEvent] = useState<OrganizerEventRead | null>(
    null,
  );
  const [bookingsEvent, setBookingsEvent] =
    useState<OrganizerEventRead | null>(null);
  const [cancelTarget, setCancelTarget] = useState<OrganizerEventRead | null>(
    null,
  );
  const [deleteTarget, setDeleteTarget] = useState<OrganizerEventRead | null>(
    null,
  );

  const hasAccess =
    authStatus === "authenticated" &&
    (user?.role === "organizer" || user?.role === "admin");

  const queryParams = {
    page,
    size: PAGE_SIZE,
    status: statusFilter === "all" ? undefined : statusFilter,
    search: debouncedSearch.trim() || undefined,
  };

  const eventsQuery = useQuery({
    queryKey: ["managed-events", queryParams],
    queryFn: () => getManagedEvents(queryParams),
    enabled: hasAccess,
    placeholderData: keepPreviousData,
  });

  const statusMutation = useMutation({
    mutationFn: ({
      eventId,
      status,
    }: {
      eventId: string;
      status: "published" | "cancelled" | "completed";
    }) => updateEvent(eventId, { status }),
    onSuccess: (updated) => {
      toast.success(
        updated.status === "published"
          ? "Event published"
          : updated.status === "completed"
            ? "Event marked completed"
            : "Event cancelled",
      );
      setCancelTarget(null);
      void queryClient.invalidateQueries({ queryKey: ["managed-events"] });
      void queryClient.invalidateQueries({ queryKey: ["events"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard", "stats"] });
      void queryClient.invalidateQueries({ queryKey: ["event", updated.id] });
    },
    onError: (error) => {
      toast.error(
        error instanceof ApiError
          ? error.message
          : "Could not update event status.",
      );
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (eventId: string) => deleteEvent(eventId),
    onSuccess: (_data, eventId) => {
      toast.success("Event deleted");
      setDeleteTarget(null);
      void queryClient.invalidateQueries({ queryKey: ["managed-events"] });
      void queryClient.invalidateQueries({ queryKey: ["events"] });
      void queryClient.invalidateQueries({ queryKey: ["dashboard", "stats"] });
      void queryClient.invalidateQueries({ queryKey: ["event", eventId] });
    },
    onError: (error) => {
      toast.error(
        error instanceof ApiError
          ? error.message
          : "Could not delete this event.",
      );
    },
  });

  if (authStatus === "loading") {
    return (
      <div className="page-shell space-y-8">
        <Skeleton className="h-9 w-64" />
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((i) => (
            <Skeleton key={i} className="h-24 w-full rounded-lg" />
          ))}
        </div>
        <Skeleton className="h-72 w-full rounded-lg" />
      </div>
    );
  }

  if (!hasAccess) {
    return (
      <div className="page-shell">
        <Alert variant="destructive" className="max-w-xl">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Access restricted</AlertTitle>
          <AlertDescription className="space-y-3">
            <p>
              The organizer dashboard is available only to organizer and admin
              accounts.
            </p>
            <Button variant="secondary" size="sm" asChild>
              <Link href="/events">Back to events</Link>
            </Button>
          </AlertDescription>
        </Alert>
      </div>
    );
  }

  const items = eventsQuery.data?.items ?? [];
  const total = eventsQuery.data?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="page-shell space-y-10">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-page-title tracking-tight">
            Organizer dashboard
          </h1>
          <p className="mt-1.5 text-sm text-muted-foreground">
            Create and manage events, inspect ticket bookings, and track sales.
          </p>
        </div>

        <Button
          type="button"
          onClick={() => {
            setEditingEvent(null);
            setFormOpen(true);
          }}
        >
          <CalendarPlus className="h-4 w-4" aria-hidden="true" />
          Create event
        </Button>
      </div>

      <StatsCharts
        title={
          user?.role === "admin"
            ? "Platform sales overview"
            : "Your sales overview"
        }
        enabled={hasAccess}
      />

      <Separator />

      <section className="space-y-5" aria-labelledby="managed-events-heading">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div>
            <h2
              id="managed-events-heading"
              className="text-section-title tracking-tight"
            >
              Managed events
            </h2>
            <p className="mt-1 text-xs text-muted-foreground">
              {total} {total === 1 ? "event" : "events"}
            </p>
          </div>

          <div className="relative w-full md:w-72">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground"
              aria-hidden="true"
            />
            <Input
              type="search"
              placeholder="Search your events"
              aria-label="Search your events"
              className="pl-9"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value);
                setPage(1);
              }}
            />
          </div>
        </div>

        <FilterPills
          options={statusFilters}
          value={statusFilter}
          onChange={(next) => {
            setStatusFilter(next);
            setPage(1);
          }}
          ariaLabel="Filter managed events by status"
        />

        {eventsQuery.isLoading ? (
          <div className="space-y-3">
            {[1, 2, 3].map((row) => (
              <Skeleton key={row} className="h-24 w-full rounded-lg" />
            ))}
          </div>
        ) : eventsQuery.isError ? (
          <Alert variant="destructive">
            <AlertCircle className="h-4 w-4" />
            <AlertTitle>Could not load managed events</AlertTitle>
            <AlertDescription className="flex flex-wrap items-center justify-between gap-3">
              <span>
                {eventsQuery.error instanceof ApiError
                  ? eventsQuery.error.message
                  : "Please try again in a moment."}
              </span>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => void eventsQuery.refetch()}
              >
                Retry
              </Button>
            </AlertDescription>
          </Alert>
        ) : items.length === 0 ? (
          <div className="rounded-lg border border-dashed px-6 py-14 text-center">
            <p className="text-sm font-medium">No events found</p>
            <p className="mt-1 text-xs text-muted-foreground">
              {statusFilter !== "all" || search.trim()
                ? "Try adjusting your search or status filter."
                : "Create your first event to start selling tickets."}
            </p>
          </div>
        ) : (
          <div className="space-y-3">
            {items.map((ev) => {
              const isEditable =
                ev.status === "draft" || ev.status === "published";

              return (
                <article
                  key={ev.id}
                  className="rounded-lg border p-5 transition-colors"
                >
                  <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
                    <div className="min-w-0 space-y-1.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge>{formatStatus(ev.status)}</Badge>
                        {ev.category ? (
                          <Badge>{ev.category.name}</Badge>
                        ) : null}
                      </div>

                      <div className="flex items-center gap-2">
                        <h3 className="truncate text-base font-medium">
                          {ev.title}
                        </h3>
                        {ev.status === "published" ? (
                          <Link
                            href={`/events/${ev.id}`}
                            aria-label={`View ${ev.title}`}
                            className="text-muted-foreground hover:text-foreground"
                          >
                            <ExternalLink
                              className="h-3.5 w-3.5"
                              aria-hidden="true"
                            />
                          </Link>
                        ) : null}
                      </div>

                      <p className="text-xs text-muted-foreground">
                        {formatEventDate(ev.starts_at)} · {ev.venue}
                      </p>
                    </div>

                    <div className="flex flex-wrap items-center gap-6">
                      <div className="grid w-full grid-cols-2 gap-4 text-xs sm:w-auto sm:grid-cols-3 sm:gap-5">
                        <div>
                          <p className="text-muted-foreground">Sold</p>
                          <p className="mt-0.5 text-sm font-medium tabular-nums">
                            {ev.tickets_sold} / {ev.total_tickets}
                          </p>
                        </div>
                        <div>
                          <p className="text-muted-foreground">Revenue</p>
                          <p className="mt-0.5 text-sm font-medium tabular-nums">
                            {formatPrice(ev.revenue)}
                          </p>
                        </div>
                        <div>
                          <p className="text-muted-foreground">Bookings</p>
                          <p className="mt-0.5 text-sm font-medium tabular-nums">
                            {ev.bookings_count}
                          </p>
                        </div>
                      </div>

                      <div className="flex flex-wrap items-center gap-2">
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          onClick={() => setBookingsEvent(ev)}
                        >
                          <Users className="h-3.5 w-3.5" aria-hidden="true" />
                          Bookings
                        </Button>

                        {isEditable ? (
                          <Button
                            type="button"
                            variant="secondary"
                            size="sm"
                            onClick={() => {
                              setEditingEvent(ev);
                              setFormOpen(true);
                            }}
                          >
                            <Pencil
                              className="h-3.5 w-3.5"
                              aria-hidden="true"
                            />
                            Edit
                          </Button>
                        ) : null}

                        {ev.status === "draft" ? (
                          <Button
                            type="button"
                            size="sm"
                            disabled={statusMutation.isPending}
                            onClick={() =>
                              statusMutation.mutate({
                                eventId: ev.id,
                                status: "published",
                              })
                            }
                          >
                            <Send className="h-3.5 w-3.5" aria-hidden="true" />
                            Publish
                          </Button>
                        ) : null}

                        {ev.status === "published" ? (
                          <Button
                            type="button"
                            variant="secondary"
                            size="sm"
                            disabled={statusMutation.isPending}
                            onClick={() =>
                              statusMutation.mutate({
                                eventId: ev.id,
                                status: "completed",
                              })
                            }
                          >
                            <CheckCircle2
                              className="h-3.5 w-3.5"
                              aria-hidden="true"
                            />
                            Mark completed
                          </Button>
                        ) : null}

                        {isEditable ? (
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            disabled={statusMutation.isPending}
                            onClick={() => setCancelTarget(ev)}
                          >
                            <XCircle
                              className="h-3.5 w-3.5"
                              aria-hidden="true"
                            />
                            Cancel
                          </Button>
                        ) : null}

                        {ev.tickets_sold === 0 ? (
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            disabled={deleteMutation.isPending}
                            onClick={() => setDeleteTarget(ev)}
                          >
                            <Trash2
                              className="h-3.5 w-3.5"
                              aria-hidden="true"
                            />
                            Delete
                          </Button>
                        ) : null}
                      </div>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        )}

        {totalPages > 1 ? (
          <nav
            aria-label="Managed events pagination"
            className="flex items-center justify-between border-t pt-4 text-xs text-muted-foreground"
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
      </section>

      <EventFormDialog
        open={formOpen}
        onOpenChange={setFormOpen}
        event={editingEvent}
      />

      <EventBookingsDialog
        open={Boolean(bookingsEvent)}
        onOpenChange={(open) => {
          if (!open) setBookingsEvent(null);
        }}
        event={bookingsEvent}
      />

      <Dialog
        open={Boolean(cancelTarget)}
        onOpenChange={(open) => {
          if (!open && !statusMutation.isPending) {
            setCancelTarget(null);
          }
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Cancel event?</DialogTitle>
            <DialogDescription>
              Cancelling &ldquo;{cancelTarget?.title}&rdquo; is permanent and
              notifies all active ticket holders.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              type="button"
              variant="secondary"
              onClick={() => setCancelTarget(null)}
              disabled={statusMutation.isPending}
            >
              Keep event
            </Button>
            <Button
              type="button"
              variant="destructive"
              disabled={statusMutation.isPending}
              onClick={() => {
                if (cancelTarget) {
                  statusMutation.mutate({
                    eventId: cancelTarget.id,
                    status: "cancelled",
                  });
                }
              }}
            >
              {statusMutation.isPending ? "Cancelling…" : "Cancel event"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => {
          if (!open && !deleteMutation.isPending) {
            setDeleteTarget(null);
          }
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete event?</DialogTitle>
            <DialogDescription>
              Soft-deleting &ldquo;{deleteTarget?.title}&rdquo; hides it from
              the public catalogue and organizer dashboard. Events with active
              bookings must be cancelled first.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              type="button"
              variant="secondary"
              onClick={() => setDeleteTarget(null)}
              disabled={deleteMutation.isPending}
            >
              Keep event
            </Button>
            <Button
              type="button"
              variant="destructive"
              disabled={deleteMutation.isPending}
              onClick={() => {
                if (deleteTarget) {
                  deleteMutation.mutate(deleteTarget.id);
                }
              }}
            >
              {deleteMutation.isPending ? "Deleting…" : "Delete event"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
