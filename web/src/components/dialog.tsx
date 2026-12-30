"use client";

import { useId, type ReactNode } from "react";

/** Closing it gives the focus back to what opened it */
function open(dialog: HTMLDialogElement) {
  dialog.showModal();
  return () => dialog.close();
}

/** On top of the page, which can't be used until it is closed. Render it while it is open. */
export function Dialog({
  title,
  urgent = false,
  onClose,
  children,
}: {
  title: string;
  /** Read out at once, for what appears by itself */
  urgent?: boolean;
  /** Also with the Escape key */
  onClose: () => void;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <dialog
      ref={open}
      role={urgent ? "alertdialog" : undefined}
      aria-labelledby={`${id}-title`}
      aria-describedby={urgent ? `${id}-text` : undefined}
      // Only the Escape key does this, while "close" also follows when it is taken away
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      className="m-auto w-[calc(100%-2.5rem)] max-w-md rounded-lg border bg-background p-5 text-foreground backdrop:bg-black/50"
    >
      <h2
        id={`${id}-title`}
        className="mb-3 text-xl font-extrabold tracking-tight wrap-anywhere"
      >
        {title}
      </h2>
      <div id={`${id}-text`} className="flex flex-col gap-4">
        {children}
      </div>
    </dialog>
  );
}
