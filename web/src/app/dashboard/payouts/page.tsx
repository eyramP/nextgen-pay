import type { Metadata } from "next";
import { Suspense } from "react";

import {
  nextPayoutPath,
  payoutAccountPath,
  payoutsPath,
  type NextPayout,
  type PayoutAccountPage,
  type PayoutPage,
} from "@/lib/payouts";
import {
  canManagePayouts,
  canSeePayouts,
  getMe,
  signedInGet,
  type Me,
} from "@/lib/session";

import { NoBusiness } from "../no-business";
import { LivePayouts } from "./live-payouts";
import { ShopAccount } from "./shop-account";

export const metadata: Metadata = { title: "Payouts" };

export default function PayoutsPage() {
  return (
    <Suspense fallback={<p role="status">Loading your payouts…</p>}>
      <Payouts />
    </Suspense>
  );
}

async function Payouts() {
  const { merchants, email } = await getMe();
  if (!merchants.length) return <NoBusiness email={email} />;

  const shops = merchants.filter(canSeePayouts);
  return (
    <div className="flex max-w-2xl flex-col gap-8">
      <h1 className="text-3xl font-extrabold tracking-tight">Payouts</h1>
      {shops.map((shop) => (
        <Shop
          key={shop.merchant_id}
          shop={shop}
          email={email}
          named={shops.length > 1}
        />
      ))}
      {!shops.length && (
        <p>
          You can&apos;t see payouts with this account. Ask the owner of the
          business to change your role.
        </p>
      )}
    </div>
  );
}

async function Shop({
  shop,
  email,
  named,
}: {
  shop: Me["merchants"][number];
  email: string;
  named: boolean;
}) {
  const path = payoutAccountPath(shop.merchant_id);
  const payouts = payoutsPath(shop.merchant_id);
  const [{ account, banks }, first, firstNext] = await Promise.all([
    signedInGet<PayoutAccountPage>(path),
    signedInGet<PayoutPage>(payouts),
    signedInGet<NextPayout>(nextPayoutPath(shop.merchant_id)),
  ]);
  return (
    <section className="flex flex-col gap-8">
      {named && (
        <h2 className="text-2xl font-extrabold tracking-tight wrap-anywhere">
          {shop.business_name}
        </h2>
      )}
      <LivePayouts
        path={payouts}
        useAgainPath={
          account && canManagePayouts(shop)
            ? `${path}/${account.id}/use-again`
            : null
        }
        first={first}
        firstNext={firstNext}
      >
        {account || canManagePayouts(shop) ? (
          <div className="max-w-md">
            <ShopAccount
              path={path}
              account={account}
              banks={banks}
              email={email}
            />
          </div>
        ) : (
          <p>
            There is no payout account yet. Only the owner of the business can
            add one.
          </p>
        )}
      </LivePayouts>
    </section>
  );
}
