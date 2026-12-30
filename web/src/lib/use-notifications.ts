import { useState, useSyncExternalStore } from "react";

import { ApiError } from "./api";
import { onDeviceChange, type DeviceState } from "./notifications";

/** Null until the browser has been checked */
export const useDeviceState = (state: () => DeviceState) =>
  useSyncExternalStore<DeviceState | null>(onDeviceChange, state, () => null);

/** One change at a time, with an error to show when it fails */
export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run(action: () => Promise<void>, problem: string) {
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

  return { busy, error, run };
}
