"use client";

import Link from "next/link";
import { useRef, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";

import { AuthForm, Field } from "@/components/auth-form";
import { Button } from "@/components/ui/button";
import { ApiError, postSignedIn } from "@/lib/api";
import { SEARCH_PATH, staffShopPath, type FoundShops } from "@/lib/staff";

const COLUMNS = "sm:grid sm:grid-cols-[2fr_8rem_2fr] sm:gap-x-6";

/** What it finds takes the place of the list. The text goes along in the request. In the
 * address it could end up in logs. */
export function ShopSearch({ children }: { children: ReactNode }) {
  const [found, setFound] = useState<FoundShops & { text: string }>();
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");
  const rows = useRef<HTMLUListElement>(null);
  const list = useRef<HTMLDivElement>(null);
  // Only the reply to the latest question is shown
  const asked = useRef(0);

  async function showMore(shown: FoundShops & { text: string }) {
    const mine = ++asked.current;
    setLoadingMore(true);
    setError("");
    try {
      const more = await postSignedIn<FoundShops>(SEARCH_PATH, {
        text: shown.text,
        after: shown.next,
      });
      if (mine !== asked.current) return;
      flushSync(() =>
        setFound({ ...shown, ...more, shops: [...shown.shops, ...more.shops] }),
      );
      // The button may be gone now, so go on from the first one that was added
      rows.current?.children[shown.shops.length]
        ?.querySelector("a")
        ?.focus({ preventScroll: true });
    } catch (e) {
      if (!(e instanceof ApiError)) throw e;
      if (mine === asked.current) setError("We couldn't load more shops.");
    } finally {
      if (mine === asked.current) setLoadingMore(false);
    }
  }

  function showList() {
    asked.current++;
    flushSync(() => {
      setFound(undefined);
      setLoadingMore(false);
      setError("");
    });
    // The button is gone now
    list.current?.focus({ preventScroll: true });
  }

  return (
    <>
      <search className="max-w-md">
        <AuthForm
          submit="Search"
          onSend={async (fields) => {
            const text = fields.text.trim();
            if (text.length < 3) {
              throw new ApiError("Enter at least 3 letters or numbers.");
            }
            const mine = ++asked.current;
            setLoadingMore(false);
            setError("");
            const page = await postSignedIn<FoundShops>(SEARCH_PATH, { text });
            if (mine === asked.current) setFound({ ...page, text });
          }}
        >
          <Field
            label="Find a shop"
            hint="By its name, its code, the owner's email or a payment's reference. Every search is saved in the log."
            name="text"
            type="search"
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            maxLength={100}
          />
        </AuthForm>
      </search>
      <p role="status" className={found?.shops.length ? "sr-only" : undefined}>
        {found &&
          (found.shops.length
            ? `${found.shops.length}${found.next ? " or more" : ""} found`
            : "No shop found. Check the spelling, or try the owner's email.")}
      </p>
      {!!found?.shops.length && (
        <div>
          <div
            aria-hidden="true"
            className={`hidden border-b pb-2 text-sm text-muted-foreground ${COLUMNS}`}
          >
            <span>Shop</span>
            <span>Code</span>
            <span>Owner</span>
          </div>
          <ul ref={rows} className="divide-y border-b max-sm:border-t">
            {found.shops.map(({ id, code, business_name, owners }) => (
              <li key={id} className={`items-center py-2 ${COLUMNS}`}>
                <Link
                  href={staffShopPath(id)}
                  // Loading it early would count as opening it
                  prefetch={false}
                  className="flex min-h-11 items-center font-medium wrap-anywhere underline underline-offset-4"
                >
                  {business_name}
                </Link>
                <p>
                  <span className="text-muted-foreground sm:sr-only">
                    Code{" "}
                  </span>
                  {code}
                </p>
                <p className="wrap-anywhere">
                  <span className="text-muted-foreground sm:sr-only">
                    Owner{" "}
                  </span>
                  {owners.join(", ") || "Nobody"}
                </p>
              </li>
            ))}
          </ul>
        </div>
      )}
      {error && (
        <p role="alert" className="text-destructive">
          {error}
        </p>
      )}
      {found?.next && (
        <Button
          variant="outline"
          className="h-11 self-start px-4"
          disabled={loadingMore}
          onClick={() => showMore(found)}
        >
          {loadingMore ? "Loading…" : error ? "Try again" : "Show more"}
        </Button>
      )}
      {found && (
        <Button
          variant="outline"
          className="h-11 self-start px-4"
          onClick={showList}
        >
          Back to the list
        </Button>
      )}
      {/* Kept, so it is as it was afterwards */}
      <div
        ref={list}
        hidden={found !== undefined}
        tabIndex={-1}
        className="outline-none"
      >
        {children}
      </div>
    </>
  );
}
