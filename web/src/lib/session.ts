import "server-only";

import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { cache } from "react";

import { ACCESS_COOKIE, API_URL } from "./config";

export type Me = {
  id: string;
  email: string;
  first_name: string;
  last_name: string;
  staff_role: "support" | "compliance" | "finance" | "admin" | null;
  merchants: {
    merchant_id: string;
    code: string;
    business_name: string;
    role: "owner" | "admin" | "developer" | "cashier";
    permissions: string[];
  }[];
};

export const canTakePayments = (shop: Me["merchants"][number]) =>
  shop.permissions.includes("request_payment");

export const canSeePayouts = (shop: Me["merchants"][number]) =>
  shop.permissions.includes("view_balance");

export const canManagePayouts = (shop: Me["merchants"][number]) =>
  shop.permissions.includes("manage_payouts");

/** The same as who hears about anything in the API. Developers don't */
export const hearsNews = (shop: Me["merchants"][number]) =>
  canTakePayments(shop) || canSeePayouts(shop);

/** Reads the API as the signed-in person, who it checks on every request. */
export async function signedInGet<T>(path: string): Promise<T> {
  const token = (await cookies()).get(ACCESS_COOKIE)?.value;
  if (!token) redirect("/login");
  const response = await fetch(`${API_URL}/api/v1${path}`, {
    headers: { cookie: `${ACCESS_COOKIE}=${token}` },
    cache: "no-store",
    signal: AbortSignal.timeout(10_000),
  });
  if (response.status === 401 || response.status === 403) redirect("/login");
  if (!response.ok) throw new Error(`The API replied ${response.status}`);
  return response.json();
}

export const getMe = cache(() => signedInGet<Me>("/auth/me"));
