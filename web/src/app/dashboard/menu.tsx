"use client";

import { House, Landmark, QrCode, ReceiptText } from "lucide-react";

import { NavMenu } from "@/components/nav-menu";

const PAGES = [
  { href: "/dashboard", name: "Home", Icon: House },
  { href: "/dashboard/payments", name: "Payments", Icon: ReceiptText },
  { href: "/dashboard/get-paid", name: "Get paid", Icon: QrCode },
  { href: "/dashboard/payouts", name: "Payouts", Icon: Landmark },
];

export function Menu({ payouts = false }: { payouts?: boolean }) {
  return (
    <NavMenu
      pages={PAGES.filter(({ name }) => payouts || name !== "Payouts")}
    />
  );
}
