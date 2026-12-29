import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { Suspense } from "react";

import type { Receipt } from "@/lib/checkout";
import { publicGet } from "@/lib/public-api";

import { ChooseCard } from "./choose-card";

export const metadata: Metadata = {
  title: "Simulated card page",
  robots: { index: false },
};

export default function CardPage({ params }: PageProps<"/card/[id]">) {
  return (
    <Suspense fallback={<p role="status">Loading the card page…</p>}>
      {params.then(({ id }) => (
        <Loaded id={id} />
      ))}
    </Suspense>
  );
}

async function Loaded({ id }: { id: string }) {
  const receipt = await publicGet<Receipt>(`/receipts/${encodeURIComponent(id)}`);
  // Finished, too late, or not by card
  if (!receipt.simulated_card) redirect(`/receipt/${receipt.id}`);
  return <ChooseCard receipt={receipt} />;
}
