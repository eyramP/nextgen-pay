import Link from "next/link";

import { buttonVariants } from "@/components/ui/button";
import { SITE_NAME } from "@/lib/config";

export default function Home() {
  return (
    <main className="mx-auto flex w-full max-w-2xl flex-1 flex-col justify-center gap-6 px-5 py-16">
      <p className="font-medium">{SITE_NAME}</p>
      <h1 className="text-4xl font-semibold tracking-tight text-balance sm:text-5xl">
        Get paid in minutes, with or without a website.
      </h1>
      <p className="text-lg text-muted-foreground">
        Mobile money, cards, QR codes and USSD for shops and sellers in Ghana.
      </p>
      <div className="flex flex-wrap gap-3">
        <Link
          href="/signup"
          className={buttonVariants({ className: "h-11 px-5" })}
        >
          Create an account
        </Link>
        <Link
          href="/login"
          className={buttonVariants({
            variant: "outline",
            className: "h-11 px-5",
          })}
        >
          Sign in
        </Link>
      </div>
    </main>
  );
}
