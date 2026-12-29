"use client";

import { House, QrCode, ReceiptText } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";

const PAGES = [
  { href: "/dashboard", name: "Home", Icon: House },
  { href: "/dashboard/payments", name: "Payments", Icon: ReceiptText },
  { href: "/dashboard/get-paid", name: "Get paid", Icon: QrCode },
] as const;

/** At the top on a computer, along the bottom on a phone */
export function Menu() {
  const path = usePathname();
  return (
    <nav
      aria-label="Main"
      className="fixed inset-x-0 bottom-0 z-10 flex justify-around border-t bg-background pb-[env(safe-area-inset-bottom)] sm:static sm:mr-auto sm:justify-start sm:gap-4 sm:border-0 sm:pb-0"
    >
      {PAGES.map(({ href, name, Icon }) => (
        <Link
          key={href}
          href={href}
          aria-current={path === href ? "page" : undefined}
          className="flex min-h-14 min-w-20 flex-col items-center justify-center gap-0.5 text-sm font-medium text-muted-foreground aria-[current=page]:font-bold aria-[current=page]:text-foreground sm:min-h-11 sm:flex-row sm:gap-2"
        >
          <Icon aria-hidden="true" className="size-5" />
          {name}
        </Link>
      ))}
    </nav>
  );
}
