import type { NextRequest } from "next/server";
import type { NextResponse } from "next/server";

import {
  assertSameOriginCsrf,
  rotateSessionFromCookie,
} from "@/lib/server/auth";

export async function POST(request: NextRequest): Promise<NextResponse> {
  const csrfError = assertSameOriginCsrf(request);
  if (csrfError) {
    return csrfError;
  }

  return rotateSessionFromCookie(request);
}
