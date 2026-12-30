"use client";

import Link from "next/link";
import { useState } from "react";

import { AuthForm } from "@/components/auth-form";
import { Dialog } from "@/components/dialog";
import { Button } from "@/components/ui/button";
import { postSignedIn } from "@/lib/api";
import { cedis, percent } from "@/lib/money";
import {
  PAUSED,
  STAFF_ROLES,
  staffShopPath,
  type Change,
  type Limits,
} from "@/lib/staff";
import { dateAndTime } from "@/lib/time";

import { useDone } from "./done";
import { Fact } from "./fact";
import { NewCodeField } from "./new-code";
import { ReasonField, typedReason } from "./reason";

const STATUS: Record<Change["status"], string> = {
  waiting: "Waiting for a colleague",
  approved: "Approved",
  refused: "Refused",
  taken_back: "You took it back",
  ended: "Ended without an answer",
};

/** What colleagues asked for, for this person to answer */
export function Waiting({ changes }: { changes: Change[] }) {
  const { say, clear, line } = useDone();
  const [open, setOpen] = useState<{
    change: Change;
    answer: "approve" | "refuse";
  } | null>(null);
  const answer = (change: Change, answer: "approve" | "refuse") => () => {
    clear();
    setOpen({ change, answer });
  };

  return (
    <>
      {line}
      <ul className="flex flex-col gap-4">
        {changes.map((change) => {
          const { id, by, reason, ends_at } = change;
          const { label } = wordsFor(change);
          return (
            <li
              key={id}
              className="flex flex-col gap-4 rounded-lg bg-card p-5 text-card-foreground"
            >
              <Asked change={change} as="h2" />
              <dl className="grid gap-4 sm:grid-cols-2">
                <Fact name={`Why ${by} asks for it`}>{reason}</Fact>
                <WhatChanges change={change} />
              </dl>
              <p className="text-sm text-muted-foreground">
                It ends by itself on{" "}
                <time dateTime={ends_at}>{dateAndTime(ends_at)}</time>.
              </p>
              <div className="flex flex-wrap gap-3">
                <Button
                  className="h-11 px-4"
                  aria-label={`Approve: ${label}`}
                  onClick={answer(change, "approve")}
                >
                  Approve
                </Button>
                <Button
                  variant="outline"
                  className="h-11 px-4"
                  aria-label={`Refuse: ${label}`}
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
        <Answer
          {...open}
          close={() => setOpen(null)}
          done={(text) => say(text, () => setOpen(null))}
        />
      )}
    </>
  );
}

function Answer({
  change,
  answer,
  close,
  done,
}: {
  change: Change;
  answer: "approve" | "refuse";
  close: () => void;
  done: (text: string) => void;
}) {
  const words = wordsFor(change);
  const path = `/staff/changes/${change.id}/${answer}`;
  return (
    <Dialog
      title={answer === "approve" ? words.approve : words.refuse}
      onClose={close}
    >
      {answer === "approve" ? (
        <AuthForm
          submit={words.submit}
          onSend={async ({ code }) => {
            await postSignedIn(path, { code });
            done(words.approved);
          }}
        >
          <p className="wrap-anywhere">
            {words.effect}
            {change.shop && " The owner gets an email."}
          </p>
          <NewCodeField />
        </AuthForm>
      ) : (
        <AuthForm
          submit="Refuse the request"
          onSend={async (fields) => {
            await postSignedIn(path, { reason: typedReason(fields) });
            done(words.refused);
          }}
        >
          <ReasonField
            label="Why not?"
            hint={`${change.by} reads this.${change.shop ? " The shop doesn't." : ""}`}
          />
        </AuthForm>
      )}
      <Button variant="ghost" className="h-11" onClick={close}>
        Cancel
      </Button>
    </Dialog>
  );
}

type Words = {
  /** What it is about, after "Approve:" */
  label: string;
  /** The titles of the two dialogs */
  approve: string;
  refuse: string;
  submit: string;
  /** What approving does */
  effect: string;
  /** Once it is done */
  approved: string;
  refused: string;
};

const limitsText = ({ payment_limit, daily_limit }: Limits) =>
  `${cedis(payment_limit)} for one payment, ${cedis(daily_limit)} in a day`;

function wordsFor(change: Change): Words {
  const name = nameOf(change);
  switch (change.kind) {
    case "colleague":
      return {
        label: `add ${name}`,
        approve: `Add ${name} as ${change.new.role}?`,
        refuse: `Don't add ${name}?`,
        submit: "Add them",
        effect: `${change.new.email} gets an email to choose a password. Check that the address is right.`,
        approved: `${name} was added, and gets an email.`,
        refused: `${name} isn't added.`,
      };
    case "role":
      return {
        label: `make ${name} ${change.new.role}`,
        approve: `Make ${name} ${change.new.role}?`,
        refuse: `Keep ${name} as ${change.old.role}?`,
        submit: "Change the role",
        effect:
          "It counts at once. What they asked for and may no longer do ends.",
        approved: `${name} is now ${change.new.role}.`,
        refused: `${name} stays ${change.old.role}.`,
      };
    case "continue":
      return {
        label: `let ${name} continue`,
        approve: `Let ${name} continue?`,
        refuse: `Keep ${name} paused?`,
        submit: "Let it continue",
        effect: `It works at once: ${change.old.level === "all" ? "customers can pay again, and " : ""}the balance goes out with the next payout.`,
        approved: `${name} can continue.`,
        refused: `${name} stays paused.`,
      };
    case "fee": {
      const [old, fee] = [change.old, change.new].map((f) =>
        percent(f.fee_bps),
      );
      return {
        label: `a fee of ${fee} for ${name}`,
        approve: `A fee of ${fee} for ${name}?`,
        refuse: `Keep the fee of ${name} at ${old}?`,
        submit: `Change the fee to ${fee}`,
        effect: `It goes from ${old} to ${fee} for payments that start from now on.`,
        approved: `${name} pays ${fee} from now on.`,
        refused: `The fee of ${name} stays ${old}.`,
      };
    }
    case "limits":
      return {
        label: `new limits for ${name}`,
        approve: `New limits for ${name}?`,
        refuse: `Keep the limits of ${name}?`,
        submit: "Change the limits",
        effect: `It can take up to ${limitsText(change.new)}. That works at once.`,
        approved: `${name} has new limits.`,
        refused: `The limits of ${name} stay the same.`,
      };
  }
}

/** The old value next to the new one */
function WhatChanges({ change }: { change: Change }) {
  switch (change.kind) {
    case "colleague":
      return (
        <>
          <Fact name="Email">{change.new.email}</Fact>
          <Fact name="Role">
            <strong className="block first-letter:uppercase">
              {change.new.role}
            </strong>
            {STAFF_ROLES[change.new.role]}
          </Fact>
        </>
      );
    case "role":
      return (
        <Fact name="Role">
          <FromTo old={change.old.role} to={change.new.role} />
          <span className="block">{STAFF_ROLES[change.new.role]}</span>
        </Fact>
      );
    case "continue":
      return (
        <Fact
          name={`${PAUSED[change.old.level]} since ${dateAndTime(change.old.at)}`}
        >
          {change.old.reason}
          {change.old.about_fraud && (
            <strong className="block">
              About fraud. The shop doesn&apos;t know why.
            </strong>
          )}
        </Fact>
      );
    case "fee":
      return (
        <Fact name="Our fee">
          <FromTo
            old={percent(change.old.fee_bps)}
            to={percent(change.new.fee_bps)}
          />
        </Fact>
      );
    case "limits":
      return (
        <>
          <Fact name="Largest payment">
            <FromTo
              old={cedis(change.old.payment_limit)}
              to={cedis(change.new.payment_limit)}
            />
          </Fact>
          <Fact name="Most in a day">
            <FromTo
              old={cedis(change.old.daily_limit)}
              to={cedis(change.new.daily_limit)}
            />
          </Fact>
        </>
      );
  }
}

const FromTo = ({ old, to }: { old: string; to: string }) =>
  old === to ? (
    `Stays ${old}`
  ) : (
    <>
      From {old} to <strong>{to}</strong>
    </>
  );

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
          const { id, status, answered_by, answer, reason } = change;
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
                <p className="text-sm wrap-anywhere empty:hidden">
                  {inShort(change)}
                </p>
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
                    say(`You took back the request for ${nameOf(change)}.`);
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

const nameOf = (change: Change) =>
  change.shop ? change.shop.business_name : change.colleague;

/** What someone asked for, next to what became of it */
function inShort(change: Change): string | null {
  switch (change.kind) {
    case "continue":
      return null;
    case "fee":
      return `From ${percent(change.old.fee_bps)} to ${percent(change.new.fee_bps)}`;
    case "limits":
      return `To ${limitsText(change.new)}`;
    case "colleague":
      return `${change.new.email}, as ${change.new.role}`;
    case "role":
      return `From ${change.old.role} to ${change.new.role}`;
  }
}

const BEFORE_NAME: Record<Change["kind"], string> = {
  colleague: "New colleague:",
  role: "Another role for",
  continue: "Let",
  fee: "Another fee for",
  limits: "New limits for",
};

function Asked({ change, as: Heading }: { change: Change; as: "h2" | "h3" }) {
  const { kind, shop, by, at } = change;
  return (
    <div className="min-w-0">
      <Heading className="font-bold wrap-anywhere">
        {BEFORE_NAME[kind]}{" "}
        {shop ? (
          <Link
            href={staffShopPath(shop.id)}
            // Loading it early would count as opening it
            prefetch={false}
            className="inline-flex min-h-11 items-center underline underline-offset-4"
          >
            {shop.business_name}
          </Link>
        ) : (
          nameOf(change)
        )}
        {kind === "continue" && " continue"}
      </Heading>
      <p className="text-sm text-muted-foreground wrap-anywhere">
        {by}, <time dateTime={at}>{dateAndTime(at)}</time>
      </p>
    </div>
  );
}
