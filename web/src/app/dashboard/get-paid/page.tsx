import type { Metadata } from "next";
import { Suspense } from "react";

import { canTakePayments, getMe } from "@/lib/session";

import { NoBusiness } from "../no-business";
import { ShopCode } from "./shop-code";

export const metadata: Metadata = { title: "Get paid" };

export default function GetPaidPage() {
  return (
    <Suspense fallback={<p role="status">Loading your code…</p>}>
      <ShopCodes />
    </Suspense>
  );
}

async function ShopCodes() {
  const me = await getMe();
  if (!me.merchants.length) return <NoBusiness email={me.email} />;

  const shops = me.merchants.filter(canTakePayments);
  return (
    <>
      <h1 className="text-3xl font-extrabold tracking-tight print:hidden">
        Get paid
      </h1>
      {shops.map((shop) => (
        <ShopCode
          key={shop.code}
          code={shop.code}
          name={shop.business_name}
          siteUrl={process.env.SITE_URL}
        />
      ))}
      {!shops.length && (
        <p className="mt-2 max-w-prose">
          You can&apos;t take payments with this account. Ask the owner of the
          business to change your role.
        </p>
      )}
    </>
  );
}
