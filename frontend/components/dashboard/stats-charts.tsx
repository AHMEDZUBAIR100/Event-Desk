"use client";

import { useQuery } from "@tanstack/react-query";
import {
  AlertCircle,
  BarChart3,
  CalendarCheck2,
  DollarSign,
  Ticket,
} from "lucide-react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { getDashboardStats } from "@/lib/api/events";
import { ApiError } from "@/lib/api/client";
import { formatPrice } from "@/lib/format";

type TooltipEntry = {
  name?: string;
  value?: number | string;
  payload?: {
    fullTitle?: string;
    date?: string;
    tickets_sold?: number;
    revenueNumber?: number;
    bookings_count?: number;
  };
};

function PopularEventsTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: TooltipEntry[];
}) {
  if (!active || !payload || payload.length === 0) {
    return null;
  }
  const item = payload[0]?.payload;
  if (!item) return null;

  return (
    <div className="rounded-md border bg-popover px-3 py-2 text-xs text-popover-foreground shadow-sm">
      <p className="font-medium">{item.fullTitle}</p>
      <p className="mt-1 text-muted-foreground tabular-nums">
        Tickets sold: <span className="text-foreground">{item.tickets_sold ?? 0}</span>
      </p>
      <p className="text-muted-foreground tabular-nums">
        Revenue:{" "}
        <span className="text-foreground">
          {formatPrice(String(item.revenueNumber ?? 0))}
        </span>
      </p>
      <p className="text-muted-foreground tabular-nums">
        Bookings: <span className="text-foreground">{item.bookings_count ?? 0}</span>
      </p>
    </div>
  );
}

function SalesOverTimeTooltip({
  active,
  payload,
}: {
  active?: boolean;
  payload?: TooltipEntry[];
}) {
  if (!active || !payload || payload.length === 0) {
    return null;
  }
  const item = payload[0]?.payload;
  if (!item) return null;

  return (
    <div className="rounded-md border bg-popover px-3 py-2 text-xs text-popover-foreground shadow-sm">
      <p className="font-medium">{item.date}</p>
      <p className="mt-1 text-muted-foreground tabular-nums">
        Tickets sold: <span className="text-foreground">{item.tickets_sold ?? 0}</span>
      </p>
      <p className="text-muted-foreground tabular-nums">
        Revenue:{" "}
        <span className="text-foreground">
          {formatPrice(String(item.revenueNumber ?? 0))}
        </span>
      </p>
    </div>
  );
}

function truncateLabel(value: string, max = 16): string {
  if (value.length <= max) return value;
  return `${value.slice(0, max - 1)}…`;
}

export function StatsCharts({
  title = "Sales & performance",
  enabled = true,
}: {
  title?: string;
  enabled?: boolean;
}) {
  const statsQuery = useQuery({
    queryKey: ["dashboard", "stats"],
    queryFn: getDashboardStats,
    enabled,
  });

  if (statsQuery.isLoading) {
    return (
      <section className="space-y-6" aria-label={title}>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[1, 2, 3, 4].map((item) => (
            <Skeleton key={item} className="h-24 w-full rounded-lg" />
          ))}
        </div>
        <div className="grid gap-6 lg:grid-cols-2">
          <Skeleton className="h-80 w-full rounded-lg" />
          <Skeleton className="h-80 w-full rounded-lg" />
        </div>
      </section>
    );
  }

  if (statsQuery.isError || !statsQuery.data) {
    return (
      <Alert variant="destructive">
        <AlertCircle className="h-4 w-4" />
        <AlertTitle>Could not load analytics</AlertTitle>
        <AlertDescription className="flex flex-wrap items-center justify-between gap-3">
          <span>
            {statsQuery.error instanceof ApiError
              ? statsQuery.error.message
              : "Please try again in a moment."}
          </span>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => void statsQuery.refetch()}
          >
            Retry
          </Button>
        </AlertDescription>
      </Alert>
    );
  }

  const stats = statsQuery.data;
  const barData = stats.revenue_by_event.map((item) => ({
    name: truncateLabel(item.title),
    fullTitle: item.title,
    tickets_sold: item.tickets_sold,
    revenueNumber: Number(item.revenue),
    bookings_count: item.bookings_count,
  }));

  const areaData = stats.sales_over_time.map((point) => ({
    date: point.date,
    tickets_sold: point.tickets_sold,
    revenueNumber: Number(point.revenue),
    bookings_count: point.bookings_count,
  }));

  return (
    <section className="space-y-6" aria-labelledby="stats-heading">
      <div className="flex items-center justify-between gap-4">
        <h2 id="stats-heading" className="text-section-title tracking-tight">
          {title}
        </h2>
      </div>

      {/* KPI Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="rounded-lg border p-5">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>Tickets sold</span>
            <Ticket className="h-4 w-4" aria-hidden="true" />
          </div>
          <p className="mt-2 text-2xl font-semibold tracking-tight tabular-nums">
            {stats.total_tickets_sold.toLocaleString()}
          </p>
        </div>

        <div className="rounded-lg border p-5">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>Total revenue</span>
            <DollarSign className="h-4 w-4" aria-hidden="true" />
          </div>
          <p className="mt-2 text-2xl font-semibold tracking-tight tabular-nums">
            {formatPrice(stats.total_revenue)}
          </p>
        </div>

        <div className="rounded-lg border p-5">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>Events</span>
            <CalendarCheck2 className="h-4 w-4" aria-hidden="true" />
          </div>
          <p className="mt-2 text-2xl font-semibold tracking-tight tabular-nums">
            {stats.published_events}
            <span className="ml-1.5 text-sm font-normal text-muted-foreground">
              / {stats.total_events} total
            </span>
          </p>
        </div>

        <div className="rounded-lg border p-5">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>Confirmed bookings</span>
            <BarChart3 className="h-4 w-4" aria-hidden="true" />
          </div>
          <p className="mt-2 text-2xl font-semibold tracking-tight tabular-nums">
            {stats.total_bookings.toLocaleString()}
          </p>
        </div>
      </div>

      {/* Charts */}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-lg border p-5">
          <h3 className="text-sm font-medium">Most popular events</h3>
          <p className="mt-0.5 text-xs text-muted-foreground">
            Confirmed tickets sold across your top events
          </p>

          {barData.length === 0 ? (
            <div className="mt-6 flex h-64 items-center justify-center rounded-md border border-dashed text-xs text-muted-foreground">
              No event data yet.
            </div>
          ) : (
            <div className="mt-4 h-72 w-full min-w-0">
              <ResponsiveContainer width="100%" height="100%" minWidth={0} minHeight={260}>
                <BarChart
                  data={barData}
                  margin={{ top: 8, right: 8, left: -12, bottom: 8 }}
                >
                  <CartesianGrid
                    stroke="hsl(var(--border))"
                    strokeDasharray="3 3"
                    vertical={false}
                  />
                  <XAxis
                    dataKey="name"
                    tick={{ fill: "hsl(var(--muted-foreground))", fontSize: 11 }}
                    tickLine={false}
                    axisLine={{ stroke: "hsl(var(--border))" }}
                  />
                  <YAxis
                    allowDecimals={false}
                    tick={{ fill: "hsl(var(--muted-foreground))", fontSize: 11 }}
                    tickLine={false}
                    axisLine={false}
                  />
                  <Tooltip
                    cursor={{ fill: "hsl(var(--muted))", opacity: 0.5 }}
                    content={<PopularEventsTooltip />}
                  />
                  <Bar
                    dataKey="tickets_sold"
                    fill="hsl(var(--foreground))"
                    radius={[4, 4, 0, 0]}
                    maxBarSize={44}
                  />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="rounded-lg border p-5">
          <h3 className="text-sm font-medium">Sales over time</h3>
          <p className="mt-0.5 text-xs text-muted-foreground">
            Daily confirmed revenue (USD)
          </p>

          {areaData.length === 0 ? (
            <div className="mt-6 flex h-64 items-center justify-center rounded-md border border-dashed text-xs text-muted-foreground">
              Sales activity will appear once tickets are booked.
            </div>
          ) : (
            <div className="mt-4 h-72 w-full min-w-0">
              <ResponsiveContainer width="100%" height="100%" minWidth={0} minHeight={260}>
                <AreaChart
                  data={areaData}
                  margin={{ top: 8, right: 8, left: -4, bottom: 8 }}
                >
                  <CartesianGrid
                    stroke="hsl(var(--border))"
                    strokeDasharray="3 3"
                    vertical={false}
                  />
                  <XAxis
                    dataKey="date"
                    tick={{ fill: "hsl(var(--muted-foreground))", fontSize: 11 }}
                    tickLine={false}
                    axisLine={{ stroke: "hsl(var(--border))" }}
                  />
                  <YAxis
                    tick={{ fill: "hsl(var(--muted-foreground))", fontSize: 11 }}
                    tickLine={false}
                    axisLine={false}
                  />
                  <Tooltip content={<SalesOverTimeTooltip />} />
                  <Area
                    type="monotone"
                    dataKey="revenueNumber"
                    stroke="hsl(var(--foreground))"
                    strokeWidth={2}
                    fill="hsl(var(--foreground))"
                    fillOpacity={0.18}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}
