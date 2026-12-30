import type { Metadata } from "next";
import { Suspense } from "react";

import { PageTitle } from "@/components/auth-form";
import type { Shop } from "@/lib/checkout";
import { publicGet } from "@/lib/public-api";

import { PayForm } from "./pay-form";

export const metadata: Metadata = { title: "Pay", robots: { index: false } };

export default function PayPage({ params }: PageProps<"/pay/[code]">) {
  return (
    <Suspense fallback={<p role="status">Finding the shop…</p>}>
      {params.then(({ code }) => (
        <Checkout code={code} />
      ))}
    </Suspense>
  );
}

async function Checkout({ code }: { code: string }) {
  const shop = await publicGet<Shop>(`/shops/${encodeURIComponent(code)}`);
  return (
    <>
      <PageTitle title={`Pay ${shop.business_name}`} />
      <PayForm shop={shop} />
    </>
  );
}
