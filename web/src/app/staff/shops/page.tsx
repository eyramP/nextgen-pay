import type { Metadata } from "next";
import { Suspense } from "react";

import { getStaff } from "@/lib/session";

import { ShopSearch } from "./shop-search";

export const metadata: Metadata = { title: "Shops" };

export default function ShopsPage() {
  return (
    <div className="flex flex-col gap-5">
      <h1 className="text-3xl font-extrabold tracking-tight">Shops</h1>
      <Suspense fallback={<p role="status">Loading…</p>}>
        <Search />
      </Suspense>
    </div>
  );
}

async function Search() {
  await getStaff();
  return <ShopSearch />;
}
