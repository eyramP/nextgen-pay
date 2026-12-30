import { cn } from "cn";
import Link from "next/link";

import { TextLink } from "@/components/auth-form";
import { buttonVariants } from "@/components/ui/button";
import type { Business } from "@/lib/papers";
import { shortDateAndTime } from "@/lib/time";

import { Message } from "./message";

const PAGE = "/dashboard/papers";

/** On the owner's Home: that a business still has to show its papers, or that we are
 * checking them */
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
  if (papers || kind !== "business") return null;
  return (
    <Message
      title="Show us your business is registered"
      text="Send your papers, and take larger payments once we've checked them."
    >
      <Link
        href={PAGE}
        className={cn(buttonVariants({ variant: "outline" }), "h-11 px-5")}
      >
        Send your papers
      </Link>
    </Message>
  );
}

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
