"use client";

import { useRef, useState } from "react";
import { flushSync } from "react-dom";

import { AuthForm, TextLink } from "@/components/auth-form";
import { Choice } from "@/components/choice";
import { Dialog } from "@/components/dialog";
import { Button } from "@/components/ui/button";
import { postSignedIn } from "@/lib/api";
import { PAUSED, type Pause, type ShopState } from "@/lib/staff";
import { dateAndTime } from "@/lib/time";

import { ReasonField, typedReason } from "../../reason";
import { typedWhy, WhyFields } from "../../why";
import { Section } from "./lists";

const LEVELS: Record<Pause["level"], string> = {
  payouts: "Only payouts",
  all: "Payouts and new payments",
};

/** Whether the shop is paused, and changing that */
export function Pausing({
  name,
  path,
  first,
  canPause,
  canContinue,
}: {
  name: string;
  path: string;
  first: ShopState;
  canPause: boolean;
  /** Also finance, when refusing a payout paused it */
  canContinue: boolean;
}) {
  const [{ pause, request }, setState] = useState(first);
  const [open, setOpen] = useState<"pause" | "continue" | null>(null);
  const [done, setDone] = useState("");
  const message = useRef<HTMLParagraphElement>(null);
  const mayContinue = canPause || (canContinue && Boolean(pause?.by_check));

  async function send(
    action: "pause" | "continue",
    body: object,
    done: string,
  ) {
    const state = await postSignedIn<ShopState>(`${path}/${action}`, body);
    flushSync(() => {
      setState(state);
      setOpen(null);
      setDone(done);
    });
    // The button that opened it may be gone
    message.current?.focus();
  }

  const show = (which: typeof open) => () => {
    setDone("");
    setOpen(which);
  };
  const cancel = (
    <Button variant="ghost" className="h-11" onClick={() => setOpen(null)}>
      Cancel
    </Button>
  );

  return (
    <Section title="Pause">
      <p
        ref={message}
        role="status"
        tabIndex={-1}
        className="font-medium outline-none empty:hidden"
      >
        {done}
      </p>
      {pause ? (
        <div className="flex max-w-prose flex-col gap-1">
          <p className="font-medium">{PAUSED[pause.level]}</p>
          <p className="whitespace-pre-line wrap-anywhere">{pause.reason}</p>
          <p className="text-sm text-muted-foreground">
            Since <time dateTime={pause.at}>{dateAndTime(pause.at)}</time>.{" "}
            {pause.about_fraud
              ? "About fraud, so don't tell the shop why."
              : "The owner can read this reason."}
          </p>
        </div>
      ) : (
        <p>This shop isn&apos;t paused.</p>
      )}
      {request && (
        <div>
          <p className="wrap-anywhere">
            {request.by} asked to let it continue. A colleague has to approve
            it.
          </p>
          {mayContinue && <TextLink href="/staff">Go to To do</TextLink>}
        </div>
      )}
      {(canPause || mayContinue) && (
        <div className="flex flex-wrap gap-3">
          {pause && !request && mayContinue && (
            <Button
              variant="outline"
              className="h-11 px-4"
              onClick={show("continue")}
            >
              Ask to let it continue
            </Button>
          )}
          {canPause && pause?.level !== "all" && (
            <Button
              variant="outline"
              className="h-11 px-4"
              onClick={show("pause")}
            >
              {pause ? "Pause new payments too" : "Pause this shop"}
            </Button>
          )}
        </div>
      )}

      {open === "pause" && (
        <Dialog title={`Pause ${name}?`} onClose={() => setOpen(null)}>
          <PauseForm
            further={pause !== null}
            onSend={(body) => send("pause", body, "The shop is paused.")}
          />
          {cancel}
        </Dialog>
      )}
      {open === "continue" && (
        <Dialog
          title={`Ask to let ${name} continue?`}
          onClose={() => setOpen(null)}
        >
          <p>
            It stays paused until a colleague approves this. They have 7 days.
          </p>
          <AuthForm
            submit="Ask a colleague"
            onSend={(fields) =>
              send(
                "continue",
                { reason: typedReason(fields) },
                "Your request is waiting for a colleague.",
              )
            }
          >
            <ReasonField
              label="Why can it continue?"
              hint="Only colleagues read this."
            />
          </AuthForm>
          {cancel}
        </Dialog>
      )}
    </Section>
  );
}

function PauseForm({
  further,
  onSend,
}: {
  /** Its payouts are paused already */
  further: boolean;
  onSend: (body: object) => Promise<void>;
}) {
  return (
    <AuthForm
      submit={further ? "Pause new payments too" : "Pause now"}
      onSend={(fields) =>
        onSend({
          level: further ? "all" : fields.level,
          ...typedWhy(fields),
        })
      }
    >
      <p>
        It works at once. What was already started goes on, the money stays in
        the shop&apos;s balance, and the owner can still make refunds.
      </p>
      {!further && (
        <fieldset>
          <legend className="mb-2 text-sm font-medium">What to pause</legend>
          <div className="grid grid-cols-2 gap-2">
            {Object.entries(LEVELS).map(([level, name]) => (
              <Choice key={level} name="level" value={level}>
                {name}
              </Choice>
            ))}
          </div>
        </fieldset>
      )}
      <WhyFields
        readsIt="The owner reads the reason, in an email and on their Home."
        hears="that it's paused"
      />
    </AuthForm>
  );
}
