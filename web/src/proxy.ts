import { NextResponse, type NextRequest } from "next/server";

import { ACCESS_COOKIE, API_URL, REFRESH_COOKIE } from "@/lib/config";

/**
 * Keeps people signed in when the short access cookie runs out. This only saves
 * a trip to the sign-in page: the API checks every request itself.
 */
export async function proxy(request: NextRequest) {
  if (request.cookies.has(ACCESS_COOKIE)) return NextResponse.next();

  const refresh = request.cookies.get(REFRESH_COOKIE)?.value;
  const reply = refresh
    ? await fetch(`${API_URL}/api/v1/auth/refresh`, {
        method: "POST",
        headers: { cookie: `${REFRESH_COOKIE}=${refresh}` },
      }).catch(() => null)
    : null;
  const setCookie = reply?.ok ? reply.headers.get("set-cookie") : null;
  if (!setCookie) {
    const login = new URL("/login", request.url);
    const { pathname, search } = request.nextUrl;
    // To go on from there, like after pressing a notification
    if (pathname !== "/dashboard") {
      login.searchParams.set("next", pathname + search);
    }
    return NextResponse.redirect(login);
  }

  // For the page being rendered now, and for the browser from here on
  const [name, value] = setCookie.split(";")[0].split("=");
  request.cookies.set(name, value);
  const response = NextResponse.next({ request: { headers: request.headers } });
  response.headers.append("set-cookie", setCookie);
  return response;
}

export const config = { matcher: ["/dashboard/:path*"] };
