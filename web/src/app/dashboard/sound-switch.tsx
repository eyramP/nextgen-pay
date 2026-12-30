"use client";

import { Volume2, VolumeX } from "lucide-react";
import { useEffect, useSyncExternalStore } from "react";

import { Button } from "@/components/ui/button";
import {
  allowSound,
  chime,
  soundIsAllowed,
  soundIsOn,
  subscribe,
  turnSound,
} from "@/lib/chime";

const no = () => false;

export function SoundSwitch() {
  const on = useSyncExternalStore(subscribe, soundIsOn, no);
  const allowed = useSyncExternalStore(subscribe, soundIsAllowed, no);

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

  const Icon = on ? Volume2 : VolumeX;
  return (
    <div className="flex flex-wrap items-center gap-3">
      {on && !allowed && (
        <p className="text-sm text-muted-foreground">
          Tap anywhere to allow sound
        </p>
      )}
      <Button
        variant="outline"
        aria-pressed={on}
        className="h-11 gap-2 px-4"
        onClick={async () => {
          turnSound(!on);
          if (on) return;
          await allowSound();
          chime(); // so they know what to listen for
        }}
      >
        <Icon aria-hidden="true" />
        Sound {on ? "on" : "off"}
      </Button>
    </div>
  );
}
