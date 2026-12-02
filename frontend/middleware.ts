import { NextResponse, type NextRequest } from "next/server";

const protectedPrefixes = [
  "/bookings",
  "/notifications",
  "/dashboard",
  "/admin",
];

function matchesPrefix(pathname: string, prefix: string): boolean {
  return pathname === prefix || pathname.startsWith(`${prefix}/`);
}

export function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl;
  const isProtected = protectedPrefixes.some((prefix) =>
    matchesPrefix(pathname, prefix),
  );

  if (!isProtected) {
    return NextResponse.next();
  }

  if (!request.cookies.has("eventdesk_refresh")) {
    const loginUrl = new URL("/login", request.url);
    loginUrl.searchParams.set("next", `${pathname}${request.nextUrl.search}`);
    return NextResponse.redirect(loginUrl);
  }

  const role = request.cookies.get("eventdesk_role")?.value;

  if (
    matchesPrefix(pathname, "/dashboard") &&
    role !== "organizer" &&
    role !== "admin"
  ) {
    return NextResponse.redirect(new URL("/events", request.url));
  }

  if (matchesPrefix(pathname, "/admin") && role !== "admin") {
    return NextResponse.redirect(new URL("/events", request.url));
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
