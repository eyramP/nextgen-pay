import { cn } from "cn";
import Link from "next/link";

import { TextLink } from "@/components/auth-form";
import { buttonVariants } from "@/components/ui/button";
import type { Business } from "@/lib/papers";
import { shortDateAndTime } from "@/lib/time";

import { Message } from "./message";

const PAGE = "/dashboard/papers";

/** On the owner's Home: that a business still has to show its papers, that we are
 * checking them, or why we refused them */
export function PapersMessage({
  business: { kind, papers },
}: {
  business: Business;
}) {
  if (papers?.status === "waiting") {
    return (
      <Message
        title="We are checking your papers"
        text="You can keep taking payments."
        details={
          <p className="mt-2 text-sm text-muted-foreground">
            Sent{" "}
            <time dateTime={papers.sent_at}>
              {shortDateAndTime(papers.sent_at)}
            </time>
          </p>
        }
      />
    );
  }
  if (papers?.status === "refused") {
    return (
      <Message
        title="We couldn't approve your business"
        text="You can keep taking payments, and send your papers again."
        details={
          <p className="mt-2 whitespace-pre-line wrap-anywhere">
            Why: {papers.reason}
          </p>
        }
      >
        <SendLink>Send them again</SendLink>
      </Message>
    );
  }
  if (papers || kind !== "business") return null;
  return (
    <Message
      title="Show us your business is registered"
      text="Send your papers, and take larger payments once we've checked them."
    >
      <SendLink>Send your papers</SendLink>
    </Message>
  );
}

const SendLink = ({ children }: { children: string }) => (
  <Link
    href={PAGE}
    className={cn(buttonVariants({ variant: "outline" }), "h-11 px-5")}
  >
    {children}
  </Link>
);

/** For someone who may have registered their business since they joined */
export function RegisteredLater({
  business: { kind, papers },
}: {
  business: Business;
}) {
  if (papers || kind !== "individual") return null;
  return (
    <p>
      Is your business registered now?{" "}
      <TextLink href={PAGE}>Send your papers</TextLink>
    </p>
  );
}
