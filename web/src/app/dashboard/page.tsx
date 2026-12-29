import type { Metadata } from "next";
import { Suspense } from "react";

import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { SITE_NAME } from "@/lib/config";
import { getMe } from "@/lib/session";

import { SignOutButton } from "./sign-out-button";

export const metadata: Metadata = { title: "Dashboard" };

export default function DashboardPage() {
  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-8 px-5 py-6">
      <header className="flex items-center justify-between">
        <p className="font-medium">{SITE_NAME}</p>
        <SignOutButton />
      </header>
      <main>
        <Suspense fallback={<p role="status">Loading your account…</p>}>
          <Account />
        </Suspense>
      </main>
    </div>
  );
}

async function Account() {
  const me = await getMe();
  return (
    <div className="flex flex-col gap-6">
      <h1 className="text-2xl font-semibold tracking-tight wrap-anywhere">
        Hello, {me.first_name}
      </h1>
      {me.staff_role && <p>You work here as {me.staff_role}.</p>}
      {me.merchants.map((merchant) => (
        <Card key={merchant.merchant_id}>
          <CardHeader>
            <CardTitle className="wrap-anywhere">
              {merchant.business_name}
            </CardTitle>
            <CardDescription className="capitalize">
              {merchant.role}
            </CardDescription>
          </CardHeader>
          <CardContent>No payments yet.</CardContent>
        </Card>
      ))}
    </div>
  );
}
