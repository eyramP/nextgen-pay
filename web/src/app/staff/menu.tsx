"use client";

import { History, ListTodo, Scale, Store, Users } from "lucide-react";

import { NavMenu } from "@/components/nav-menu";
import type { Me } from "@/lib/session";
import { canSeeMoney } from "@/lib/staff";

const PAGES = [
  { href: "/staff", name: "To do", Icon: ListTodo },
  { href: "/staff/shops", name: "Shops", Icon: Store },
];
const MONEY_PAGES = [{ href: "/staff/money", name: "Money", Icon: Scale }];
const ADMIN_PAGES = [
  { href: "/staff/people", name: "Our staff", Icon: Users },
  { href: "/staff/activity", name: "Activity", Icon: History },
];

/** Without a role while we don't know it yet */
export function StaffMenu({ role = null }: { role?: Me["staff_role"] }) {
  return (
    <NavMenu
      pages={[
        ...PAGES,
        ...(canSeeMoney(role) ? MONEY_PAGES : []),
        ...(role === "admin" ? ADMIN_PAGES : []),
      ]}
    />
  );
}
