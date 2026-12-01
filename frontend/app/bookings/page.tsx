import type { Metadata } from "next";

import { MyBookings } from "@/components/bookings/my-bookings";

export const metadata: Metadata = {
  title: "My bookings — EventDesk",
  description: "View and manage your ticket reservations on EventDesk.",
};

export default function BookingsPage() {
  return <MyBookings />;
}
