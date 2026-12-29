"use client";

import { useEffect } from "react";

import { Button } from "@/components/ui/button";
import {
  checkFollowing,
  follow,
  followState,
  unfollow,
  type FirebaseKeys,
} from "@/lib/notifications";
import { useAction, useDeviceState } from "@/lib/use-notifications";

/** Lets a customer hear about this payment, also when the page is closed */
export function TellMe({
  payment,
  keys,
  paid,
}: {
  payment: string;
  keys: FirebaseKeys;
  paid: boolean;
}) {
  const state = useDeviceState(() => followState(payment));
  const { busy, error, run } = useAction();
  const on = state === "on";
  const news = paid ? "if you get money back" : "when your payment is done";

  useEffect(() => {
    checkFollowing().catch(() => {});
  }, []);

  // iPhones only allow it in an app on the Home Screen, too much for one payment
  if (!state || state === "impossible" || state === "iphone") return null;
  return (
    <section
      aria-label="Hear about this payment"
      className="flex flex-col gap-3 print:hidden"
    >
      <p role="status" className="text-sm">
        {on && `We'll tell you on this device ${news}.`}
        {state === "off" &&
          `Hear ${news}, also when this page is closed. Your browser asks you to allow it.`}
        {state === "blocked" &&
          "This browser blocks notifications from us, so keep this page to see what happens."}
      </p>
      {/* The same button for both, so the keyboard stays on it */}
      {(on || state === "off") && (
        <Button
          variant="outline"
          className="h-11"
          aria-disabled={busy}
          onClick={() =>
            run(
              () => (on ? unfollow(payment) : follow(payment, keys)),
              "We couldn't change this. Please try again.",
            )
          }
        >
          {busy
            ? "One moment…"
            : on
              ? "Stop telling me"
              : "Tell me about this payment"}
        </Button>
      )}
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
    </section>
  );
}
