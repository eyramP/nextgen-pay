"use client";

import { History, ListTodo, Store, Users } from "lucide-react";

import { NavMenu } from "@/components/nav-menu";

const PAGES = [
  { href: "/staff", name: "To do", Icon: ListTodo },
  { href: "/staff/shops", name: "Shops", Icon: Store },
];
const ADMIN_PAGES = [
  { href: "/staff/people", name: "Our staff", Icon: Users },
  { href: "/staff/activity", name: "Activity", Icon: History },
];

export function StaffMenu({ admin = false }: { admin?: boolean }) {
  return <NavMenu pages={admin ? [...PAGES, ...ADMIN_PAGES] : PAGES} />;
}
