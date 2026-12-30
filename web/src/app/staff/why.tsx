"use client";

import { useState } from "react";

import { Choice } from "@/components/choice";

import { ReasonField, typedReason } from "./reason";

/** Why something of a shop is stopped, and whether its owner may know */
export function WhyFields({
  readsIt,
  hears,
}: {
  /** Where the owner reads the reason */
  readsIt: string;
  /** What the shop hears when it is about fraud */
  hears: string;
}) {
  const [aboutFraud, setAboutFraud] = useState<boolean>();
  return (
    <>
      <fieldset>
        <legend className="mb-2 text-sm font-medium">Is it about fraud?</legend>
        <div className="grid grid-cols-2 gap-2">
          <Choice
            name="about_fraud"
            value="no"
            onChange={() => setAboutFraud(false)}
          >
            No
          </Choice>
          <Choice
            name="about_fraud"
            value="yes"
            onChange={() => setAboutFraud(true)}
          >
            Yes
          </Choice>
        </div>
      </fieldset>
      <p role="status" className="font-medium">
        {aboutFraud === undefined
          ? "Your answer decides whether the owner reads the reason."
          : aboutFraud
            ? `Nobody in the shop reads the reason, or that it's about fraud. They only hear ${hears}.`
            : readsIt}
      </p>
      <ReasonField
        label="Reason"
        hint="Leave out phone numbers, account numbers and codes."
      />
    </>
  );
}

export const typedWhy = (fields: Record<string, string>) => ({
  about_fraud: fields.about_fraud === "yes",
  reason: typedReason(fields),
});
