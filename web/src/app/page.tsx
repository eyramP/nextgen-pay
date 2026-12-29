import { cn } from "cn";
import Link from "next/link";

import { buttonVariants } from "@/components/ui/button";
import { SITE_NAME } from "@/lib/config";

export default function Home() {
  return (
    <>
      <header className="mx-auto w-full max-w-5xl px-5 py-6 font-heading text-lg font-extrabold">
        {SITE_NAME}
      </header>
      <main className="mx-auto flex w-full max-w-5xl flex-1 flex-col justify-center gap-6 px-5 py-8">
        <h1 className="max-w-3xl text-5xl font-extrabold tracking-tight text-balance sm:text-7xl">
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
      </main>
    </>
  );
}
