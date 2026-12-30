import { cn } from "cn";
import type { Metadata } from "next";
import Link from "next/link";

import { buttonVariants } from "@/components/ui/button";
import { signedInGet } from "@/lib/session";
import {
  canSeeMoney,
  HOLIDAYS_PATH,
  MONEY_CHECKS_PATH,
  type MoneyChecks,
} from "@/lib/staff";

import { RolePage } from "../role-page";
import { Checks } from "./checks";

export const metadata: Metadata = { title: "Money" };

export default function MoneyPage() {
  return (
    <RolePage title="Money" allows={canSeeMoney}>
      <div className="flex flex-col gap-10">
        <section aria-labelledby="holidays" className="flex flex-col gap-3">
          <h2 id="holidays" className="text-xl font-bold">
            Holidays
          </h2>
          <p>No payouts go out on public holidays and at the weekend.</p>
          <Link
            href={HOLIDAYS_PATH}
            className={cn(
              buttonVariants({ variant: "outline" }),
              "h-11 self-start px-4",
            )}
          >
            Open the holidays
          </Link>
        </section>
        <section aria-labelledby="checks" className="flex flex-col gap-3">
          <h2 id="checks" className="text-xl font-bold">
            Daily money check
          </h2>
          <p className="max-w-prose">
            Each day from 6:00 am we ask every provider how much money it holds,
            and compare that with our ledger. What is still under way is left
            out. A difference stops nothing, so someone has to find out what
            happened.
          </p>
          <AllChecks />
        </section>
      </div>
    </RolePage>
  );
}

async function AllChecks() {
  return <Checks first={await signedInGet<MoneyChecks>(MONEY_CHECKS_PATH)} />;
}
