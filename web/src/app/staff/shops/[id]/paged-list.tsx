"use client";

import { useRef, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";

import { Button } from "@/components/ui/button";
import { ApiError, getSignedIn } from "@/lib/api";

type Cursor = string | number | null;

/** A list that starts with what the page brought, newest first, and can show older ones.
 * On a small screen every row is a card, so its cells need their own names there. */
export function PagedList<
  Page extends { next: Cursor },
  Item extends { id: string | number },
>({
  path,
  first,
  added = [],
  itemsOf,
  heads,
  columns,
  empty,
  children,
}: {
  /** Can have a filter in it */
  path: string;
  first: Page;
  /** Made while the page is open */
  added?: Item[];
  itemsOf: (page: Page) => Item[];
  heads?: string[];
  /** The grid on a computer */
  columns?: string;
  empty: string;
  children: (item: Item) => ReactNode;
}) {
  const [older, setOlder] = useState<Item[]>([]);
  const [next, setNext] = useState<Cursor>(first.next);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const rows = useRef<HTMLUListElement>(null);
  const items = [...added, ...itemsOf(first), ...older];

  async function showOlder() {
    setLoading(true);
    setFailed(false);
    try {
      const page = await getSignedIn<Page>(
        `${path}${path.includes("?") ? "&" : "?"}before=${next}`,
      );
      flushSync(() => {
        setOlder([...older, ...itemsOf(page)]);
        setNext(page.next);
      });
      // The button may be gone now, so go on from the first one that was added
      (rows.current?.children[items.length] as HTMLElement | undefined)?.focus({
        preventScroll: true,
      });
    } catch (e) {
      if (!(e instanceof ApiError)) throw e;
      setFailed(true);
    } finally {
      setLoading(false);
    }
  }

  if (!items.length) return <p className="text-muted-foreground">{empty}</p>;
  return (
    <>
      <div>
        {heads && (
          <div
            aria-hidden="true"
            className={`hidden border-b pb-2 text-sm text-muted-foreground ${columns}`}
          >
            {heads.map((head) => (
              <span key={head}>{head}</span>
            ))}
          </div>
        )}
        <ul
          ref={rows}
          className={`divide-y border-b ${heads ? "max-lg:border-t" : "border-t"}`}
        >
          {items.map((item) => (
            <li
              key={item.id}
              tabIndex={-1}
              className={`py-3 outline-none ${columns ?? ""}`}
            >
              {children(item)}
            </li>
          ))}
        </ul>
      </div>
      {failed && (
        <p role="alert" className="text-destructive">
          We couldn&apos;t load older ones.
        </p>
      )}
      {next && (
        <Button
          variant="outline"
          className="h-11 self-start px-4"
          disabled={loading}
          onClick={showOlder}
        >
          {loading ? "Loading…" : failed ? "Try again" : "Show older"}
        </Button>
      )}
    </>
  );
}
