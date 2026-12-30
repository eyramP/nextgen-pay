"use client";

import { Volume2, VolumeX } from "lucide-react";
import { useSyncExternalStore } from "react";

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

/** For the payment sound on this device. The bell plays it */
export function SoundSwitch() {
  const on = useSyncExternalStore(subscribe, soundIsOn, no);
  const allowed = useSyncExternalStore(subscribe, soundIsAllowed, no);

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
