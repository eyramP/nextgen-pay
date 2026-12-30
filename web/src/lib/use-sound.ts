import { useEffect, useSyncExternalStore } from "react";

import { allowSound, soundIsOn, subscribe } from "./chime";

/** Makes sure that the browser lets the sound play, for those who turned it on */
export function useSound() {
  const on = useSyncExternalStore(subscribe, soundIsOn, () => false);

  // After a reload the browser stays silent until the first tap or key press.
  // A touch only counts once the finger lifts, so not pointerdown
  useEffect(() => {
    if (!on) return;
    const allow = () => void allowSound();
    window.addEventListener("pointerup", allow);
    window.addEventListener("keydown", allow);
    return () => {
      window.removeEventListener("pointerup", allow);
      window.removeEventListener("keydown", allow);
    };
  }, [on]);
}
