"use client";

import { useState, type ComponentProps } from "react";

import type { PayoutAccount } from "@/lib/payouts";

import { AddAccount, StepTitle } from "./add-account";

/** Where a shop's money goes, or the steps to add it */
export function ShopAccount({
  account,
  ...props
}: Omit<ComponentProps<typeof AddAccount>, "onAdded"> & {
  account: PayoutAccount | null;
}) {
  const [added, setAdded] = useState<PayoutAccount>();
  const shown = account ?? added;
  if (!shown) return <AddAccount {...props} onAdded={setAdded} />;

  const Title = added ? StepTitle : "h3";
  return (
    <div className="flex flex-col gap-1 rounded-lg bg-card p-5 text-card-foreground">
      <Title className="font-medium outline-none">Your money goes to</Title>
      <p className="text-2xl font-extrabold tracking-tight wrap-anywhere">
        {shown.institution_name}
      </p>
      <p>{shown.number}</p>
      <p className="wrap-anywhere">
        {shown.holder_name}
        {shown.simulated && " (simulated name)"}
      </p>
    </div>
  );
}
