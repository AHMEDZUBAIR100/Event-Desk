import type { NotificationType } from "@/lib/api/types";

const dateFormatter = new Intl.DateTimeFormat("en", {
  weekday: "short",
  month: "short",
  day: "numeric",
  year: "numeric",
});

const timeFormatter = new Intl.DateTimeFormat("en", {
  hour: "numeric",
  minute: "2-digit",
});

const shortDateFormatter = new Intl.DateTimeFormat("en", {
  weekday: "short",
  month: "short",
  day: "numeric",
  hour: "numeric",
  minute: "2-digit",
});

const priceFormatter = new Intl.NumberFormat("en-US", {
  style: "currency",
  currency: "USD",
});

export function formatEventDate(value: string): string {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return "Date to be announced";
  }

  return `${dateFormatter.format(date)} · ${timeFormatter.format(date)}`;
}

export function formatShortEventDate(value: string): string {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return "Date to be announced";
  }

  return shortDateFormatter.format(date);
}

export function formatPrice(value: string): string {
  const amount = Number(value);

  if (Number.isNaN(amount)) {
    return value;
  }

  return priceFormatter.format(amount);
}

export function formatAvailability(available: number, total: number): string {
  if (available <= 0) {
    return "Sold out";
  }

  if (available <= 10) {
    return `${available} ${available === 1 ? "ticket" : "tickets"} left`;
  }

  return `${available} of ${total} available`;
}

export function formatRole(role: string): string {
  return role.charAt(0).toUpperCase() + role.slice(1);
}

const relativeFormatter = new Intl.RelativeTimeFormat("en", {
  numeric: "auto",
});

export function getInitials(name: string): string {
  return name
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part.charAt(0).toUpperCase())
    .join("");
}

export function formatRelativeTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "";
  }

  const diffSeconds = Math.round((date.getTime() - Date.now()) / 1000);
  const absSeconds = Math.abs(diffSeconds);

  if (absSeconds < 60) {
    return relativeFormatter.format(diffSeconds, "second");
  }
  const diffMinutes = Math.round(diffSeconds / 60);
  if (Math.abs(diffMinutes) < 60) {
    return relativeFormatter.format(diffMinutes, "minute");
  }
  const diffHours = Math.round(diffMinutes / 60);
  if (Math.abs(diffHours) < 24) {
    return relativeFormatter.format(diffHours, "hour");
  }
  const diffDays = Math.round(diffHours / 24);
  if (Math.abs(diffDays) < 30) {
    return relativeFormatter.format(diffDays, "day");
  }
  return dateFormatter.format(date);
}

const notificationLabels: Record<NotificationType, string> = {
  booking_confirmed: "Booking confirmed",
  booking_confirmation: "Booking confirmation",
  booking_cancellation: "Booking cancellation",
  event_cancelled: "Event cancelled",
  event_reminder: "Event reminder",
  event_update: "Event update",
  new_review: "New review",
  mention: "Mention",
  system: "System",
};

export function formatNotificationType(type: NotificationType): string {
  return notificationLabels[type] ?? type;
}
