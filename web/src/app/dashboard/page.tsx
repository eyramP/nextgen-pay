import type { Metadata } from "next";
import { Suspense } from "react";

import { MonthCard } from "@/components/susu-card";
import { SITE_NAME } from "@/lib/config";
import { getMe } from "@/lib/session";

import { SignOutButton } from "./sign-out-button";

export const metadata: Metadata = { title: "Dashboard" };

export default function DashboardPage() {
  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-10 px-5 py-5">
      <header className="flex items-center justify-between">
        <p className="font-heading text-lg font-extrabold">{SITE_NAME}</p>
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
  const today = new Date();
  return (
    <div className="flex flex-col gap-10">
      <div className="flex flex-col gap-1">
        <h1 className="text-4xl font-extrabold tracking-tight wrap-anywhere sm:text-5xl">
          Hello, {me.first_name}
        </h1>
        {me.staff_role && <p>You work here as {me.staff_role}.</p>}
      </div>
      {me.merchants.map((merchant) => (
        <section key={merchant.merchant_id} className="flex flex-col gap-4">
          <div>
            <h2 className="text-xl font-bold wrap-anywhere">
              {merchant.business_name}
            </h2>
            <p className="text-muted-foreground capitalize">{merchant.role}</p>
          </div>
          <div className="grid items-start gap-6 lg:grid-cols-[3fr_2fr]">
            <MonthCard today={today} />
            <div>
              <h3 className="text-xl font-bold">No payments yet</h3>
              <p className="text-muted-foreground">
                Each day on your card fills in as you get paid.
              </p>
            </div>
          </div>
        </section>
      ))}
    </div>
  );
}
