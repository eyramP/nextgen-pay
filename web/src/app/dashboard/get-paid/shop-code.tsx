"use client";

import { Printer } from "lucide-react";

import { SimulatedBanner } from "@/components/simulated-banner";
import { Button } from "@/components/ui/button";

import { LinkCode } from "./link-code";

/** One shop's permanent code and link. Each prints on its own sheet. */
export function ShopCode({
  code,
  name,
  siteUrl,
}: {
  code: string;
  name: string;
  siteUrl?: string;
}) {
  return (
    <section className="flex w-full max-w-sm flex-col gap-4 print:max-w-none print:items-center print:text-center">
      <div className="hidden print:block">
        <SimulatedBanner />
      </div>
      <div>
        <h2 className="text-2xl font-extrabold tracking-tight wrap-anywhere print:text-5xl">
          {name}
        </h2>
        <p className="text-muted-foreground print:mt-2 print:text-2xl">
          Scan with your phone&apos;s camera to pay
        </p>
      </div>
      <LinkCode path={`/pay/${code}`} title={`Pay ${name}`} siteUrl={siteUrl}>
        <Button
          variant="outline"
          className="h-11 gap-2 px-4"
          onClick={() => window.print()}
        >
          <Printer aria-hidden="true" />
          Print
        </Button>
      </LinkCode>
    </section>
  );
}
