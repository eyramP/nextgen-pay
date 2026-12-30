"use client";

import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { flushSync } from "react-dom";

/** Says what was done, once the buttons that did it are gone */
export function useDone() {
  const router = useRouter();
  const [done, setDone] = useState("");
  const message = useRef<HTMLParagraphElement>(null);
  return {
    clear: () => setDone(""),
    say: (text: string, first?: () => void) => {
      flushSync(() => {
        first?.();
        setDone(text);
      });
      message.current?.focus();
      router.refresh();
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
  };
}
