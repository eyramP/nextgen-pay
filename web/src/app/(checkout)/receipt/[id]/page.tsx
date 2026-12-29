import type { Metadata } from "next";
import { Suspense } from "react";

import type { Receipt } from "@/lib/checkout";
import { publicGet } from "@/lib/public-api";

import { LiveReceipt } from "./live-receipt";

export const metadata: Metadata = {
  title: "Your payment",
  robots: { index: false },
};

export default function ReceiptPage({ params }: PageProps<"/receipt/[id]">) {
  return (
    <Suspense fallback={<p role="status">Loading your payment…</p>}>
      {params.then(({ id }) => (
        <Loaded id={id} />
      ))}
    </Suspense>
  );
}

async function Loaded({ id }: { id: string }) {
  return (
    <LiveReceipt
      first={await publicGet<Receipt>(`/receipts/${encodeURIComponent(id)}`)}
    />
  );
}
