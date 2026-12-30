import { Suspense, type ReactNode } from "react";

import { getStaff } from "@/lib/session";

/** A page for admins. The API checks this too */
export function AdminPage({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-5">
      <h1 className="text-3xl font-extrabold tracking-tight">{title}</h1>
      <Suspense fallback={<p role="status">Loading…</p>}>
        <OnlyAdmins>{children}</OnlyAdmins>
      </Suspense>
    </div>
  );
}

async function OnlyAdmins({ children }: { children: ReactNode }) {
  if ((await getStaff()).staff_role === "admin") return children;
  return <p>Your role doesn&apos;t allow this. Please ask an admin.</p>;
}
