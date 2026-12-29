import type { Metadata } from "next";
import { Suspense } from "react";

import { paymentsPath, type PaymentPage } from "@/lib/payments";
import { getMe, signedInGet } from "@/lib/session";

import { NoBusiness } from "../no-business";
import { AllPayments } from "./all-payments";

export const metadata: Metadata = { title: "Payments" };

export default function PaymentsPage() {
  return (
    <Suspense fallback={<p role="status">Loading your payments…</p>}>
      <Payments />
    </Suspense>
  );
}

async function Payments() {
  const { merchants, email } = await getMe();
  if (!merchants.length) return <NoBusiness email={email} />;
  const shop = merchants[0].merchant_id;
  return (
    <AllPayments
      // Starts over when someone joins or leaves a shop
      key={merchants.map((m) => m.merchant_id).join()}
      shops={merchants}
      first={await signedInGet<PaymentPage>(paymentsPath({ shop }))}
    />
  );
}
