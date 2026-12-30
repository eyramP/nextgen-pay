import type { ReactNode } from "react";

import { cedis } from "@/lib/money";
import { WHY_FAILED, type NextPayout } from "@/lib/payouts";
import { weekdayAndDate } from "@/lib/time";

import { Message } from "./message";

/** What went wrong with payouts, if anything, and what waits */
export function PayoutProblems({
  payout: { account, failed, waiting, day, paused },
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
        <Message
          title="Payouts have stopped"
          text={
            "Your payout account couldn't receive the money, so it's back in your balance. " +
            (isOwner
              ? "Ask your bank or mobile money network what is wrong, or change the account under Payouts."
              : "Only the owner of the business can start payouts again.")
          }
        >
          {children}
        </Message>
      )}
      {failed && account === "ready" && (
        <Message
          title={`Your payout of ${cedis(failed.amount)} failed`}
          text={`${WHY_FAILED[failed.reason]} The money is back in your balance. ${paused ? "It waits there while payouts are paused." : `We try again on ${weekdayAndDate(day)}.`}`}
        />
      )}
      {waiting > 0 && (
        <Message
          title={`${cedis(waiting)} is waiting for a check`}
          text="We check large payouts before we send them. You don't have to do anything."
        />
      )}
    </>
  );
}
