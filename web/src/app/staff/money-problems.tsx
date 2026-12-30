import { cn } from "cn";
import Link from "next/link";

import { buttonVariants } from "@/components/ui/button";
import { cedis } from "@/lib/money";
import { holidaysOf, providerName, type MoneyProblem } from "@/lib/staff";
import { dateAndTime } from "@/lib/time";

import { OPENED } from "./card";

const CARD =
  "flex flex-wrap items-center justify-between gap-4 rounded-lg bg-card p-5 text-card-foreground";
const LINK = cn(buttonVariants({ variant: "outline" }), "h-11 px-4");

/** Where the money doesn't add up, for finance and admins */
export function MoneyProblems({ problems }: { problems: MoneyProblem[] }) {
  if (!problems.length) return null;
  return (
    <ul className="flex flex-col gap-4">
      {problems.map((problem) => (
        <Problem key={problem.provider} problem={problem} />
      ))}
    </ul>
  );
}

function Problem({ problem }: { problem: MoneyProblem }) {
  const { check, late, late_since } = problem;
  const name = providerName(problem);
  return (
    <>
      {check && (
        <li className={CARD}>
          <div className="min-w-0">
            <h2 className="font-bold wrap-anywhere">
              {name} holds {cedis(Math.abs(check.difference))}{" "}
              {check.difference > 0 ? "more" : "less"} than our ledger says
            </h2>
            <p>
              {cedis(check.held)}, not {cedis(check.recorded)}. Payouts go on.
              This stays here until a daily check adds up.
            </p>
            <p className="text-sm text-muted-foreground">
              Checked on{" "}
              <time dateTime={check.checked_at}>
                {dateAndTime(check.checked_at)}
              </time>
            </p>
          </div>
          <Link href="/staff/money" className={LINK}>
            See the daily checks
          </Link>
        </li>
      )}
      {late_since && (
        <li id={`late-${problem.provider}`} className={cn(CARD, OPENED)}>
          <div className="min-w-0">
            <h2 className="font-bold wrap-anywhere">
              {name} hasn&apos;t said how {late}{" "}
              {late === 1
                ? "payment, refund or payout"
                : "payments, refunds or payouts"}{" "}
              ended
            </h2>
            <p>
              For more than a day. We keep asking, and this goes away once we
              know.
            </p>
            <p className="text-sm text-muted-foreground">
              The oldest began on{" "}
              <time dateTime={late_since}>{dateAndTime(late_since)}</time>
            </p>
          </div>
        </li>
      )}
    </>
  );
}

export function HolidaysToConfirm({ year }: { year: number }) {
  return (
    <div className={CARD}>
      <div className="min-w-0">
        <h2 className="font-bold">Confirm the holidays of {year}</h2>
        <p>
          Compare our list with what the government announced. No payouts go out
          on these days.
        </p>
      </div>
      <Link href={holidaysOf(year)} className={LINK}>
        Open the list
      </Link>
    </div>
  );
}
