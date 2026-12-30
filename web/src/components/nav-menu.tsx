"use client";

import type { LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Suspense } from "react";

export type NavPage = { href: string; name: string; Icon: LucideIcon };

/** At the top on a computer, along the bottom on a phone */
export function NavMenu({ pages }: { pages: readonly NavPage[] }) {
  return (
    // The address of a page like /staff/shops/[id] is only known when someone opens it
    <Suspense fallback={<Links pages={pages} />}>
      <LinksHere pages={pages} />
    </Suspense>
  );
}

function LinksHere({ pages }: { pages: readonly NavPage[] }) {
  return <Links pages={pages} path={usePathname()} />;
}

function Links({ pages, path }: { pages: readonly NavPage[]; path?: string }) {
  return (
    <nav
      aria-label="Main"
      className="fixed inset-x-0 bottom-0 z-10 flex justify-around border-t bg-background pb-[env(safe-area-inset-bottom)] sm:static sm:mr-auto sm:justify-start sm:gap-4 sm:border-0 sm:pb-0"
    >
      {pages.map(({ href, name, Icon }) => (
        <Link
          key={href}
          href={href}
          aria-current={path === href ? "page" : undefined}
          className="flex min-h-14 min-w-16 flex-col items-center justify-center gap-0.5 text-sm font-medium text-muted-foreground aria-[current=page]:font-bold aria-[current=page]:text-foreground sm:min-h-11 sm:flex-row sm:gap-2"
        >
          <Icon aria-hidden="true" className="size-5" />
          {name}
        </Link>
      ))}
    </nav>
  );
}
