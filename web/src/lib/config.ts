export const SITE_NAME = process.env.NEXT_PUBLIC_SITE_NAME ?? "NextGen Pay";

/** Where the server reaches the API. Browsers use /api/v1 on this site. */
export const API_URL = process.env.API_URL ?? "http://127.0.0.1:8000";

// The same names as COOKIE_ACCESS_NAME and COOKIE_REFRESH_NAME in the API
export const ACCESS_COOKIE = "access_token";
export const REFRESH_COOKIE = "refresh_token";
