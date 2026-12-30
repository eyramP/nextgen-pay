"use client";

import Link from "next/link";
import { useId, useRef, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { getSignedIn } from "@/lib/api";
import {
  activityPath,
  EVENTS,
  staffShopPath,
  whatHappened,
  type LogFilters,
  type LogPage,
  type Person,
} from "@/lib/staff";
import { dateAndTime } from "@/lib/time";

const NO_FILTERS: LogFilters = {
  person: "",
  shop: "",
  event: "",
  first_day: "",
  last_day: "",
};
const COLUMNS = "sm:grid sm:grid-cols-[11rem_1fr_1.5fr_1fr] sm:gap-x-6";

const CODE_LENGTH = 8;

/** A shop's code only counts once it is whole */
const asFar = (filters: LogFilters): LogFilters =>
  filters.shop.length === CODE_LENGTH ? filters : { ...filters, shop: "" };

/** Who did what, newest first */
export function ActivityLog({
  first,
  people,
}: {
  first: LogPage;
  people: Person[];
}) {
  const [page, setPage] = useState(first);
  const [filters, setFilters] = useState(NO_FILTERS);
  const [loading, setLoading] = useState<"new" | "older" | null>(null);
  const [failed, setFailed] = useState<"new" | "older" | null>(null);
  // Only the reply to the latest question is shown
  const asked = useRef(0);
  const rows = useRef<HTMLUListElement>(null);
  const choices = useRef<HTMLDivElement>(null);

  async function load(wanted: LogFilters, older: boolean) {
    const mine = ++asked.current;
    const kind = older ? "older" : "new";
    setLoading(kind);
    setFailed(null);
    try {
      const found = await getSignedIn<LogPage>(
        activityPath(wanted, older ? page.next : null),
      );
      if (mine !== asked.current) return;
      const from = older ? page.lines.length : 0;
      flushSync(() =>
        setPage({
          lines: older ? [...page.lines, ...found.lines] : found.lines,
          next: found.next,
        }),
      );
      if (older) {
        // The button may be gone now, so go on from the first one that was added
        (rows.current?.children[from] as HTMLElement | undefined)?.focus({
          preventScroll: true,
        });
      }
    } catch {
      if (mine === asked.current) setFailed(kind);
    } finally {
      if (mine === asked.current) setLoading(null);
    }
  }

  function change(changed: Partial<LogFilters>) {
    const wanted = { ...filters, ...changed };
    setFilters(wanted);
    void load(asFar(wanted), false);
  }

  const filtered = Object.values(filters).some(Boolean);
  return (
    <>
      <div ref={choices} className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
        <Select
          label="Person"
          value={filters.person}
          onChange={(person) => change({ person })}
        >
          <option value="">Everyone</option>
          {people.map(({ id, name, email }) => (
            <option key={id} value={id}>
              {name} ({email})
            </option>
          ))}
        </Select>
        <Select
          label="What happened"
          value={filters.event}
          onChange={(event) => change({ event })}
        >
          <option value="">Everything</option>
          {Object.entries(EVENTS).map(([event, name]) => (
            <option key={event} value={event}>
              {name}
            </option>
          ))}
        </Select>
        <ShopCode
          value={filters.shop}
          onChange={(shop) => {
            const wanted = { ...filters, shop };
            setFilters(wanted);
            // Not for every letter
            if (asFar(wanted).shop !== asFar(filters).shop) {
              void load(asFar(wanted), false);
            }
          }}
        />
        <Day
          label="From"
          value={filters.first_day}
          max={filters.last_day}
          onChange={(first_day) => change({ first_day })}
        />
        <Day
          label="Up to and including"
          value={filters.last_day}
          min={filters.first_day}
          onChange={(last_day) => change({ last_day })}
        />
      </div>
      {filtered && (
        <Button
          variant="outline"
          className="h-11 self-start px-4"
          onClick={() => {
            change(NO_FILTERS);
            // This button goes away
            choices.current?.querySelector("select")?.focus();
          }}
        >
          Show everything
        </Button>
      )}
      <p role="status" className="sr-only">
        {loading === "new" ? "Loading…" : ""}
      </p>
      {failed && (
        <div role="alert" className="flex flex-wrap items-center gap-3">
          <p className="text-destructive">
            We couldn&apos;t load the activity.
          </p>
          <Button
            variant="outline"
            className="h-11 px-4"
            onClick={() => load(asFar(filters), failed === "older")}
          >
            Try again
          </Button>
        </div>
      )}
      {failed !== "new" && (
        <div
          aria-busy={loading === "new"}
          className="flex flex-col gap-5 aria-busy:opacity-50"
        >
          {page.lines.length ? (
            <div>
              <div
                aria-hidden="true"
                className={`hidden border-b pb-2 text-sm text-muted-foreground ${COLUMNS}`}
              >
                <span>When</span>
                <span>Who</span>
                <span>What</span>
                <span>About</span>
              </div>
              <ul ref={rows} className="divide-y border-b max-sm:border-t">
                {page.lines.map(({ id, at, by, about, shop, ...line }) => (
                  <li
                    key={id}
                    tabIndex={-1}
                    className={`py-3 outline-none ${COLUMNS}`}
                  >
                    <time
                      dateTime={at}
                      className="block text-sm text-muted-foreground sm:text-base"
                    >
                      {dateAndTime(at)}
                    </time>
                    <p className="font-medium wrap-anywhere">
                      {by ?? "Command on the server"}
                    </p>
                    <p className="wrap-anywhere">{whatHappened(line)}</p>
                    {about && (
                      <p className="wrap-anywhere">
                        <span className="text-muted-foreground sm:sr-only">
                          About{" "}
                        </span>
                        {about}
                      </p>
                    )}
                    {shop && (
                      <Link
                        href={staffShopPath(shop.id)}
                        // Loading it early would count as opening it
                        prefetch={false}
                        className="flex min-h-11 items-center font-medium wrap-anywhere underline underline-offset-4 sm:-my-2.5 sm:self-start"
                      >
                        {shop.business_name}
                      </Link>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <p role="status">Nothing found.</p>
          )}
          {page.next && (
            <Button
              variant="outline"
              className="h-11 self-start px-4"
              disabled={loading !== null}
              onClick={() => load(asFar(filters), true)}
            >
              {loading === "older" ? "Loading…" : "Show older"}
            </Button>
          )}
        </div>
      )}
    </>
  );
}

function Select({
  label,
  value,
  onChange,
  children,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <Label htmlFor={id}>{label}</Label>
      <select
        id={id}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className="h-11 w-full rounded-lg border border-input bg-background px-2.5 text-base outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
      >
        {children}
      </select>
    </div>
  );
}

function ShopCode({
  value,
  onChange,
}: {
  value: string;
  onChange: (value: string) => void;
}) {
  const id = useId();
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <Label htmlFor={id}>Shop code</Label>
      <Input
        id={id}
        className="h-11"
        autoComplete="off"
        autoCapitalize="none"
        spellCheck={false}
        maxLength={CODE_LENGTH}
        aria-describedby={`${id}-hint`}
        value={value}
        onChange={(event) => onChange(event.target.value.trim().toLowerCase())}
      />
      <p id={`${id}-hint`} className="text-sm text-muted-foreground">
        All {CODE_LENGTH} letters and numbers
      </p>
    </div>
  );
}

function Day({
  label,
  onChange,
  ...props
}: {
  label: string;
  value: string;
  min?: string;
  max?: string;
  onChange: (value: string) => void;
}) {
  const id = useId();
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        type="date"
        className="h-11"
        onChange={(event) => onChange(event.target.value)}
        {...props}
      />
    </div>
  );
}
