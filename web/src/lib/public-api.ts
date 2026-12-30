import "server-only";

import { notFound } from "next/navigation";

import { API_URL } from "./config";

/** For pages anyone can open. An address the API does not know is a 404 page. */
export async function publicGet<T>(path: string): Promise<T> {
  const response = await fetch(`${API_URL}/api/v1${path}`, {
    cache: "no-store",
    signal: AbortSignal.timeout(10_000),
  });
  if (response.status === 404 || response.status === 422) notFound();
  if (!response.ok) throw new Error(`The API replied ${response.status}`);
  return response.json();
}
