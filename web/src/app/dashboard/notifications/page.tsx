import { cn } from "cn";
import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { buttonVariants } from "@/components/ui/button";
import { allNewsPath, SETTINGS_PAGE, type NewsPage } from "@/lib/news";
import { getMe, hearsNews, signedInGet } from "@/lib/session";

import { NoBusiness } from "../no-business";
import { AllNews } from "./all-news";

export const metadata: Metadata = { title: "Notifications" };

export default function NotificationsPage() {
  return (
    <section className="flex max-w-2xl flex-col gap-5">
      <h1 className="text-3xl font-extrabold tracking-tight">Notifications</h1>
      <Suspense fallback={<p role="status">Loading your notifications…</p>}>
        <Notifications />
      </Suspense>
    </section>
  );
}

async function Notifications() {
  const { merchants, email } = await getMe();
  if (!merchants.length) return <NoBusiness email={email} />;
  if (!merchants.some(hearsNews)) {
    return <p>There are no notifications for your role in this business.</p>;
  }
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-muted-foreground">From the last 90 days.</p>
        <Link
          href={SETTINGS_PAGE}
          className={cn(buttonVariants({ variant: "outline" }), "h-11 px-4")}
        >
          Settings
        </Link>
      </div>
      <AllNews
        // Starts over when someone joins or leaves a shop
        key={merchants.map((m) => m.merchant_id).join()}
        first={await signedInGet<NewsPage>(allNewsPath())}
      />
    </>
  );
}
