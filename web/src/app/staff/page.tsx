import type { Metadata } from "next";
import { Suspense } from "react";

import { getStaff } from "@/lib/session";

export const metadata: Metadata = { title: "To do" };

export default function ToDoPage() {
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-3xl font-extrabold tracking-tight">To do</h1>
      <Suspense fallback={<p role="status">Loading…</p>}>
        <ToDo />
      </Suspense>
    </div>
  );
}

async function ToDo() {
  const { first_name, staff_role } = await getStaff();
  return (
    <div className="flex flex-col gap-1">
      <p>Nothing is waiting for you, {first_name}.</p>
      <p className="text-sm text-muted-foreground">
        You work here as {staff_role}.
      </p>
    </div>
  );
}
