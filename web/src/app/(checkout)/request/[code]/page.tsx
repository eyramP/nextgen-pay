import type { Metadata } from "next";
import { Suspense } from "react";

import { publicGet } from "@/lib/public-api";
import type { PublicRequest } from "@/lib/requests";

import { LiveRequest } from "./live-request";

export const metadata: Metadata = { title: "Pay", robots: { index: false } };

export default function RequestPage({ params }: PageProps<"/request/[code]">) {
  return (
    <Suspense fallback={<p role="status">Finding the request…</p>}>
      {params.then(({ code }) => (
        <Loaded code={code} />
      ))}
    </Suspense>
  );
}

async function Loaded({ code }: { code: string }) {
  return (
    <LiveRequest
      first={await publicGet<PublicRequest>(
        `/requests/${encodeURIComponent(code)}`,
      )}
    />
  );
}
