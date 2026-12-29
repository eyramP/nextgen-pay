import type { Metadata } from "next";
import { Suspense } from "react";

import { homePath, type Home } from "@/lib/payments";
import { payoutAccountPath, type PayoutAccountPage } from "@/lib/payouts";
import {
  canManagePayouts,
  canTakePayments,
  getMe,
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
  const [first, payouts] = await Promise.all([
    signedInGet<Home>(homePath(id, "today")),
    canManagePayouts(merchant)
      ? signedInGet<PayoutAccountPage>(payoutAccountPath(id))
      : null,
  ]);
  return (
    <LiveHome
      merchant={merchant}
      canTakePayments={canTakePayments(merchant)}
      needsPayoutAccount={payouts?.account === null}
      first={first}
    />
  );
}
