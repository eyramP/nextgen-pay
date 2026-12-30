/** An error the API explained. Its text is written for people, so show it. */
export class ApiError extends Error {
  constructor(
    message: string,
    /** The HTTP status, or 0 when no reply arrived */
    readonly status = 0,
  ) {
    super(message);
  }
}

const FALLBACK = "Something went wrong. Please try again.";
const UNREACHABLE = "We can't reach the server. Check your connection.";

function errorText(body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (Array.isArray(detail)) {
    // A field did not pass validation, e.g. loc ["body", "business_name"]
    const { loc, msg } = detail[0] as { loc: string[]; msg: string };
    const field = String(loc.at(-1)).replaceAll("_", " ");
    return `${field.charAt(0).toUpperCase()}${field.slice(1)}: ${msg}`;
  }
  const { message, action } = (detail ?? {}) as {
    message?: string;
    action?: string;
  };
  if (!message) return FALLBACK;
  return action ? `${message}. ${action}.` : `${message}.`;
}

// Longer than the API waits for a provider
const TIMEOUT_MS = 20_000;

async function send<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      signal: AbortSignal.timeout(TIMEOUT_MS),
      ...init,
    });
  } catch {
    throw new ApiError(UNREACHABLE);
  }
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(errorText(body), response.status);
  // The connection dropped before the whole reply arrived
  if (body === null) throw new ApiError(UNREACHABLE);
  return body;
}

export function get<T>(path: string): Promise<T> {
  return send<T>(path, { cache: "no-store" });
}

export function postFor<T>(
  path: string,
  data?: object,
  headers?: Record<string, string>,
  timeoutMs = TIMEOUT_MS,
): Promise<T> {
  return send<T>(path, {
    signal: AbortSignal.timeout(timeoutMs),
    method: "POST",
    headers: { "Content-Type": "application/json", ...headers },
    body: JSON.stringify(data ?? {}),
  });
}

/** For signed-in pages that stay open longer than the short access cookie lasts */
async function signedIn<T>(ask: () => Promise<T>): Promise<T> {
  try {
    return await ask();
  } catch (e) {
    if (!(e instanceof ApiError) || e.status !== 401) throw e;
  }
  try {
    await post("/auth/refresh");
  } catch (e) {
    if (e instanceof ApiError && (e.status === 401 || e.status === 403)) {
      // A full page load, so no account details stay in memory
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.assign("/login");
    }
    throw e;
  }
  return ask();
}

export const getSignedIn = <T>(path: string) => signedIn(() => get<T>(path));

export const postSignedIn = <T>(
  path: string,
  data?: object,
  headers?: Record<string, string>,
  timeoutMs?: number,
) => signedIn(() => postFor<T>(path, data, headers, timeoutMs));

/** Returns the API's message, which is written for people */
export async function post(path: string, data?: object): Promise<string> {
  const { message } = await postFor<{ message?: string }>(path, data);
  return message ?? "";
}
