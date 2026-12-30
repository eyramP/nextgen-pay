import type { ShopPause } from "@/lib/payments";
import { shortDateAndTime } from "@/lib/time";

import { Message } from "./message";

/** On Home: what our staff stopped, and who to ask about it */
export function PauseMessage({
  pause: { level, reason, at, support_email },
  isOwner,
}: {
  pause: ShopPause;
  isOwner: boolean;
}) {
  const everything = level === "all";
  return (
    <Message
      title={everything ? "Your shop is paused" : "Your payouts are paused"}
      text={
        (everything
          ? "You can't take new payments for now, and payouts wait."
          : "Customers can still pay you.") +
        " Your money stays in your balance until the shop can continue. Refunds still work."
      }
      details={
        <>
          {reason && (
            <p className="mt-2 whitespace-pre-line wrap-anywhere">
              <strong>Why:</strong> {reason}
            </p>
          )}
          <p className="mt-2 text-sm text-muted-foreground">
            Since <time dateTime={at}>{shortDateAndTime(at)}</time>
          </p>
          {isOwner ? (
            <p>
              Questions? Write to{" "}
              <a
                href={`mailto:${support_email}`}
                className="inline-flex min-h-11 items-center font-medium underline underline-offset-4 wrap-anywhere"
              >
                {support_email}
              </a>
            </p>
          ) : (
            <p>The owner of the business can ask us about it.</p>
          )}
        </>
      }
    />
  );
}
