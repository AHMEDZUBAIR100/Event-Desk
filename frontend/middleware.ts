import { NextResponse, type NextRequest } from "next/server";

const protectedPrefixes = [
  "/bookings",
  "/notifications",
  "/dashboard",
  "/admin",
];

export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const isProtected = protectedPrefixes.some(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`),
  );

  if (isProtected && !request.cookies.has("eventdesk_refresh")) {
    return NextResponse.redirect(new URL("/login", request.url));
  }

  return NextResponse.next();
}

export const config = {
  matcher: [
    "/bookings",
    "/bookings/:path*",
    "/notifications",
    "/notifications/:path*",
    "/dashboard",
    "/dashboard/:path*",
    "/admin",
    "/admin/:path*",
  ],
};
