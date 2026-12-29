import type { Metadata } from "next";
import { Suspense } from "react";

import { CONFIG_PATH, type NotificationConfig } from "@/lib/notifications";
import { homePath, type Home } from "@/lib/payments";
import { nextPayoutPath, type NextPayout } from "@/lib/payouts";
import {
  canManagePayouts,
  canSeePayouts,
  canTakePayments,
  getMe,
  hearsNews,
  signedInGet,
  type Me,
} from "@/lib/session";

import { LiveHome } from "./live-home";
import { NoBusiness } from "./no-business";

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
        <NoBusiness email={me.email} />
      )}
      {me.merchants.map((merchant) => (
        <ShopHome key={merchant.merchant_id} merchant={merchant} />
      ))}
    </div>
  );
}

async function ShopHome({ merchant }: { merchant: Me["merchants"][number] }) {
  const id = merchant.merchant_id;
  const [{ firebase }, first, firstPayout] = await Promise.all([
    signedInGet<NotificationConfig>(CONFIG_PATH),
    signedInGet<Home>(homePath(id, "today")),
    canSeePayouts(merchant)
      ? signedInGet<NextPayout>(nextPayoutPath(id))
      : null,
  ]);
  return (
    <LiveHome
      merchant={merchant}
      canTakePayments={canTakePayments(merchant)}
      canManagePayouts={canManagePayouts(merchant)}
      canGetNotifications={!!firebase && hearsNews(merchant)}
      firstPayout={firstPayout}
      first={first}
    />
  );
}
