"use client";

import { cedis } from "@/lib/money";
import {
  MONEY_CHECKS_PATH,
  providerName,
  type MoneyCheck,
  type MoneyChecks,
} from "@/lib/staff";
import { dateAndTime } from "@/lib/time";

import { PagedList } from "../shops/[id]/paged-list";

const HEADS = ["Checked", "Provider", "It holds", "Our ledger", "Result"];
const COLUMNS = "lg:grid lg:grid-cols-[12rem_1fr_1fr_1fr_1.4fr] lg:gap-x-6";

export function Checks({ first }: { first: MoneyChecks }) {
  return (
    <PagedList<MoneyChecks, MoneyCheck>
      path={MONEY_CHECKS_PATH}
      first={first}
      itemsOf={(page) => page.checks}
      heads={HEADS}
      columns={COLUMNS}
      empty="Nothing was checked yet."
    >
      {(check) => (
        <>
          <time
            dateTime={check.checked_at}
            className="block text-sm text-muted-foreground lg:text-base"
          >
            {dateAndTime(check.checked_at)}
          </time>
          <span className="block wrap-anywhere">{providerName(check)}</span>
          <span className="block">
            <span className="lg:hidden">Holds </span>
            {cedis(check.held)}
          </span>
          <span className="block">
            <span className="lg:hidden">Our ledger says </span>
            {cedis(check.recorded)}
          </span>
          {check.difference ? (
            <span className="block font-bold text-destructive">
              {cedis(Math.abs(check.difference))}{" "}
              {check.difference > 0 ? "too much" : "missing"}
            </span>
          ) : (
            <span className="block">Adds up</span>
          )}
        </>
      )}
    </PagedList>
  );
}
