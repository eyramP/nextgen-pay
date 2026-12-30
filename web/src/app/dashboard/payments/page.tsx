import type { Metadata } from "next";
import { Suspense } from "react";

import {
  paymentPath,
  paymentsPath,
  type Payment,
  type PaymentPage,
} from "@/lib/payments";
import { getMe, signedInFind, signedInGet, type Me } from "@/lib/session";

import { NoBusiness } from "../no-business";
import { AllPayments } from "./all-payments";
import { OpenedPayment } from "./opened-payment";

export const metadata: Metadata = { title: "Payments" };

type Query = PageProps<"/dashboard/payments">["searchParams"];

/** With ?payment=… from a notification, that one is open at the top */
export default function PaymentsPage({
  searchParams,
}: PageProps<"/dashboard/payments">) {
  return (
    <Suspense fallback={<p role="status">Loading your payments…</p>}>
      <Payments query={searchParams} />
    </Suspense>
  );
}

async function Payments({ query }: { query: Query }) {
  const { merchants, email } = await getMe();
  if (!merchants.length) return <NoBusiness email={email} />;
  const shop = merchants[0].merchant_id;
  const { payment: asked } = await query;
  const [first, opened] = await Promise.all([
    signedInGet<PaymentPage>(paymentsPath({ shop })),
    asked ? find(asked, merchants) : undefined,
  ]);
  return (
    <AllPayments
      // Starts over when someone joins or leaves a shop
      key={merchants.map((m) => m.merchant_id).join()}
      shops={merchants}
      first={first}
      openedId={opened?.payment.id}
      opened={
        opened ? (
          <OpenedPayment
            key={opened.payment.id}
            shop={opened.shop}
            first={opened.payment}
            named={merchants.length > 1}
          />
        ) : (
          opened === null && (
            <p role="status" className="rounded-lg border border-input p-5">
              We couldn&apos;t find that payment. It may be from a business you
              no longer work in.
            </p>
          )
        )
      }
    />
  );
}

const ID = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

/** The address only says which payment, not in which of someone's shops. The API checks
 * that they may see it. */
async function find(id: string | string[], shops: Me["merchants"]) {
  // It goes into the address of the API, so nothing else may
  if (typeof id !== "string" || !ID.test(id)) return null;
  const found = await Promise.all(
    shops.map(async (shop) => {
      const payment = await signedInFind<Payment>(
        paymentPath(shop.merchant_id, id),
      );
      return payment && { shop, payment };
    }),
  );
  return found.find((one) => one !== null) ?? null;
}
