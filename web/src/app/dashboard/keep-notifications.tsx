"use client";

import { useEffect } from "react";

import { keepOn } from "@/lib/notifications";

/** Once per visit, for those who turned notifications on in this browser */
export function KeepNotifications({ user }: { user: string }) {
  useEffect(() => {
    keepOn(user).catch(() => {
      // The old address often still works, and the next visit tries again
    });
  }, [user]);
  return null;
}
