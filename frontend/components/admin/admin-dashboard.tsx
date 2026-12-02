"use client";

import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { AlertCircle, ShieldAlert, X } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { StatsCharts } from "@/components/dashboard/stats-charts";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import {
  getAdminUsers,
  getAuditLogs,
  updateAdminUser,
} from "@/lib/api/admin";
import { ApiError } from "@/lib/api/client";
import type { UserRead, UserRole } from "@/lib/api/types";
import { useAuth } from "@/lib/auth/auth-provider";
import { formatEventDate, formatRole } from "@/lib/format";
import { useDebouncedValue } from "@/lib/hooks/use-debounced-value";
import { cn } from "@/lib/utils";

const USERS_LIMIT = 20;
const AUDIT_PAGE_SIZE = 20;

type AdminTab = "users" | "audit" | "stats";

const AUDIT_ACTIONS = [
  "all",
  "EVENT_CREATE",
  "EVENT_UPDATE",
  "EVENT_CANCEL",
  "EVENT_DELETE",
  "BOOKING_CREATE",
  "BOOKING_CANCEL",
  "ADMIN_UPDATE_USER",
  "REVIEW_CREATE",
  "REVIEW_REPLY_CREATE",
  "REVIEW_UPDATE",
  "REVIEW_DELETE",
] as const;

const AUDIT_ENTITY_TYPES = [
  "all",
  "Event",
  "Booking",
  "User",
  "Review",
  "Category",
  "Tag",
] as const;

function UsersPanel({
  currentUserId,
  enabled,
}: {
  currentUserId: string;
  enabled: boolean;
}) {
  const queryClient = useQueryClient();
  const [includeDeleted, setIncludeDeleted] = useState(false);
  const [offset, setOffset] = useState(0);
  const [confirmToggleUser, setConfirmToggleUser] = useState<UserRead | null>(
    null,
  );

  const usersQuery = useQuery({
    queryKey: ["admin", "users", { includeDeleted, offset }],
    queryFn: () =>
      getAdminUsers({
        include_deleted: includeDeleted,
        limit: USERS_LIMIT,
        offset,
      }),
    enabled,
    placeholderData: keepPreviousData,
  });

  const updateUserMutation = useMutation({
    mutationFn: ({
      userId,
      payload,
    }: {
      userId: string;
      payload: { role?: UserRole; is_active?: boolean };
    }) => updateAdminUser(userId, payload),
    onSuccess: (updated) => {
      toast.success(`Updated ${updated.full_name}`);
      setConfirmToggleUser(null);
      void queryClient.invalidateQueries({ queryKey: ["admin", "users"] });
      void queryClient.invalidateQueries({ queryKey: ["admin", "audit-logs"] });
    },
    onError: (error) => {
      toast.error(
        error instanceof ApiError
          ? error.message
          : "Could not update user.",
      );
    },
  });

  const users = usersQuery.data ?? [];

  return (
    <section className="space-y-5" aria-labelledby="admin-users-heading">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2
            id="admin-users-heading"
            className="text-section-title tracking-tight"
          >
            Users
          </h2>
          <p className="mt-1 text-xs text-muted-foreground">
            Manage roles and account activation status.
          </p>
        </div>

        <label
          htmlFor="include-deleted-users"
          className="flex cursor-pointer items-center gap-2 text-xs text-muted-foreground"
        >
          <Checkbox
            id="include-deleted-users"
            checked={includeDeleted}
            onCheckedChange={(checked) => {
              setIncludeDeleted(checked === true);
              setOffset(0);
            }}
          />
          Include soft-deleted accounts
        </label>
      </div>

      {usersQuery.isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((row) => (
            <Skeleton key={row} className="h-16 w-full rounded-lg" />
          ))}
        </div>
      ) : usersQuery.isError ? (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Could not load users</AlertTitle>
          <AlertDescription className="flex flex-wrap items-center justify-between gap-3">
            <span>
              {usersQuery.error instanceof ApiError
                ? usersQuery.error.message
                : "Please try again in a moment."}
            </span>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => void usersQuery.refetch()}
            >
              Retry
            </Button>
          </AlertDescription>
        </Alert>
      ) : users.length === 0 ? (
        <div className="rounded-lg border border-dashed px-6 py-14 text-center text-xs text-muted-foreground">
          No users found.
        </div>
      ) : (
        <>
          <div className="space-y-3 md:hidden">
            {users.map((account) => {
              const isSelf = account.id === currentUserId;
              const isDeleted = Boolean(account.deleted_at);

              return (
                <article key={account.id} className="space-y-4 rounded-lg border p-4">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium">
                        {account.full_name}
                        {isSelf ? (
                          <span className="ml-2 text-xs text-muted-foreground">
                            (you)
                          </span>
                        ) : null}
                      </p>
                      <p className="truncate text-xs text-muted-foreground">
                        {account.email}
                      </p>
                    </div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge>{account.is_active ? "Active" : "Inactive"}</Badge>
                      {isDeleted ? <Badge>Deleted</Badge> : null}
                    </div>
                  </div>

                  <p className="text-xs text-muted-foreground">
                    Joined {formatEventDate(account.created_at)}
                  </p>

                  <div className="flex flex-col gap-2.5 border-t pt-3 sm:flex-row sm:items-center sm:justify-between">
                    <Select
                      value={account.role}
                      disabled={
                        isSelf || isDeleted || updateUserMutation.isPending
                      }
                      onValueChange={(nextRole) =>
                        updateUserMutation.mutate({
                          userId: account.id,
                          payload: { role: nextRole as UserRole },
                        })
                      }
                    >
                      <SelectTrigger
                        className="h-9 w-full text-xs sm:w-40"
                        aria-label={`Role for ${account.full_name}`}
                      >
                        <SelectValue>{formatRole(account.role)}</SelectValue>
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="attendee">Attendee</SelectItem>
                        <SelectItem value="organizer">Organizer</SelectItem>
                        <SelectItem value="admin">Admin</SelectItem>
                      </SelectContent>
                    </Select>

                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      className="w-full sm:w-auto"
                      disabled={
                        isSelf || isDeleted || updateUserMutation.isPending
                      }
                      onClick={() => setConfirmToggleUser(account)}
                    >
                      {account.is_active ? "Deactivate" : "Activate"}
                    </Button>
                  </div>
                </article>
              );
            })}
          </div>

          <div className="hidden overflow-x-auto rounded-lg border md:block">
            <table className="w-full min-w-[680px] text-left text-sm">
              <caption className="sr-only">Platform users</caption>
              <thead className="border-b bg-muted/40 text-xs text-muted-foreground">
                <tr>
                  <th scope="col" className="px-4 py-3 font-medium">
                    User
                  </th>
                  <th scope="col" className="px-4 py-3 font-medium">
                    Role
                  </th>
                  <th scope="col" className="px-4 py-3 font-medium">
                    Status
                  </th>
                  <th scope="col" className="px-4 py-3 font-medium">
                    Joined
                  </th>
                  <th scope="col" className="px-4 py-3 text-right font-medium">
                    Action
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {users.map((account) => {
                  const isSelf = account.id === currentUserId;
                  const isDeleted = Boolean(account.deleted_at);

                  return (
                    <tr key={account.id}>
                      <td className="px-4 py-3">
                        <p className="font-medium">
                          {account.full_name}
                          {isSelf ? (
                            <span className="ml-2 text-xs text-muted-foreground">
                              (you)
                            </span>
                          ) : null}
                        </p>
                        <p className="text-xs text-muted-foreground">
                          {account.email}
                        </p>
                      </td>
                      <td className="px-4 py-3">
                        <Select
                          value={account.role}
                          disabled={
                            isSelf || isDeleted || updateUserMutation.isPending
                          }
                          onValueChange={(nextRole) =>
                            updateUserMutation.mutate({
                              userId: account.id,
                              payload: { role: nextRole as UserRole },
                            })
                          }
                        >
                          <SelectTrigger
                            className="h-8 w-36 text-xs"
                            aria-label={`Role for ${account.full_name}`}
                          >
                            <SelectValue>{formatRole(account.role)}</SelectValue>
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="attendee">Attendee</SelectItem>
                            <SelectItem value="organizer">Organizer</SelectItem>
                            <SelectItem value="admin">Admin</SelectItem>
                          </SelectContent>
                        </Select>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge>
                            {account.is_active ? "Active" : "Inactive"}
                          </Badge>
                          {isDeleted ? <Badge>Deleted</Badge> : null}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-xs text-muted-foreground">
                        {formatEventDate(account.created_at)}
                      </td>
                      <td className="px-4 py-3 text-right">
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          disabled={
                            isSelf || isDeleted || updateUserMutation.isPending
                          }
                          onClick={() => setConfirmToggleUser(account)}
                        >
                          {account.is_active ? "Deactivate" : "Activate"}
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </>
      )}

      <nav
        aria-label="Users pagination"
        className="flex items-center justify-between text-xs text-muted-foreground"
      >
        <span>
          Showing {users.length} user{users.length === 1 ? "" : "s"} (offset{" "}
          {offset})
        </span>
        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={offset === 0}
            onClick={() =>
              setOffset((prev) => Math.max(0, prev - USERS_LIMIT))
            }
          >
            Previous
          </Button>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={users.length < USERS_LIMIT}
            onClick={() => setOffset((prev) => prev + USERS_LIMIT)}
          >
            Next
          </Button>
        </div>
      </nav>

      <Dialog
        open={Boolean(confirmToggleUser)}
        onOpenChange={(open) => {
          if (!open && !updateUserMutation.isPending) {
            setConfirmToggleUser(null);
          }
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>
              {confirmToggleUser?.is_active
                ? "Deactivate user?"
                : "Activate user?"}
            </DialogTitle>
            <DialogDescription>
              {confirmToggleUser?.is_active
                ? `Deactivating ${confirmToggleUser?.full_name} immediately revokes all active refresh tokens and blocks sign-in.`
                : `Restoring access lets ${confirmToggleUser?.full_name} sign in again.`}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              type="button"
              variant="secondary"
              onClick={() => setConfirmToggleUser(null)}
              disabled={updateUserMutation.isPending}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant={confirmToggleUser?.is_active ? "destructive" : "default"}
              disabled={updateUserMutation.isPending}
              onClick={() => {
                if (confirmToggleUser) {
                  updateUserMutation.mutate({
                    userId: confirmToggleUser.id,
                    payload: { is_active: !confirmToggleUser.is_active },
                  });
                }
              }}
            >
              {confirmToggleUser?.is_active ? "Deactivate" : "Activate"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </section>
  );
}

function AuditLogsPanel({ enabled }: { enabled: boolean }) {
  const [page, setPage] = useState(1);
  const [action, setAction] = useState("all");
  const [entityType, setEntityType] = useState("all");
  const [actorIdInput, setActorIdInput] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const debouncedActorId = useDebouncedValue(actorIdInput, 300);

  const queryParams = {
    page,
    size: AUDIT_PAGE_SIZE,
    action: action === "all" ? undefined : action,
    entity_type: entityType === "all" ? undefined : entityType,
    actor_id: debouncedActorId.trim() || undefined,
    date_from: dateFrom ? new Date(`${dateFrom}T00:00:00`).toISOString() : undefined,
    date_to: dateTo ? new Date(`${dateTo}T23:59:59.999`).toISOString() : undefined,
  };

  const auditQuery = useQuery({
    queryKey: ["admin", "audit-logs", queryParams],
    queryFn: () => getAuditLogs(queryParams),
    enabled,
    placeholderData: keepPreviousData,
  });

  const hasFilters =
    action !== "all" ||
    entityType !== "all" ||
    actorIdInput.trim().length > 0 ||
    dateFrom.length > 0 ||
    dateTo.length > 0;

  function resetFilters() {
    setAction("all");
    setEntityType("all");
    setActorIdInput("");
    setDateFrom("");
    setDateTo("");
    setPage(1);
  }

  const items = auditQuery.data?.items ?? [];
  const total = auditQuery.data?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / AUDIT_PAGE_SIZE));

  return (
    <section className="space-y-5" aria-labelledby="admin-audit-heading">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2
            id="admin-audit-heading"
            className="text-section-title tracking-tight"
          >
            Audit logs
          </h2>
          <p className="mt-1 text-xs text-muted-foreground">
            Immutable trail of critical platform events ({total} entries).
          </p>
        </div>
        {hasFilters ? (
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={resetFilters}
          >
            <X className="h-3.5 w-3.5" aria-hidden="true" />
            Clear filters
          </Button>
        ) : null}
      </div>

      {/* Filters */}
      <div className="grid gap-3 rounded-lg border p-4 sm:grid-cols-2 lg:grid-cols-5">
        <div className="space-y-1.5">
          <Label htmlFor="audit-action">Action</Label>
          <Select
            value={action}
            onValueChange={(val) => {
              setAction(val);
              setPage(1);
            }}
          >
            <SelectTrigger id="audit-action">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {AUDIT_ACTIONS.map((item) => (
                <SelectItem key={item} value={item}>
                  {item === "all" ? "All actions" : item}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="audit-entity">Entity type</Label>
          <Select
            value={entityType}
            onValueChange={(val) => {
              setEntityType(val);
              setPage(1);
            }}
          >
            <SelectTrigger id="audit-entity">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {AUDIT_ENTITY_TYPES.map((item) => (
                <SelectItem key={item} value={item}>
                  {item === "all" ? "All entities" : item}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="audit-actor">Actor ID</Label>
          <Input
            id="audit-actor"
            placeholder="UUID (optional)"
            value={actorIdInput}
            onChange={(e) => {
              setActorIdInput(e.target.value);
              setPage(1);
            }}
          />
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="audit-date-from">From</Label>
          <Input
            id="audit-date-from"
            type="date"
            value={dateFrom}
            onChange={(e) => {
              setDateFrom(e.target.value);
              setPage(1);
            }}
          />
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="audit-date-to">To</Label>
          <Input
            id="audit-date-to"
            type="date"
            value={dateTo}
            onChange={(e) => {
              setDateTo(e.target.value);
              setPage(1);
            }}
          />
        </div>
      </div>

      {auditQuery.isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((row) => (
            <Skeleton key={row} className="h-14 w-full rounded-lg" />
          ))}
        </div>
      ) : auditQuery.isError ? (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Could not load audit logs</AlertTitle>
          <AlertDescription className="flex flex-wrap items-center justify-between gap-3">
            <span>
              {auditQuery.error instanceof ApiError
                ? auditQuery.error.message
                : "Check your filter inputs and try again."}
            </span>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => void auditQuery.refetch()}
            >
              Retry
            </Button>
          </AlertDescription>
        </Alert>
      ) : items.length === 0 ? (
        <div className="rounded-lg border border-dashed px-6 py-14 text-center text-xs text-muted-foreground">
          No audit entries match these filters.
        </div>
      ) : (
        <>
          <div className="space-y-3 md:hidden">
            {items.map((entry) => (
              <article key={entry.id} className="space-y-3 rounded-lg border p-4 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <Badge>{entry.action}</Badge>
                  <span className="text-muted-foreground">
                    {formatEventDate(entry.created_at)}
                  </span>
                </div>

                <div className="grid grid-cols-2 gap-3">
                  <div className="min-w-0">
                    <p className="text-muted-foreground">Actor</p>
                    {entry.actor ? (
                      <>
                        <p className="mt-0.5 truncate font-medium text-foreground">
                          {entry.actor.full_name}
                        </p>
                        <p className="truncate text-muted-foreground">
                          {entry.actor.email}
                        </p>
                      </>
                    ) : (
                      <p className="mt-0.5 text-muted-foreground">System</p>
                    )}
                  </div>

                  <div className="min-w-0">
                    <p className="text-muted-foreground">Entity</p>
                    <p className="mt-0.5 font-medium text-foreground">
                      {entry.entity_type}
                    </p>
                    <p className="font-mono text-[11px] text-muted-foreground">
                      {entry.entity_id.slice(0, 8)}…
                    </p>
                  </div>
                </div>

                <div className="border-t pt-2.5">
                  <p className="text-muted-foreground">Metadata</p>
                  <p className="mt-1 break-all font-mono text-[11px] text-muted-foreground">
                    {JSON.stringify(entry.metadata ?? {})}
                  </p>
                </div>
              </article>
            ))}
          </div>

          <div className="hidden overflow-x-auto rounded-lg border md:block">
            <table className="w-full min-w-[780px] text-left text-xs">
              <caption className="sr-only">Platform audit logs</caption>
              <thead className="border-b bg-muted/40 text-muted-foreground">
                <tr>
                  <th scope="col" className="px-4 py-3 font-medium">
                    Timestamp
                  </th>
                  <th scope="col" className="px-4 py-3 font-medium">
                    Action
                  </th>
                  <th scope="col" className="px-4 py-3 font-medium">
                    Actor
                  </th>
                  <th scope="col" className="px-4 py-3 font-medium">
                    Entity
                  </th>
                  <th scope="col" className="px-4 py-3 font-medium">
                    Metadata
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {items.map((entry) => (
                  <tr key={entry.id}>
                    <td className="whitespace-nowrap px-4 py-3 text-muted-foreground">
                      {formatEventDate(entry.created_at)}
                    </td>
                    <td className="px-4 py-3">
                      <Badge>{entry.action}</Badge>
                    </td>
                    <td className="px-4 py-3">
                      {entry.actor ? (
                        <div>
                          <p className="font-medium text-foreground">
                            {entry.actor.full_name}
                          </p>
                          <p className="text-muted-foreground">
                            {entry.actor.email}
                          </p>
                        </div>
                      ) : (
                        <span className="text-muted-foreground">System</span>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <p className="font-medium text-foreground">
                        {entry.entity_type}
                      </p>
                      <p className="font-mono text-[11px] text-muted-foreground">
                        {entry.entity_id.slice(0, 8)}…
                      </p>
                    </td>
                    <td className="max-w-xs truncate px-4 py-3 font-mono text-[11px] text-muted-foreground">
                      {JSON.stringify(entry.metadata ?? {})}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {totalPages > 1 ? (
        <nav
          aria-label="Audit logs pagination"
          className="flex items-center justify-between text-xs text-muted-foreground"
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
  );
}

export function AdminDashboard() {
  const { user, status: authStatus } = useAuth();
  const [activeTab, setActiveTab] = useState<AdminTab>("users");

  const isAdmin = authStatus === "authenticated" && user?.role === "admin";

  if (authStatus === "loading") {
    return (
      <div className="page-shell space-y-6">
        <Skeleton className="h-9 w-48" />
        <Skeleton className="h-10 w-72" />
        <Skeleton className="h-64 w-full rounded-lg" />
      </div>
    );
  }

  if (!isAdmin || !user) {
    return (
      <div className="page-shell">
        <Alert variant="destructive" className="max-w-xl">
          <ShieldAlert className="h-4 w-4" />
          <AlertTitle>Admin access required</AlertTitle>
          <AlertDescription className="space-y-3">
            <p>Only administrator accounts can access the admin area.</p>
            <Button variant="secondary" size="sm" asChild>
              <Link href="/events">Back to events</Link>
            </Button>
          </AlertDescription>
        </Alert>
      </div>
    );
  }

  return (
    <div className="page-shell space-y-8">
      <div>
        <h1 className="text-page-title tracking-tight">Admin</h1>
        <p className="mt-1.5 text-sm text-muted-foreground">
          Manage platform users, inspect audit logs, and monitor overall sales.
        </p>
      </div>

      <div
        className="flex flex-wrap items-center gap-2 border-b pb-3"
        role="tablist"
        aria-label="Admin sections"
      >
        {(
          [
            { id: "users", label: "Users" },
            { id: "audit", label: "Audit logs" },
            { id: "stats", label: "Platform stats" },
          ] as { id: AdminTab; label: string }[]
        ).map((tab) => {
          const selected = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              role="tab"
              aria-selected={selected}
              onClick={() => setActiveTab(tab.id)}
              className={cn(
                "rounded-md px-3.5 py-2 text-xs font-medium transition-colors",
                selected
                  ? "bg-foreground text-background"
                  : "text-muted-foreground hover:bg-muted hover:text-foreground",
              )}
            >
              {tab.label}
            </button>
          );
        })}
      </div>

      {activeTab === "users" ? (
        <UsersPanel currentUserId={user.id} enabled={isAdmin} />
      ) : activeTab === "audit" ? (
        <AuditLogsPanel enabled={isAdmin} />
      ) : (
        <StatsCharts title="Platform analytics" enabled={isAdmin} />
      )}
    </div>
  );
}
