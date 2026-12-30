"use client";

import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { PageTitle } from "@/components/auth-form";
import { Button } from "@/components/ui/button";
import { ApiError, postFor } from "@/lib/api";
import type { Receipt } from "@/lib/checkout";
import { cedis } from "@/lib/money";

const TEST_CARDS = [
  { last4: "4242", name: "Visa ending 4242", does: "Pays" },
  { last4: "4444", name: "Mastercard ending 4444", does: "Pays" },
  { last4: "0002", name: "Visa ending 0002", does: "Is declined" },
  { last4: "9995", name: "Mastercard ending 9995", does: "Has too little money" },
];

/** Stands in for the card company's own page. There is nowhere to type a card. */
export function ChooseCard({ receipt }: { receipt: Receipt }) {
  const router = useRouter();
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  // Buttons are only disabled at the next render, too late for a quick second tap
  const busy = useRef(false);

  async function choose(card: string | null) {
    if (busy.current) return;
    busy.current = true;
    setSending(true);
    setError("");
    try {
      await postFor<Receipt>(`/receipts/${receipt.id}/simulated-card`, { card });
      // Replaced, so the back button doesn't return to a page that is used up
      router.replace(`/receipt/${receipt.id}`);
    } catch (e) {
      if (!(e instanceof ApiError)) throw e;
      setError(e.message);
    } finally {
      busy.current = false;
      setSending(false);
    }
  }

  return (
    <section className="flex flex-col gap-5 rounded-2xl border-4 border-foreground bg-background p-5">
      <p className="text-sm font-bold">Simulated card company</p>
      <PageTitle title={`Pay ${cedis(receipt.amount)}`}>
        To {receipt.shop.business_name}. Choose a test card.
      </PageTitle>
      <ul className="flex flex-col gap-2">
        {TEST_CARDS.map(({ last4, name, does }) => (
          <li key={last4}>
            <Button
              variant="outline"
              className="h-auto min-h-14 w-full flex-col items-start gap-0 px-4 py-2"
              disabled={sending}
              onClick={() => choose(last4)}
            >
              {name}
              <span className="text-sm font-normal">{does}</span>
            </Button>
          </li>
        ))}
      </ul>
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
      <Button
        variant="ghost"
        className="h-11"
        disabled={sending}
        onClick={() => choose(null)}
      >
        Cancel this payment
      </Button>
      <p className="text-sm text-muted-foreground">
        These cards aren&apos;t real, and there is nowhere to type a card number.
      </p>
    </section>
  );
}
