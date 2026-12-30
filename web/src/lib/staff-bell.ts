import { postSignedIn } from "./api";
import type { BellLine } from "./news";

export type StaffBell = { news: BellLine[] };

export const BELL_PATH = "/staff/bell";

/** What was seen on this page, in the bell or on To do. A reply that was already on its
 * way can still call it new */
let seen: ReadonlySet<string> = new Set();
const NOTHING: ReadonlySet<string> = new Set();
let tellBell: (() => void) | undefined;

function change(next: ReadonlySet<string>) {
  seen = next;
  tellBell?.();
}

export const seenHere = {
  now: () => seen,
  onServer: () => NOTHING,
  subscribe(tell: () => void) {
    tellBell = tell;
    return () => {
      if (tellBell === tell) tellBell = undefined;
    };
  },
};

const without = (ids: string[]) =>
  new Set([...seen].filter((id) => !ids.includes(id)));

export async function see(ids: string[]) {
  const added = ids.filter((id) => !seen.has(id));
  if (!added.length) return;
  change(new Set([...seen, ...added]));
  try {
    await postSignedIn(`${BELL_PATH}/seen`, { ids: added });
  } catch {
    // The number comes back
    change(without(added));
  }
}

/** Those that no longer wait. When one comes back it is new again */
export function forget(ids: string[]) {
  if (ids.some((id) => seen.has(id))) change(without(ids));
}
