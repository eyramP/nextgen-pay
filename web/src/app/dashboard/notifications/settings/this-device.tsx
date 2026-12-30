"use client";

import { Button } from "@/components/ui/button";
import {
  deviceState,
  turnOff,
  turnOn,
  type DeviceState,
  type FirebaseKeys,
} from "@/lib/notifications";
import { useAction, useDeviceState } from "@/lib/use-notifications";

const TEXTS: Record<DeviceState, string> = {
  on: "Notifications are on in this browser.",
  off: "Hear about payments, payouts and refunds, also when this page is closed. Your browser asks you to allow it.",
  blocked:
    "This browser blocks notifications from us. Allow them for this site in your browser's settings, then come back.",
  impossible:
    "This browser can't show notifications here. Everything else works the same.",
  iphone: "On an iPhone or iPad, add this site to your Home Screen first:",
};

/** Turning notifications on and off in this browser */
export function ThisDevice({
  user,
  keys,
}: {
  user: string;
  keys: FirebaseKeys;
}) {
  const state = useDeviceState(() => deviceState(user));
  const { busy, error, run } = useAction();
  const on = state === "on";

  return (
    <section className="flex flex-col items-start gap-4 rounded-lg bg-card p-5 text-card-foreground">
      <h2 className="text-xl font-bold">This device</h2>
      <p role="status">{state ? TEXTS[state] : "Checking this browser…"}</p>
      {state === "iphone" && (
        <ol className="list-decimal pl-5">
          <li>Tap the Share button of your browser.</li>
          <li>Choose “Add to Home Screen”.</li>
          <li>Open it from your Home Screen and sign in there.</li>
          <li>Come back to this page and turn notifications on.</li>
        </ol>
      )}
      {/* The same button for both, so the keyboard stays on it */}
      {(on || state === "off") && (
        <Button
          variant={on ? "outline" : "default"}
          className="h-11 px-5"
          aria-disabled={busy}
          onClick={() =>
            run(
              () => (on ? turnOff() : turnOn(user, keys)),
              "We couldn't change this. Please try again.",
            )
          }
        >
          {busy
            ? "One moment…"
            : on
              ? "Turn off on this device"
              : "Turn on notifications"}
        </Button>
      )}
      {error && (
        <p role="alert" className="text-destructive">
          {error}
        </p>
      )}
    </section>
  );
}
