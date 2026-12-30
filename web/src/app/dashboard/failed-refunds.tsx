import { cn } from "cn";
import Link from "next/link";

import { buttonVariants } from "@/components/ui/button";
import { paidFrom } from "@/lib/checkout";
import { cedis } from "@/lib/money";
import { WHY_REFUND_FAILED, type FailedRefund } from "@/lib/refunds";

import { Message } from "./message";

/** What one failed refund was for, and why it failed */
const about = (refund: FailedRefund) =>
  `For the ${cedis(refund.payment_amount)} payment from ${paidFrom(refund)}. ${WHY_REFUND_FAILED[refund.failure_reason]}`;

/** On Home, for those who can refund: one message, however many failed */
export function FailedRefunds({ refunds }: { refunds: FailedRefund[] }) {
  if (!refunds.length) return null;
  const [first] = refunds;
  const one = refunds.length === 1;
  return (
    <Message
      title={
        one
          ? `Your refund of ${cedis(first.amount)} failed`
          : "Some refunds failed"
      }
      text={`${one ? `${about(first)} ` : ""}The money is back in your balance. You can try again from the payment's details.`}
      details={
        !one && (
          <ul className="mt-2 list-disc pl-5">
            {refunds.map((refund) => (
              <li key={refund.id}>
                <strong>{cedis(refund.amount)}</strong> {about(refund)}
              </li>
            ))}
          </ul>
        )
      }
    >
      <Link
        href="/dashboard/payments"
        className={cn(buttonVariants({ variant: "outline" }), "h-11 px-4")}
      >
        Go to payments
      </Link>
    </Message>
  );
}
