import Link from "next/link";

import { SusuPattern } from "@/components/susu-card";
import { SITE_NAME } from "@/lib/config";

export default function AuthLayout({ children }: LayoutProps<"/">) {
  return (
    <>
      <SusuPattern levels="1213021" className="h-10 px-1.5 pt-1.5" />
      <div className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center gap-8 px-5 py-10">
        <Link
          href="/"
          className="flex min-h-11 items-center self-start font-heading font-extrabold"
        >
          {SITE_NAME}
        </Link>
        <main className="flex flex-col gap-6">{children}</main>
      </div>
    </>
  );
}
