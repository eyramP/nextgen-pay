import type { Metadata } from "next";
import { Suspense } from "react";

import { homePath, type Home } from "@/lib/payments";
import { getMe, signedInGet, type Me } from "@/lib/session";

import { LiveHome } from "./live-home";

export const metadata: Metadata = { title: "Home" };

export default function DashboardPage() {
  return (
    <Suspense fallback={<p role="status">Loading your payments…</p>}>
      <Account />
    </Suspense>
  );
}

async function Account() {
  const me = await getMe();
  return (
    <div className="flex flex-col gap-12">
      {me.staff_role && <p>You work here as {me.staff_role}.</p>}
      {!me.staff_role && !me.merchants.length && (
        <div className="flex max-w-prose flex-col gap-2">
          <h1 className="text-3xl font-extrabold tracking-tight">
            No business yet
          </h1>
          <p>
            Your account isn&apos;t part of a business. Ask the owner to add{" "}
            <span className="font-medium wrap-anywhere">{me.email}</span>.
          </p>
        </div>
      )}
      {me.merchants.map((merchant) => (
        <ShopHome key={merchant.merchant_id} merchant={merchant} />
      ))}
    </div>
  );
}

async function ShopHome({ merchant }: { merchant: Me["merchants"][number] }) {
  return (
    <LiveHome
      merchant={merchant}
      first={await signedInGet<Home>(homePath(merchant.merchant_id, "today"))}
    />
  );
}
