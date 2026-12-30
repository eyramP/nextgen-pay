"use client";

import { cn } from "cn";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { buttonVariants } from "@/components/ui/button";
import { ApiError, getSignedIn } from "@/lib/api";
import { paymentPath, type Payment } from "@/lib/payments";
import type { Shop } from "@/lib/refunds";
import { usePolling } from "@/lib/use-polling";

import { PaymentRow } from "../payment-row";

const CHECK_EVERY_MS = 4000;

/** The one payment that a notification is about, however old it is */
export function OpenedPayment({
  shop,
  first,
  named,
}: {
  shop: Shop;
  first: Payment;
  /** For someone in more than one shop */
  named: boolean;
}) {
  const router = useRouter();
  const [payment, setPayment] = useState(first);
  const [failed, setFailed] = useState(false);

  usePolling(async () => {
    try {
      setPayment(
        await getSignedIn<Payment>(paymentPath(shop.merchant_id, first.id)),
      );
      setFailed(false);
    } catch (e) {
      // No longer in this team, so the page says so
      if (e instanceof ApiError && e.status === 404) router.refresh();
      setFailed(true);
    }
  }, CHECK_EVERY_MS);

  return (
    <section
      aria-label="From your notification"
      className="flex flex-col gap-3"
    >
      <div className="flex items-center justify-between gap-4">
        <h2 className="min-w-0 text-xl font-bold wrap-anywhere">
          From your notification
          {named && (
            <span className="block text-base font-medium text-muted-foreground">
              {shop.business_name}
            </span>
          )}
        </h2>
        <Link
          href="/dashboard/payments"
          className={cn(buttonVariants({ variant: "outline" }), "h-11 px-4")}
        >
          Close
        </Link>
      </div>
      <ul className="border-y">
        <PaymentRow payment={payment} shop={shop} startOpen />
      </ul>
      {failed && (
        <p role="alert" className="text-destructive">
          We can&apos;t check this payment right now. Still trying…
        </p>
      )}
    </section>
  );
}
