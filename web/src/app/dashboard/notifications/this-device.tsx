"use client";

import { useState, useSyncExternalStore } from "react";

import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api";
import {
  deviceState,
  onDeviceChange,
  turnOff,
  turnOn,
  type DeviceState,
  type FirebaseKeys,
} from "@/lib/notifications";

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
  const state = useSyncExternalStore<DeviceState | null>(
    onDeviceChange,
    () => deviceState(user),
    () => null,
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function change(action: () => Promise<void>, problem: string) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : problem);
    } finally {
      setBusy(false);
    }
  }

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
      {state === "off" && (
        <Button
          className="h-11 px-5"
          aria-disabled={busy}
          onClick={() =>
            change(
              () => turnOn(user, keys),
              "We couldn't turn notifications on. Please try again.",
            )
          }
        >
          {busy ? "Turning on…" : "Turn on notifications"}
        </Button>
      )}
      {state === "on" && (
        <Button
          variant="outline"
          className="h-11 px-4"
          aria-disabled={busy}
          onClick={() =>
            change(
              turnOff,
              "We couldn't turn notifications off. Please try again.",
            )
          }
        >
          {busy ? "Turning off…" : "Turn off on this device"}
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
