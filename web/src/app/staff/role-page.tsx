import { Suspense, type ReactNode } from "react";

import { getStaff, type Me } from "@/lib/session";

/** A page that not every role may see. The API checks this too */
export function RolePage({
  title,
  allows,
  children,
}: {
  title: string;
  allows: (role: Me["staff_role"]) => boolean;
  children: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-5">
      <h1 className="text-3xl font-extrabold tracking-tight">{title}</h1>
      <Suspense fallback={<p role="status">Loading…</p>}>
        <OnlyFor allows={allows}>{children}</OnlyFor>
      </Suspense>
    </div>
  );
}

async function OnlyFor({
  allows,
  children,
}: {
  allows: (role: Me["staff_role"]) => boolean;
  children: ReactNode;
}) {
  if (allows((await getStaff()).staff_role)) return children;
  return <p>Your role doesn&apos;t allow this. Please ask an admin.</p>;
}
