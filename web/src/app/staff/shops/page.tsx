import { cn } from "cn";
import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { buttonVariants } from "@/components/ui/button";
import { getStaff, signedInGet } from "@/lib/session";
import { SHOW, shopsPath, type ListedShops, type Show } from "@/lib/staff";

import { ShopList } from "./shop-list";
import { ShopSearch } from "./shop-search";

export const metadata: Metadata = { title: "Shops" };

type Props = PageProps<"/staff/shops">;

/** All of them, or those of ?show=… */
export default function ShopsPage({ searchParams }: Props) {
  return (
    <div className="flex flex-col gap-5">
      <h1 className="text-3xl font-extrabold tracking-tight">Shops</h1>
      <Suspense fallback={<p role="status">Loading…</p>}>
        <Shops searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

const isShow = (asked: unknown): asked is Show =>
  typeof asked === "string" && Object.hasOwn(SHOW, asked);

async function Shops({ searchParams }: Pick<Props, "searchParams">) {
  const [{ show: asked }] = await Promise.all([searchParams, getStaff()]);
  const show = isShow(asked) ? asked : "all";
  return (
    <ShopSearch>
      <div className="flex flex-col gap-5">
        <nav aria-label="Which shops" className="flex flex-wrap gap-2">
          {Object.entries(SHOW).map(([key, name]) => (
            <Link
              key={key}
              href={shopsPath(key as Show)}
              aria-current={key === show ? "page" : undefined}
              className={cn(
                buttonVariants({
                  variant: key === show ? "default" : "outline",
                }),
                "h-11 px-4",
              )}
            >
              {name}
            </Link>
          ))}
        </nav>
        <Suspense key={show} fallback={<p role="status">Loading the shops…</p>}>
          <List show={show} />
        </Suspense>
      </div>
    </ShopSearch>
  );
}

async function List({ show }: { show: Show }) {
  const first = await signedInGet<ListedShops>(shopsPath(show));
  return (
    <div className="flex flex-col gap-3">
      <ShopList show={show} first={first} />
    </div>
  );
}
