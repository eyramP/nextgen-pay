"use client";

import { cn } from "cn";
import Link from "next/link";
import { useState } from "react";

import { buttonVariants } from "@/components/ui/button";
import { getSignedIn } from "@/lib/api";
import { nextPayoutPath, type NextPayout } from "@/lib/payouts";
import { usePolling } from "@/lib/use-polling";

import { Message } from "./message";
import { PayoutProblems } from "./payout-messages";

const CHECK_EVERY_MS = 60_000;

/** On Home: only what someone should know about payouts */
export function HomePayouts({
  merchantId,
  isOwner,
  first,
}: {
  merchantId: string;
  isOwner: boolean;
  first: NextPayout;
}) {
  const [payout, setPayout] = useState(first);

  usePolling(async () => {
    try {
      setPayout(await getSignedIn<NextPayout>(nextPayoutPath(merchantId)));
    } catch {
      // The payments on this page already say when we can't be reached
    }
  }, CHECK_EVERY_MS);

  const link = (text: string) => (
    <Link
      href="/dashboard/payouts"
      className={cn(buttonVariants({ variant: "outline" }), "h-11 px-4")}
    >
      {text}
    </Link>
  );
  return (
    <>
      {payout.account === "none" && (
        <Message
          title="Your money is waiting"
          text={
            isOwner
              ? "Tell us where to send it. We keep it for you until then."
              : "The owner of the business still has to add a payout account. We keep the money until then."
          }
        >
          {isOwner && link("Add a payout account")}
        </Message>
      )}
      <PayoutProblems payout={payout} isOwner={isOwner}>
        {link("Go to payouts")}
      </PayoutProblems>
    </>
  );
}
