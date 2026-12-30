"use client";

import { cn } from "cn";
import { useRef, useState } from "react";
import { flushSync } from "react-dom";

import { AuthForm, Field } from "@/components/auth-form";
import { Button } from "@/components/ui/button";
import { ApiError, get, getSignedIn, postSignedIn } from "@/lib/api";
import { typedAmount } from "@/lib/checkout";
import { cedis } from "@/lib/money";
import {
  REQUESTS_AT_FIRST,
  requestsPath,
  type AmountRequest,
  type PublicRequest,
  type RequestList,
} from "@/lib/requests";
import type { Me } from "@/lib/session";
import { shortDateAndTime } from "@/lib/time";
import { usePolling } from "@/lib/use-polling";

import { LinkCode } from "./link-code";

const CHECK_EVERY_MS = 4000;
const MOST = 100; // that the API sends

const STATUS = {
  waiting: "Waiting",
  paid: "Paid",
  expired: "Expired",
  cancelled: "Cancelled",
};

/** Ask for an exact amount, and see what became of the latest requests */
export function Requests({
  shop,
  first,
  siteUrl,
}: {
  shop: Me["merchants"][number];
  first: RequestList;
  siteUrl?: string;
}) {
  const [{ requests, more }, setList] = useState(first);
  const [limit, setLimit] = useState(REQUESTS_AT_FIRST);
  // Kept apart from the list, because newer requests can push it off
  const [opened, setOpened] = useState<AmountRequest>();
  // A new form after each request, so it starts empty
  const [made, setMade] = useState(0);
  const [error, setError] = useState("");
  const [cancelling, setCancelling] = useState(false);
  const [notCancelled, setNotCancelled] = useState("");
  const heading = useRef<HTMLHeadingElement>(null);
  // Replies to anything older than the latest change are out of date
  const changes = useRef(0);

  const open = requests.find(({ id }) => id === opened?.id) ?? opened;

  async function load(limit: number) {
    const change = changes.current;
    try {
      const list = await getSignedIn<RequestList>(
        requestsPath(shop.merchant_id, limit),
      );
      let latest = list.requests.find(({ id }) => id === opened?.id);
      if (opened && !latest) {
        const { status } = await get<PublicRequest>(`/requests/${opened.code}`);
        latest = { ...opened, status };
      }
      if (change !== changes.current) return;
      setList(list);
      setOpened(latest);
      setError("");
    } catch {
      if (change !== changes.current) return;
      setError("We can't check your requests right now. Still trying…");
    }
  }

  usePolling(() => load(limit), CHECK_EVERY_MS);

  function show(request: AmountRequest) {
    changes.current++;
    flushSync(() => {
      setOpened(request);
      setNotCancelled("");
    });
    // The code is above the list, often out of sight on a phone
    heading.current?.focus({ preventScroll: true });
    heading.current?.scrollIntoView();
  }

  async function create(fields: Record<string, string>) {
    const request = await postSignedIn<AmountRequest>(
      `/merchants/${shop.merchant_id}/requests`,
      { amount: typedAmount(fields.amount), note: fields.note },
    );
    setList((list) => ({ ...list, requests: [request, ...list.requests] }));
    setMade((n) => n + 1);
    show(request);
  }

  async function cancel(id: string) {
    setCancelling(true);
    setNotCancelled("");
    try {
      const request = await postSignedIn<AmountRequest>(
        `/merchants/${shop.merchant_id}/requests/${id}/cancel`,
      );
      changes.current++;
      setOpened(request);
      setList((list) => ({
        ...list,
        requests: list.requests.map((r) => (r.id === id ? request : r)),
      }));
    } catch (e) {
      if (!(e instanceof ApiError)) throw e;
      setNotCancelled(e.message);
    } finally {
      setCancelling(false);
    }
  }

  function showMore() {
    changes.current++;
    const next = Math.min(limit + 20, MOST);
    setLimit(next);
    void load(next);
  }

  return (
    <section className="flex w-full max-w-sm flex-col gap-6 print:hidden">
      <div>
        <h2 className="text-2xl font-extrabold tracking-tight">
          Ask for an exact amount
        </h2>
        <p className="text-muted-foreground">
          The customer can&apos;t change it. It works once, for 24 hours.
        </p>
      </div>
      <AuthForm key={made} submit="Make a code" onSend={create}>
        <Field
          label="Amount in cedis (GHS)"
          name="amount"
          inputMode="decimal"
          autoComplete="off"
          placeholder="0.00"
        />
        <Field
          label="What is it for? (optional)"
          name="note"
          required={false}
          autoComplete="off"
          maxLength={140}
          hint="The customer sees this."
        />
      </AuthForm>

      {open && (
        <div className="flex flex-col gap-4 rounded-lg bg-card p-5 text-card-foreground">
          <div>
            <h3
              ref={heading}
              tabIndex={-1}
              className="scroll-mt-5 text-3xl font-extrabold tracking-tight wrap-anywhere outline-none"
            >
              {cedis(open.amount)}
            </h3>
            {open.note && <p className="wrap-anywhere">{open.note}</p>}
            <p role="status" className="font-medium">
              {open.status === "waiting"
                ? `Waiting. Works until ${shortDateAndTime(open.expires_at)}.`
                : `${STATUS[open.status]}.`}
            </p>
          </div>
          {open.status === "waiting" && (
            <LinkCode
              key={open.id}
              path={`/request/${open.code}`}
              title={`Pay ${cedis(open.amount)} to ${shop.business_name}`}
              siteUrl={siteUrl}
            >
              <Button
                variant="outline"
                className="h-11 px-4"
                disabled={cancelling}
                onClick={() => cancel(open.id)}
              >
                Cancel request
              </Button>
            </LinkCode>
          )}
          {notCancelled && open.status === "waiting" && (
            <p role="alert" className="text-destructive">
              {notCancelled}
            </p>
          )}
        </div>
      )}

      {error && (
        <div role="alert" className="flex flex-wrap items-center gap-3">
          <p className="text-destructive">{error}</p>
          <Button variant="outline" className="h-11 px-4" onClick={() => load(limit)}>
            Try again
          </Button>
        </div>
      )}

      {requests.length > 0 && (
        <div>
          <h3 className="mb-2 text-xl font-bold">Latest requests</h3>
          <ul className="divide-y border-y">
            {requests.map((request) => (
              <li key={request.id}>
                <button
                  type="button"
                  aria-pressed={request.id === opened?.id}
                  onClick={() => show(request)}
                  className="flex min-h-11 w-full cursor-pointer items-center justify-between gap-4 px-2 py-3 text-left outline-none focus-visible:ring-3 focus-visible:ring-ring/50 aria-pressed:bg-card"
                >
                  <span className="min-w-0">
                    <span className="block font-medium wrap-anywhere">
                      {request.note || "No note"}
                    </span>
                    <span className="block text-sm text-muted-foreground">
                      {shortDateAndTime(request.created_at)}
                    </span>
                  </span>
                  <span className="shrink-0 text-right">
                    <span className="block font-bold">{cedis(request.amount)}</span>
                    <span
                      className={cn(
                        "block text-sm text-muted-foreground",
                        request.status === "paid" && "font-bold text-foreground",
                      )}
                    >
                      {STATUS[request.status]}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {more && limit < MOST && (
            <Button variant="outline" className="mt-3 h-11 px-4" onClick={showMore}>
              Show more
            </Button>
          )}
        </div>
      )}
    </section>
  );
}
