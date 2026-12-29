"use client";

import { Copy, Printer, Share2 } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { useState } from "react";

import { SimulatedBanner } from "@/components/simulated-banner";
import { Button } from "@/components/ui/button";
import { copyText } from "@/lib/copy-text";
import { useInBrowser } from "@/lib/use-in-browser";

const THIS_COMPUTER = /^(localhost|127\.0\.0\.1|\[::1\])$/;

/** One shop's code and link. Each prints on its own sheet. */
export function ShopCode({
  code,
  name,
  siteUrl,
}: {
  code: string;
  name: string;
  /** Where customers reach us, when that isn't the address the owner opened */
  siteUrl?: string;
}) {
  const inBrowser = useInBrowser();
  const [message, setMessage] = useState("");

  const site = siteUrl ?? (inBrowser ? window.location.origin : "");
  const link = site && new URL(`/pay/${code}`, site).href;
  const onlyHere = link && THIS_COMPUTER.test(new URL(link).hostname);
  const canShare = inBrowser && "share" in navigator;

  async function copy() {
    setMessage("");
    setMessage(
      (await copyText(link))
        ? "Link copied."
        : "We couldn't copy it. Press and hold the link to copy it yourself.",
    );
  }

  async function share() {
    setMessage("");
    try {
      await navigator.share({ title: `Pay ${name}`, url: link });
    } catch (e) {
      // They closed the share menu
      if (e instanceof DOMException && e.name === "AbortError") return;
      await copy();
    }
  }

  return (
    <section className="flex max-w-sm flex-col gap-4 py-6 print:max-w-none print:break-inside-avoid print:items-center print:py-0 print:text-center print:not-last:break-after-page">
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
      {/* Always dark on white, or many phones can't read it */}
      <div className="aspect-square w-full rounded-lg border bg-white text-teal-900 print:w-[14cm] print:border-0">
        {link && (
          <QRCodeSVG
            value={link}
            title={`QR code to pay ${name}`}
            level="M"
            marginSize={4}
            fgColor="currentColor"
            bgColor="transparent"
            className="size-full"
          />
        )}
      </div>
      {/* In a new tab, so the code stays on this one */}
      <a
        href={link || undefined}
        target="_blank"
        className="flex min-h-11 items-center font-medium wrap-anywhere underline underline-offset-4 print:text-xl print:no-underline"
      >
        {link}
        <span className="sr-only"> (opens in a new tab)</span>
      </a>
      {onlyHere && (
        <p className="text-sm">
          Phones can&apos;t open this code yet, because the app is only open on
          this computer. Run make phone to open it.
        </p>
      )}
      {/* Above the buttons, or the menu can cover it on a phone */}
      <p role="status" className="min-h-6 text-sm print:hidden">
        {message}
      </p>
      <div className="flex flex-wrap gap-3 print:hidden">
        {canShare && (
          <Button className="h-11 gap-2 px-4" onClick={share}>
            <Share2 aria-hidden="true" />
            Share link
          </Button>
        )}
        <Button
          variant={canShare ? "outline" : "default"}
          className="h-11 gap-2 px-4"
          onClick={copy}
        >
          <Copy aria-hidden="true" />
          Copy link
        </Button>
        <Button
          variant="outline"
          className="h-11 gap-2 px-4"
          onClick={() => window.print()}
        >
          <Printer aria-hidden="true" />
          Print
        </Button>
      </div>
    </section>
  );
}
