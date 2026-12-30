import type { Metadata } from "next";
import { Suspense } from "react";

import type { Receipt } from "@/lib/checkout";
import { CONFIG_PATH, type NotificationConfig } from "@/lib/notifications";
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
  const [receipt, { firebase }] = await Promise.all([
    publicGet<Receipt>(`/receipts/${encodeURIComponent(id)}`),
    // The receipt matters more, so it is shown without this too
    publicGet<NotificationConfig>(CONFIG_PATH).catch(() => ({
      firebase: null,
    })),
  ]);
  return <LiveReceipt first={receipt} keys={firebase} />;
}
