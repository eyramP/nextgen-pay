import type { ReactNode } from "react";

import { cedis } from "@/lib/money";
import { WHY_FAILED, type NextPayout } from "@/lib/payouts";
import { weekdayAndDate } from "@/lib/time";

/** A message about payouts, with what someone can do about it */
export function PayoutMessage({
  title,
  text,
  children,
}: {
  title: string;
  text: string;
  children?: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-input p-5">
      <div className="min-w-0">
        <h2 className="text-xl font-bold wrap-anywhere">{title}</h2>
        <p>{text}</p>
      </div>
      {children}
    </div>
  );
}

/** What went wrong with payouts, if anything, and what waits */
export function PayoutProblems({
  payout: { account, failed, waiting, day },
  isOwner,
  children,
}: {
  payout: NextPayout;
  isOwner: boolean;
  /** What to do when payouts have stopped */
  children?: ReactNode;
}) {
  return (
    <>
      {account === "stopped" && (
        <PayoutMessage
          title="Payouts have stopped"
          text={
            "Your payout account couldn't receive the money, so it's back in your balance. " +
            (isOwner
              ? "Ask your bank or mobile money network what is wrong, or change the account under Payouts."
              : "Only the owner of the business can start payouts again.")
          }
        >
          {children}
        </PayoutMessage>
      )}
      {failed && account === "ready" && (
        <PayoutMessage
          title={`Your payout of ${cedis(failed.amount)} failed`}
          text={`${WHY_FAILED[failed.reason]} The money is back in your balance. We try again on ${weekdayAndDate(day)}.`}
        />
      )}
      {waiting > 0 && (
        <PayoutMessage
          title={`${cedis(waiting)} is waiting for a check`}
          text="We check large payouts before we send them. You don't have to do anything."
        />
      )}
    </>
  );
}
