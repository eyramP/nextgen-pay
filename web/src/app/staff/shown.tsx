"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useEffectEvent, useState } from "react";

import { TO_DO_PAGE } from "@/lib/staff";
import { see } from "@/lib/staff-bell";

/** Goes to the one that was pressed in the bell, and tells the bell what this page shows */
export function Shown({ ids }: { ids: string[] }) {
  const router = useRouter();
  const pressed = useSearchParams().get("show");
  const [gone, setGone] = useState(false);

  useEffect(() => void see(ids), [ids]);

  const goTo = useEffectEvent((id: string) => {
    const card = document.getElementById(id);
    setGone(!card);
    if (card) {
      // Only for now, or every click in it would mark it
      card.tabIndex = -1;
      card.addEventListener("blur", () => card.removeAttribute("tabindex"), {
        once: true,
      });
      card.focus();
    }
    // So pressing it again in the bell reads the list again
    router.replace(TO_DO_PAGE, { scroll: false });
  });
  useEffect(() => {
    if (!pressed) return;
    // Once Next.js has scrolled to the top
    const timer = setTimeout(() => goTo(pressed));
    return () => clearTimeout(timer);
  }, [pressed]);

  return (
    <p role="status" className="font-medium empty:hidden">
      {gone &&
        "That no longer waits for you. A colleague may have answered it."}
    </p>
  );
}
