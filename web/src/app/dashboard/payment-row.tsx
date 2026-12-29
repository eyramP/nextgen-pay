import { cn } from "cn";

import { NETWORKS } from "@/lib/checkout";
import { cedis } from "@/lib/money";
import type { Payment } from "@/lib/payments";
import { shortDateAndTime } from "@/lib/time";

const STATUS = { paid: "Paid", pending: "Waiting", failed: "Not paid" };

export function PaymentRow({
  payment,
  justPaid,
}: {
  payment: Payment;
  justPaid: boolean;
}) {
  const { status } = payment;
  return (
    <li
      className={cn(
        "flex items-center justify-between gap-4 px-2 py-3",
        justPaid && "animate-just-paid",
      )}
    >
      <div className="min-w-0">
        <p className="font-medium wrap-anywhere">
          {payment.description || payment.customer_phone}
        </p>
        <p className="text-sm text-muted-foreground">
          {shortDateAndTime(payment.completed_at ?? payment.created_at)} ·{" "}
          {NETWORKS[payment.channel]}
          {payment.description && (
            <>
              {" "}
              · <span className="whitespace-nowrap">{payment.customer_phone}</span>
            </>
          )}
        </p>
      </div>
      <div className="shrink-0 text-right">
        <p
          className={cn(
            "font-bold",
            status !== "paid" && "font-medium text-muted-foreground",
          )}
        >
          {cedis(payment.amount)}
        </p>
        <p
          className={cn(
            "text-sm",
            status === "failed" ? "text-destructive" : "text-muted-foreground",
          )}
        >
          {STATUS[status]}
        </p>
      </div>
    </li>
  );
}
