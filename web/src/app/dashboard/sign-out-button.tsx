"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { signOut } from "@/lib/notifications";

export function SignOutButton() {
  const [failed, setFailed] = useState(false);
  return (
    <div className="flex items-center gap-3">
      {failed && (
        <p role="alert" className="text-sm text-destructive">
          Couldn&apos;t sign out. Try again.
        </p>
      )}
      <Button
        variant="outline"
        className="h-11 px-4"
        onClick={async () => {
          try {
            await signOut();
            // A full page load, so no account details stay in memory
            // eslint-disable-next-line @next/next/no-location-assign-relative-destination
            window.location.assign("/login");
          } catch {
            setFailed(true);
          }
        }}
      >
        Sign out
      </Button>
    </div>
  );
}
