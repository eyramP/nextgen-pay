import Link from "next/link";

import { buttonVariants } from "@/components/ui/button";
import { staffShopPath, type BusinessToCheck } from "@/lib/staff";
import { dateAndTime } from "@/lib/time";

/** Businesses that sent their papers, for compliance and admins */
export function BusinessesToCheck({
  businesses,
}: {
  businesses: BusinessToCheck[];
}) {
  if (!businesses.length) return null;
  return (
    <ul className="flex flex-col gap-4">
      {businesses.map(({ shop, sent_at }) => (
        <li
          key={shop.id}
          className="flex flex-wrap items-center justify-between gap-4 rounded-lg bg-card p-5 text-card-foreground"
        >
          <div className="min-w-0">
            <h2 className="font-bold wrap-anywhere">
              Business papers of {shop.business_name}
            </h2>
            <p className="text-sm text-muted-foreground">
              Waiting since{" "}
              <time dateTime={sent_at}>{dateAndTime(sent_at)}</time>
            </p>
          </div>
          <Link
            href={staffShopPath(shop.id)}
            // Loading it early would count as opening it
            prefetch={false}
            aria-label={`Open the papers of ${shop.business_name}`}
            className={buttonVariants({ className: "h-11 px-4" })}
          >
            Open them
          </Link>
        </li>
      ))}
    </ul>
  );
}
