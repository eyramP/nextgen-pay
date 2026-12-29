import { cn } from "cn";
import Link from "next/link";

import { buttonVariants } from "@/components/ui/button";
import { SusuPattern } from "@/components/susu-card";
import { SITE_NAME } from "@/lib/config";

export default function Home() {
  return (
    <>
      <header className="mx-auto w-full max-w-5xl px-5 py-6 font-heading text-lg font-extrabold">
        {SITE_NAME}
      </header>
      <main className="mx-auto grid w-full max-w-5xl flex-1 content-center items-center gap-10 px-5 py-8 lg:grid-cols-2">
        <div className="flex flex-col gap-6">
          <h1 className="text-5xl font-extrabold tracking-tight text-balance sm:text-6xl">
            Get paid in minutes, with or without a website.
          </h1>
          <p className="max-w-xl text-lg text-muted-foreground">
            Mobile money, cards, QR codes and USSD for shops and sellers in Ghana.
          </p>
          <div className="flex flex-wrap gap-3">
            <Link
              href="/signup"
              className={cn(buttonVariants(), "h-11 px-5")}
            >
              Create an account
            </Link>
            <Link
              href="/login"
              className={cn(buttonVariants({ variant: "outline" }), "h-11 px-5")}
            >
              Sign in
            </Link>
          </div>
        </div>
        <SusuPattern
          levels="0112230112233011203321122330"
          className="auto-rows-[2.75rem] rounded-md bg-card p-4 sm:auto-rows-[3.75rem] sm:p-6"
        />
      </main>
    </>
  );
}
