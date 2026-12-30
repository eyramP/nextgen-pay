import { cn } from "cn";
import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { TextLink } from "@/components/auth-form";
import { buttonVariants } from "@/components/ui/button";
import { signedInGet } from "@/lib/session";
import {
  canSeeMoney,
  HOLIDAYS_PATH,
  holidaysOf,
  type YearOfHolidays,
} from "@/lib/staff";

import { RolePage } from "../role-page";
import { Holidays } from "./holidays";

export const metadata: Metadata = { title: "Holidays" };

type Props = PageProps<"/staff/holidays">;

/** Of ?year=…, or of the year to confirm */
export default function HolidaysPage({ searchParams }: Props) {
  return (
    <div className="flex flex-col gap-4">
      <div>
        <TextLink href="/staff/money">Back to Money</TextLink>
      </div>
      <RolePage title="Holidays" allows={canSeeMoney}>
        <Suspense fallback={<p role="status">Loading…</p>}>
          <Year searchParams={searchParams} />
        </Suspense>
      </RolePage>
    </div>
  );
}

async function Year({ searchParams }: Pick<Props, "searchParams">) {
  const { year: asked } = await searchParams;
  const found = await signedInGet<YearOfHolidays>(
    typeof asked === "string" && /^2\d{3}$/.test(asked)
      ? holidaysOf(asked)
      : HOLIDAYS_PATH,
  );
  return (
    <div className="flex flex-col gap-6">
      <nav aria-label="Year" className="flex flex-wrap gap-2">
        {found.years.map((year) => (
          <Link
            key={year}
            href={holidaysOf(year)}
            aria-current={year === found.year ? "page" : undefined}
            className={cn(
              buttonVariants({
                variant: year === found.year ? "default" : "outline",
              }),
              "h-11 px-4",
            )}
          >
            {year}
          </Link>
        ))}
      </nav>
      <Holidays key={found.year} found={found} />
    </div>
  );
}
