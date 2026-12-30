import { cn } from "cn";

import { DetailRows } from "@/app/dashboard/row";
import { buttonVariants } from "@/components/ui/button";
import type { ShopPapers as Papers } from "@/lib/staff";
import { dateAndTime } from "@/lib/time";

const STATUS: Record<Papers["status"], string> = {
  waiting: "Being checked",
  approved: "Approved",
  refused: "Refused",
};

const FILES: Record<string, string> = {
  "image/jpeg": "a photo",
  "image/png": "a picture",
  "application/pdf": "a PDF",
};

const UNREADABLE = "Can't be read with the ENCRYPTION_KEY in the settings";

/** Everyone sees how far the check is. Only those who check see what was sent */
export function ShopPapers({ papers }: { papers: Papers | null }) {
  return (
    <section
      id="papers"
      aria-labelledby="papers-title"
      className="flex flex-col items-start gap-3"
    >
      <h2 id="papers-title" className="text-xl font-bold">
        Business papers
      </h2>
      {papers ? (
        <p>
          {STATUS[papers.status]}. Sent on{" "}
          <time dateTime={papers.sent_at}>{dateAndTime(papers.sent_at)}</time>.
        </p>
      ) : (
        <p>None were sent.</p>
      )}
      {papers?.details && (
        <>
          <DetailRows
            className="mx-0 mb-0 self-stretch"
            rows={[
              [
                "Registration number",
                papers.details.registration_number ?? UNREADABLE,
              ],
              ["TIN", papers.details.tin ?? UNREADABLE],
            ]}
          />
          <a
            href={`/staff/papers/${papers.details.id}`}
            target="_blank"
            rel="noreferrer"
            className={cn(buttonVariants({ variant: "outline" }), "h-11 px-4")}
          >
            Open the certificate, {FILES[papers.details.file_kind]}
            <span className="sr-only"> (in a new tab)</span>
          </a>
          <p className="text-sm text-muted-foreground">
            Opening it is saved in the log. Please don&apos;t keep a copy.
          </p>
        </>
      )}
    </section>
  );
}
