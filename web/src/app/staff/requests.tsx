"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState, type ReactNode } from "react";
import { flushSync } from "react-dom";

import { AuthForm } from "@/components/auth-form";
import { Dialog } from "@/components/dialog";
import { Button } from "@/components/ui/button";
import { postSignedIn } from "@/lib/api";
import { PAUSED, staffShopPath, type Change } from "@/lib/staff";
import { dateAndTime } from "@/lib/time";

import { NewCodeField } from "./new-code";
import { ReasonField, typedReason } from "./reason";

const STATUS: Record<Change["status"], string> = {
  waiting: "Waiting for a colleague",
  approved: "Approved",
  refused: "Refused",
  taken_back: "You took it back",
  ended: "Ended without an answer",
};

/** Says what was done, once the buttons that did it are gone */
function useDone() {
  const router = useRouter();
  const [done, setDone] = useState("");
  const message = useRef<HTMLParagraphElement>(null);
  return {
    clear: () => setDone(""),
    say: (text: string, first?: () => void) => {
      flushSync(() => {
        first?.();
        setDone(text);
      });
      message.current?.focus();
      router.refresh();
    },
    line: (
      <p
        ref={message}
        role="status"
        tabIndex={-1}
        className="font-medium outline-none empty:hidden"
      >
        {done}
      </p>
    ),
  };
}

/** What colleagues asked for, for this person to answer */
export function Waiting({ changes }: { changes: Change[] }) {
  const { say, clear, line } = useDone();
  const [open, setOpen] = useState<{
    change: Change;
    answer: "approve" | "refuse";
  } | null>(null);
  const close = () => setOpen(null);
  const answer = (change: Change, answer: "approve" | "refuse") => () => {
    clear();
    setOpen({ change, answer });
  };

  return (
    <>
      {line}
      <ul className="flex flex-col gap-4">
        {changes.map((change) => {
          const { id, old, by, reason, ends_at, shop } = change;
          return (
            <li
              key={id}
              className="flex flex-col gap-4 rounded-lg bg-card p-5 text-card-foreground"
            >
              <Asked change={change} as="h2" />
              <dl className="grid gap-4 sm:grid-cols-2">
                <Fact name={`Why ${by} asks for it`}>{reason}</Fact>
                <Fact
                  name={`${PAUSED[old.level]} since ${dateAndTime(old.at)}`}
                >
                  {old.reason}
                  {old.about_fraud && (
                    <strong className="block">
                      About fraud. The shop doesn&apos;t know why.
                    </strong>
                  )}
                </Fact>
              </dl>
              <p className="text-sm text-muted-foreground">
                It ends by itself on{" "}
                <time dateTime={ends_at}>{dateAndTime(ends_at)}</time>.
              </p>
              <div className="flex flex-wrap gap-3">
                <Button
                  className="h-11 px-4"
                  aria-label={`Approve: let ${shop.business_name} continue`}
                  onClick={answer(change, "approve")}
                >
                  Approve
                </Button>
                <Button
                  variant="outline"
                  className="h-11 px-4"
                  aria-label={`Refuse: let ${shop.business_name} continue`}
                  onClick={answer(change, "refuse")}
                >
                  Refuse
                </Button>
              </div>
            </li>
          );
        })}
      </ul>
      {open && (
        <Dialog
          title={
            open.answer === "approve"
              ? `Let ${open.change.shop.business_name} continue?`
              : `Keep ${open.change.shop.business_name} paused?`
          }
          onClose={close}
        >
          {open.answer === "approve" ? (
            <AuthForm
              submit="Let it continue"
              onSend={async ({ code }) => {
                await postSignedIn(`/staff/changes/${open.change.id}/approve`, {
                  code,
                });
                say(`${open.change.shop.business_name} can continue.`, close);
              }}
            >
              <p>
                It works at once:{" "}
                {open.change.old.level === "all" &&
                  "customers can pay again, and "}
                the balance goes out with the next payout. The owner gets an
                email.
              </p>
              <NewCodeField />
            </AuthForm>
          ) : (
            <AuthForm
              submit="Refuse the request"
              onSend={async (fields) => {
                await postSignedIn(`/staff/changes/${open.change.id}/refuse`, {
                  reason: typedReason(fields),
                });
                say(`${open.change.shop.business_name} stays paused.`, close);
              }}
            >
              <ReasonField
                label="Why not?"
                hint={`${open.change.by} reads this. The shop doesn't.`}
              />
            </AuthForm>
          )}
          <Button variant="ghost" className="h-11" onClick={close}>
            Cancel
          </Button>
        </Dialog>
      )}
    </>
  );
}

/** What this person asked for, and what became of it */
export function MyRequests({ changes }: { changes: Change[] }) {
  const { say, clear, line } = useDone();
  return (
    <section aria-labelledby="mine" className="flex flex-col gap-3">
      <h2 id="mine" className="text-xl font-bold">
        What you asked for
      </h2>
      {line}
      <ul className="divide-y border-y">
        {changes.map((change) => {
          const { id, status, answered_by, answer, reason, shop } = change;
          return (
            <li
              key={id}
              className="grid gap-x-6 gap-y-3 py-4 sm:grid-cols-[1fr_1fr_11rem]"
            >
              <Asked change={change} as="h3" />
              <div className="min-w-0">
                <p className="font-medium wrap-anywhere">
                  {STATUS[status]}
                  {answered_by && ` by ${answered_by}`}
                </p>
                {answer && (
                  <p className="whitespace-pre-line wrap-anywhere">{answer}</p>
                )}
                <p className="text-sm whitespace-pre-line text-muted-foreground wrap-anywhere">
                  You wrote: {reason}
                </p>
              </div>
              {status === "waiting" && (
                <AuthForm
                  submit="Take it back"
                  variant="outline"
                  onSend={async () => {
                    clear();
                    await postSignedIn(`/staff/changes/${id}/take-back`);
                    say(`You took back the request for ${shop.business_name}.`);
                  }}
                />
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

function Asked({
  change: { shop, by, at },
  as: Heading,
}: {
  change: Change;
  as: "h2" | "h3";
}) {
  return (
    <div className="min-w-0">
      <Heading className="font-bold wrap-anywhere">
        Let{" "}
        <Link
          href={staffShopPath(shop.id)}
          // Loading it early would count as opening it
          prefetch={false}
          className="inline-flex min-h-11 items-center underline underline-offset-4"
        >
          {shop.business_name}
        </Link>{" "}
        continue
      </Heading>
      <p className="text-sm text-muted-foreground wrap-anywhere">
        {by}, <time dateTime={at}>{dateAndTime(at)}</time>
      </p>
    </div>
  );
}

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="min-w-0">
      <dt className="text-sm text-muted-foreground wrap-anywhere">{name}</dt>
      <dd className="whitespace-pre-line wrap-anywhere">{children}</dd>
    </div>
  );
}
