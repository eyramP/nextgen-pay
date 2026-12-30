"use client";

import { useRouter } from "next/navigation";
import { useRef, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";

import { Button } from "@/components/ui/button";
import { ApiError, getSignedIn } from "@/lib/api";
import {
  PAGE_SIZE,
  paymentsPath,
  PERIODS,
  STATUSES,
  withLatest,
  type PaymentPage,
  type Period,
  type Status,
} from "@/lib/payments";
import type { Me } from "@/lib/session";
import { usePolling } from "@/lib/use-polling";

import { Choices } from "../choices";
import { PaymentRow } from "../payment-row";

const CHECK_EVERY_MS = 4000;
const MOST = 100; // that the API sends at once

type Filter = { shop: string; period?: Period; status?: Status };

/** Every payment of a shop, newest first, kept up to date while it is open */
export function AllPayments({
  shops,
  first,
  opened,
  openedId,
}: {
  shops: Me["merchants"];
  first: PaymentPage;
  /** What a notification is about. It is not in the list a second time */
  opened?: ReactNode;
  openedId?: string;
}) {
  const router = useRouter();
  const [filter, setFilter] = useState<Filter>({
    shop: shops[0].merchant_id,
  });
  // Empty while another choice is loading
  const [list, setList] = useState<PaymentPage | undefined>(first);
  const [error, setError] = useState("");
  const [loadingMore, setLoadingMore] = useState(false);
  const rows = useRef<HTMLUListElement>(null);
  // Which request is the latest. Replies to older ones are out of date
  const requests = useRef(0);

  function failed(e: unknown, message: string) {
    if (e instanceof ApiError && (e.status === 403 || e.status === 404)) {
      // No longer in this team, so ask again which shops to show
      router.refresh();
    }
    setError(message);
  }

  async function check(filter: Filter, shown?: PaymentPage) {
    const request = ++requests.current;
    // Also those further down can still change, like from waiting to paid
    const limit = Math.min(
      Math.max(shown?.payments.length ?? 0, PAGE_SIZE),
      MOST,
    );
    try {
      const latest = await getSignedIn<PaymentPage>(
        paymentsPath({ ...filter, limit }),
      );
      if (request !== requests.current) return;
      setList(shown ? withLatest(shown, latest) : latest);
      setError("");
    } catch (e) {
      if (request !== requests.current) return;
      failed(e, "We can't check your payments right now. Still trying…");
    }
  }

  usePolling(async () => {
    if (!loadingMore) await check(filter, list);
  }, CHECK_EVERY_MS);

  function choose(change: Partial<Filter>) {
    const next = { ...filter, ...change };
    setFilter(next);
    setList(undefined);
    setError("");
    setLoadingMore(false);
    void check(next);
  }

  async function loadMore(shown: PaymentPage) {
    const request = ++requests.current;
    setLoadingMore(true);
    setError("");
    try {
      const more = await getSignedIn<PaymentPage>(
        paymentsPath({ ...filter, before: shown.next }),
      );
      if (request !== requests.current) return;
      flushSync(() =>
        setList({
          payments: [...shown.payments, ...more.payments],
          next: more.next,
        }),
      );
      // The button may be gone now, so go on from the first new payment
      rows.current?.children[listed(shown).length]
        ?.querySelector("summary")
        ?.focus({ preventScroll: true });
    } catch (e) {
      if (request !== requests.current) return;
      failed(e, "We couldn't load more payments.");
    } finally {
      if (request === requests.current) setLoadingMore(false);
    }
  }

  function listed({ payments }: PaymentPage) {
    return payments.filter(({ id }) => id !== openedId);
  }

  // Someone can leave a shop while this page is open
  const shop =
    shops.find(({ merchant_id }) => merchant_id === filter.shop) ?? shops[0];
  const unfiltered = !filter.period && !filter.status;

  return (
    <section className="flex flex-col gap-5">
      <h1 className="text-3xl font-extrabold tracking-tight">Payments</h1>
      {opened}
      {shops.length > 1 && (
        <Choices
          label="Business"
          options={Object.fromEntries(
            shops.map((shop) => [shop.merchant_id, shop.business_name]),
          )}
          chosen={filter.shop}
          onChoose={(shop) => choose({ shop })}
        />
      )}
      <Choices
        label="Period"
        options={{ all: "All time", ...PERIODS }}
        chosen={filter.period ?? "all"}
        onChoose={(period) =>
          choose({ period: period === "all" ? undefined : period })
        }
      />
      <Choices
        label="Status"
        options={{ all: "All", ...STATUSES }}
        chosen={filter.status ?? "all"}
        onChoose={(status) =>
          choose({ status: status === "all" ? undefined : status })
        }
      />

      {!list && !error && <p role="status">Loading your payments…</p>}
      {list && !list.payments.length && (
        <p role="status" className="text-muted-foreground">
          {unfiltered
            ? "No payments yet. The first one appears here by itself."
            : "No payments match these choices."}
        </p>
      )}
      {list && listed(list).length > 0 && (
        <ul ref={rows} className="divide-y border-y">
          {listed(list).map((payment) => (
            <PaymentRow key={payment.id} payment={payment} shop={shop} />
          ))}
        </ul>
      )}

      {error && (
        <div role="alert" className="flex flex-wrap items-center gap-3">
          <p className="text-destructive">{error}</p>
          <Button
            variant="outline"
            className="h-11 px-4"
            onClick={() => check(filter, list)}
          >
            Try again
          </Button>
        </div>
      )}
      {list?.next && (
        <Button
          variant="outline"
          className="h-11 self-start px-4"
          disabled={loadingMore}
          onClick={() => loadMore(list)}
        >
          {loadingMore ? "Loading…" : "Show more"}
        </Button>
      )}
    </section>
  );
}
