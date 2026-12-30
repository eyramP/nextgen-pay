"use client";

import { useRef, useState } from "react";
import { flushSync } from "react-dom";

import { Button } from "@/components/ui/button";
import { postSignedIn } from "@/lib/api";
import type { ShopState } from "@/lib/staff";

/** A part of the shop's page that changes the shop, with one dialog for each change */
export function useShop<Which extends string>(path: string, first: ShopState) {
  const [state, setState] = useState(first);
  const [open, setOpen] = useState<Which | null>(null);
  const [done, setDone] = useState("");
  const message = useRef<HTMLParagraphElement>(null);
  const close = () => setOpen(null);

  return {
    state,
    open,
    close,
    show: (which: Which) => () => {
      setDone("");
      setOpen(which);
    },
    /** Done can depend on what the shop is like afterwards */
    send: async (
      action: string,
      body: object,
      done: (state: ShopState) => string,
    ) => {
      const state = await postSignedIn<ShopState>(`${path}/${action}`, body);
      flushSync(() => {
        setState(state);
        setOpen(null);
        setDone(done(state));
      });
      // The button that opened it may be gone
      message.current?.focus();
    },
    line: (
      <p
        ref={message}
        role="status"
        tabIndex={-1}
        className="font-medium outline-none empty:hidden"
      >
        {done}
      </p>
    ),
    cancel: (
      <Button variant="ghost" className="h-11" onClick={close}>
        Cancel
      </Button>
    ),
  };
}
