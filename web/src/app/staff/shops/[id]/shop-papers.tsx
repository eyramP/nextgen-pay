"use client";

import { cn } from "cn";
import { useState } from "react";

import { DetailRows } from "@/app/dashboard/row";
import { AuthForm } from "@/components/auth-form";
import { Dialog } from "@/components/dialog";
import { Button, buttonVariants } from "@/components/ui/button";
import { postSignedIn } from "@/lib/api";
import type { ShopPapers as Papers } from "@/lib/staff";
import { dateAndTime } from "@/lib/time";

import { useDone } from "../../done";
import { NewCodeField } from "../../new-code";
import { ReasonField, typedReason } from "../../reason";
import { Section } from "./lists";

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

/** Everyone sees how far the check is. Only those who check see what was sent, and
 * decide about it */
export function ShopPapers({ name, papers }: { name: string; papers: Papers }) {
  const { say, clear, line } = useDone();
  const [open, setOpen] = useState<"approve" | "refuse" | null>(null);
  const { status, sent_at, decided_at, reason, details } = papers;
  const close = () => setOpen(null);
  const show = (answer: "approve" | "refuse") => () => {
    clear();
    setOpen(answer);
  };
  const cancel = (
    <Button variant="ghost" className="h-11" onClick={close}>
      Cancel
    </Button>
  );

  return (
    <Section title="Business papers">
      {line}
      <p>
        {STATUS[status]}
        {decided_at && (
          <>
            {" "}
            on <time dateTime={decided_at}>{dateAndTime(decided_at)}</time>
          </>
        )}
        . Sent on <time dateTime={sent_at}>{dateAndTime(sent_at)}</time>.
      </p>
      {reason && (
        <p className="max-w-prose whitespace-pre-line wrap-anywhere">
          Why: {reason}
        </p>
      )}
      {details && (
        <>
          <DetailRows
            className="mx-0 mb-0"
            rows={[
              [
                "Registration number",
                details.registration_number ?? UNREADABLE,
              ],
              ["TIN", details.tin ?? UNREADABLE],
            ]}
          />
          {details.file_kind ? (
            <>
              <a
                href={`/staff/papers/${details.id}`}
                target="_blank"
                rel="noreferrer"
                className={cn(
                  buttonVariants({ variant: "outline" }),
                  "h-11 self-start px-4",
                )}
              >
                Open the certificate, {FILES[details.file_kind]}
                <span className="sr-only"> (in a new tab)</span>
              </a>
              <p className="text-sm text-muted-foreground">
                Opening it is saved in the log. Please don&apos;t keep a copy.
              </p>
            </>
          ) : (
            <p>The certificate was deleted, some time after it was refused.</p>
          )}
          {status === "waiting" && (
            <div className="flex flex-wrap gap-3">
              <Button className="h-11 px-4" onClick={show("approve")}>
                Approve this business
              </Button>
              <Button
                variant="outline"
                className="h-11 px-4"
                onClick={show("refuse")}
              >
                Refuse the papers
              </Button>
            </div>
          )}
        </>
      )}

      {open === "approve" && details && (
        <Dialog title={`Approve ${name}?`} onClose={close}>
          <AuthForm
            submit="Approve this business"
            onSend={async ({ code }) => {
              await postSignedIn(`/staff/papers/${details.id}/approve`, {
                code,
              });
              say(`${name} is approved.`, close);
            }}
          >
            <p>
              It can take larger payments at once, and we no longer hold back a
              part of new ones. No colleague has to approve it too.
            </p>
            <NewCodeField />
          </AuthForm>
          {cancel}
        </Dialog>
      )}
      {open === "refuse" && details && (
        <Dialog title={`Refuse the papers of ${name}?`} onClose={close}>
          <AuthForm
            submit="Refuse the papers"
            onSend={async (fields) => {
              await postSignedIn(`/staff/papers/${details.id}/refuse`, {
                reason: typedReason(fields),
              });
              say("The papers were refused.", close);
            }}
          >
            <p>
              The owner reads the reason, in an email and on their Home, and can
              send papers again.
            </p>
            <ReasonField
              label="What is wrong with them?"
              hint="Leave out phone numbers, account numbers and codes."
            />
          </AuthForm>
          {cancel}
        </Dialog>
      )}
    </Section>
  );
}
