/** An error the API explained. Its text is written for people, so show it. */
export class ApiError extends Error {}

const FALLBACK = "Something went wrong. Please try again.";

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

export async function post(path: string, data?: object): Promise<string> {
  let response: Response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data ?? {}),
    });
  } catch {
    throw new ApiError("We can't reach the server. Check your connection.");
  }
  const body = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(errorText(body));
  return body?.message ?? "";
}
