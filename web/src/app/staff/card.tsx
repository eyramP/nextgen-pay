import { cn } from "cn";
import type { ReactNode } from "react";

/** What the bell can open. It gets the focus then */
export const OPENED = "scroll-mt-5 outline-none focus:ring-3 focus:ring-ring";

/** Something on the To do page. The bell opens it by its id */
export const Card = ({ id, children }: { id: string; children: ReactNode }) => (
  <li
    id={id}
    className={cn(
      "flex flex-col gap-4 rounded-lg bg-card p-5 text-card-foreground",
      OPENED,
    )}
  >
    {children}
  </li>
);
