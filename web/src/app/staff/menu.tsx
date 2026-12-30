"use client";

import { ListTodo } from "lucide-react";

import { NavMenu } from "@/components/nav-menu";

const PAGES = [{ href: "/staff", name: "To do", Icon: ListTodo }];

export function StaffMenu() {
  return <NavMenu pages={PAGES} />;
}
