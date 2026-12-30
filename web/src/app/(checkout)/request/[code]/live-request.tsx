"use client";

import Link from "next/link";
import { useState } from "react";

import { PageTitle } from "@/components/auth-form";
import { buttonVariants } from "@/components/ui/button";
import { get } from "@/lib/api";
import { lastAttempt } from "@/lib/checkout";
import { cedis } from "@/lib/money";
import type { PublicRequest } from "@/lib/requests";
import { useInBrowser } from "@/lib/use-in-browser";
import { usePolling } from "@/lib/use-polling";

import { NoPayments } from "../../pay/[code]/no-payments";
import { PayForm } from "../../pay/[code]/pay-form";

const CHECK_EVERY_MS = 4000;

const ENDED = {
  paid: { title: "Already paid", text: "Nobody can pay it again." },
  expired: {
    title: "This request has expired",
    text: "You can't pay it anymore. Ask the shop for a new one.",
  },
  cancelled: {
    title: "The shop cancelled this request",
    text: "You can't pay it anymore. Ask the shop for a new one.",
  },
};

/** Someone else can pay it, or the shop can cancel it, while this page is open */
export function LiveRequest({ first }: { first: PublicRequest }) {
  const inBrowser = useInBrowser();
  const [request, setRequest] = useState(first);
  const { shop, amount, note, status } = request;

  usePolling(
    async () => {
      try {
        setRequest(await get<PublicRequest>(`/requests/${request.code}`));
      } catch {
        // Paying checks again, and explains what is wrong
      }
    },
    CHECK_EVERY_MS,
    status === "waiting",
  );

  const ended = status !== "waiting" && ENDED[status];
  // Waits for it to continue, so the form comes back by itself
  const paused = !ended && !shop.takes_payments;
  const mine = inBrowser && ended && lastAttempt(request.code)?.receipt;

  return (
    <>
      <div role="status">
        {paused ? (
          <NoPayments shop={shop} />
        ) : (
          <PageTitle title={ended ? ended.title : `Pay ${shop.business_name}`}>
            {ended && ended.text}
          </PageTitle>
        )}
      </div>
      <div className="rounded-lg bg-card p-5 text-card-foreground">
        <p className="text-4xl font-extrabold tracking-tight wrap-anywhere">
          {cedis(amount)}
        </p>
        {ended && <p className="wrap-anywhere">{shop.business_name}</p>}
        {note && <p className="wrap-anywhere">{note}</p>}
      </div>
      {!ended && !paused && <PayForm shop={shop} request={request} />}
      {mine && (
        <Link
          href={`/receipt/${mine}`}
          className={buttonVariants({ className: "h-11" })}
        >
          See your payment
        </Link>
      )}
    </>
  );
}
