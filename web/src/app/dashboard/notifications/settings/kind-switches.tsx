"use client";

import { useRef, useState } from "react";

import { ApiError, postSignedIn } from "@/lib/api";
import { KINDS, type Kind, type KindChoice } from "@/lib/notifications";

/** What pops up for one person about one shop, on all their devices */
export function KindSwitches({
  path,
  first,
  title,
}: {
  path: string;
  first: KindChoice[];
  title: string;
}) {
  const [kinds, setKinds] = useState(first);
  const [error, setError] = useState("");
  // Saved one after the other, in the order they were pressed
  const queue = useRef(Promise.resolve());

  const show = (kind: Kind, on: boolean) =>
    setKinds((now) => now.map((k) => (k.kind === kind ? { ...k, on } : k)));

  function change(kind: Kind, on: boolean) {
    setError("");
    show(kind, on);
    queue.current = queue.current.then(async () => {
      try {
        await postSignedIn(path, { kind, on });
      } catch (e) {
        show(kind, !on);
        setError(
          e instanceof ApiError ? e.message : "We couldn't save your choice.",
        );
      }
    });
  }

  return (
    <fieldset>
      <legend className="mb-1 text-xl font-bold wrap-anywhere">{title}</legend>
      <p className="mb-3 text-muted-foreground">
        Only on your phones and computers with notifications on. The list always
        shows everything.
      </p>
      <ul className="divide-y border-y">
        {kinds.map(({ kind, on, always_on }) => (
          <li key={kind}>
            <label className="flex min-h-14 cursor-pointer items-center justify-between gap-4 px-2 py-2 has-disabled:cursor-default">
              <span>
                <span className="font-medium">{KINDS[kind]}</span>
                {always_on && (
                  <span className="block text-sm text-muted-foreground">
                    Always on, for your safety. You get an email too.
                  </span>
                )}
              </span>
              <input
                type="checkbox"
                role="switch"
                checked={on}
                disabled={always_on}
                onChange={(e) => change(kind, e.target.checked)}
                className="size-6 shrink-0 accent-primary"
              />
            </label>
          </li>
        ))}
      </ul>
      {error && (
        <p role="alert" className="mt-3 text-destructive">
          {error}
        </p>
      )}
    </fieldset>
  );
}
