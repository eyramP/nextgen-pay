import type { Metadata } from "next";
import { Suspense } from "react";

import { papersPath, type Business } from "@/lib/papers";
import { canSendPapers, getMe, signedInGet, type Me } from "@/lib/session";

import { NoBusiness } from "../no-business";
import { SendPapers } from "./send-papers";

export const metadata: Metadata = { title: "Business papers" };

export default function PapersPage() {
  return (
    <Suspense fallback={<p role="status">Loading your business…</p>}>
      <AllPapers />
    </Suspense>
  );
}

async function AllPapers() {
  const { merchants, email } = await getMe();
  if (!merchants.length) return <NoBusiness email={email} />;

  const shops = merchants.filter(canSendPapers);
  return (
    <div className="flex max-w-md flex-col gap-8">
      <h1 className="text-3xl font-extrabold tracking-tight">
        Business papers
      </h1>
      {shops.map((shop) => (
        <ShopPapers key={shop.merchant_id} shop={shop} />
      ))}
      {!shops.length && (
        <p>Only the owner of the business can send its papers.</p>
      )}
    </div>
  );
}

async function ShopPapers({ shop }: { shop: Me["merchants"][number] }) {
  const path = papersPath(shop.merchant_id);
  const { papers } = await signedInGet<Business>(path);
  return (
    <section className="flex flex-col gap-5">
      <h2 className="text-xl font-bold wrap-anywhere">{shop.business_name}</h2>
      <SendPapers path={path} papers={papers} />
    </section>
  );
}
