"use client";

import Link from "next/link";

import {
  shopsPath,
  staffShopPath,
  type ListedShop,
  type ListedShops,
  type Show,
} from "@/lib/staff";
import { shortDate } from "@/lib/time";

import { PagedList } from "./[id]/paged-list";

const EMPTY: Record<Show, string> = {
  all: "No shops yet.",
  paused: "No shop is paused.",
  papers: "No papers are waiting.",
};

const STATUS: Record<ListedShop["paused"], string> = {
  none: "Active",
  payouts: "Payouts paused",
  all: "Paused",
};

/** Newest first. Nothing private, because looking at it isn't in the log */
export function ShopList({ show, first }: { show: Show; first: ListedShops }) {
  return (
    <PagedList<ListedShops, ListedShop>
      path={shopsPath(show)}
      first={first}
      itemsOf={(page) => page.shops}
      heads={["Shop", "Code", "Joined", "Status"]}
      columns="items-center lg:grid lg:grid-cols-[2fr_8rem_8rem_2fr] lg:gap-x-6"
      empty={EMPTY[show]}
    >
      {({ id, code, business_name, created_at, paused, papers_wait }) => (
        <>
          <Link
            href={staffShopPath(id)}
            // Loading it early would count as opening it
            prefetch={false}
            className="flex min-h-11 items-center font-medium wrap-anywhere underline underline-offset-4"
          >
            {business_name}
          </Link>
          <p>
            <span className="text-muted-foreground lg:sr-only">Code </span>
            {code}
          </p>
          <p>
            <span className="text-muted-foreground lg:sr-only">Joined </span>
            <time dateTime={created_at}>{shortDate(created_at)}</time>
          </p>
          <p className="flex flex-wrap gap-2 max-lg:mt-2">
            <span className="sr-only">Status </span>
            <Badge isProblem={paused !== "none"}>{STATUS[paused]}</Badge>
            {papers_wait && <Badge>Papers waiting</Badge>}
          </p>
        </>
      )}
    </PagedList>
  );
}

function Badge({
  isProblem = false,
  children,
}: {
  isProblem?: boolean;
  children: string;
}) {
  return (
    <span
      className={`rounded-md border px-2 py-0.5 text-sm font-medium ${isProblem ? "border-destructive text-destructive" : ""}`}
    >
      {children}
    </span>
  );
}
