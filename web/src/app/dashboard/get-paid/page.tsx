import type { Metadata } from "next";
import { Suspense } from "react";

import { requestsPath, type RequestList } from "@/lib/requests";
import { canTakePayments, getMe, signedInGet, type Me } from "@/lib/session";

import { NoBusiness } from "../no-business";
import { Requests } from "./requests";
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
        <Shop key={shop.code} shop={shop} />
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

async function Shop({ shop }: { shop: Me["merchants"][number] }) {
  const siteUrl = process.env.SITE_URL;
  const requests = `requests-${shop.code}`;
  return (
    <div className="flex flex-col gap-x-16 gap-y-6 py-6 lg:flex-row lg:items-start print:block print:break-inside-avoid print:py-0 print:not-last:break-after-page">
      <a
        href={`#${requests}`}
        className="flex min-h-11 items-center font-medium underline underline-offset-4 lg:hidden print:hidden"
      >
        Ask for an exact amount
      </a>
      <ShopCode code={shop.code} name={shop.business_name} siteUrl={siteUrl} />
      <div id={requests} className="w-full max-w-sm scroll-mt-5">
        <Requests
          shop={shop}
          first={await signedInGet<RequestList>(requestsPath(shop.merchant_id))}
          siteUrl={siteUrl}
        />
      </div>
    </div>
  );
}
