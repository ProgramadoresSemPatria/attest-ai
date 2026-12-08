import { type NextRequest, NextResponse } from "next/server";

import { ROUTES } from "@/constants/routes";
import { hasSessionCookie } from "@/server/utils/fastapi/config";

export function proxy(request: NextRequest) {
  if (!hasSessionCookie(request.headers.get("cookie") ?? "")) {
    return NextResponse.redirect(new URL(ROUTES.LOGIN, request.url));
  }
  return NextResponse.next();
}

export const config = {
  matcher: [{ source: "/", missing: [{ type: "header", key: "rsc" }] }],
};
