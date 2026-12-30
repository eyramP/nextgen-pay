import { NextResponse, type NextRequest } from "next/server";

import { ACCESS_COOKIE, API_URL, REFRESH_COOKIE } from "@/lib/config";

/**
 * Keeps people signed in when the short access cookie runs out. This only saves
 * a trip to the sign-in page: the API checks every request itself.
 */
export async function proxy(request: NextRequest) {
  if (request.cookies.has(ACCESS_COOKIE)) {
    return (await isHidden(request)) ? notFound(request) : NextResponse.next();
  }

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
  const response = (await isHidden(request))
    ? notFound(request)
    : NextResponse.next({ request: { headers: request.headers } });
  response.headers.append("set-cookie", setCookie);
  return response;
}

/** The staff pages, for someone who doesn't work for us */
async function isHidden(request: NextRequest): Promise<boolean> {
  const { pathname } = request.nextUrl;
  if (pathname !== "/staff" && !pathname.startsWith("/staff/")) return false;
  const token = request.cookies.get(ACCESS_COOKIE)?.value;
  const reply = await fetch(`${API_URL}/api/v1/auth/me`, {
    headers: { cookie: `${ACCESS_COOKIE}=${token}` },
    signal: AbortSignal.timeout(10_000),
  }).catch(() => null);
  // When the API can't say, the page asks again and shows what is wrong
  return reply?.ok ? (await reply.json()).staff_role === null : false;
}

/** The same page and status as for any address that doesn't exist */
function notFound(request: NextRequest): NextResponse {
  return NextResponse.rewrite(new URL("/not-a-page", request.url));
}

export const config = { matcher: ["/dashboard/:path*", "/staff/:path*"] };
