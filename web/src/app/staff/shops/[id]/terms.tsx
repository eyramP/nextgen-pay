"use client";

import { useState } from "react";

import { DetailRows } from "@/app/dashboard/row";
import { AuthForm, Field, TextLink } from "@/components/auth-form";
import { Dialog } from "@/components/dialog";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api";
import { basisPoints, cedis, percent, pesewas } from "@/lib/money";
import type { Limits, ShopState } from "@/lib/staff";

import { NewCodeField } from "../../new-code";
import { ReasonField, typedReason } from "../../reason";
import { Section } from "./lists";
import { useShop } from "./use-shop";

const WAITS = "Your request is waiting for a colleague.";

/** What the shop pays us and how much it can take, and changing that */
export function Terms({
  name,
  path,
  first,
  canAskFee,
  canChangeLimits,
  isAdmin,
}: {
  name: string;
  path: string;
  first: ShopState;
  canAskFee: boolean;
  canChangeLimits: boolean;
  /** Then nobody has to approve it */
  isAdmin: boolean;
}) {
  const { state, open, show, close, send, line, cancel } = useShop<
    "fee" | "limits"
  >(path, first);
  const { fee_bps, payment_limit, daily_limit } = state;
  const { fee_request, limits_request } = state;

  return (
    <Section title="Fee and limits">
      {line}
      <DetailRows
        rows={[
          ["Our fee", percent(fee_bps)],
          ["Largest payment", cedis(payment_limit)],
          ["Most in a day", cedis(daily_limit)],
        ]}
        className="mx-0 mb-0 sm:grid-cols-3"
      />
      {fee_request?.kind === "fee" && (
        <Waits
          text={`${fee_request.by} asked for a fee of ${percent(fee_request.new.fee_bps)}.`}
          canAnswer={canAskFee}
        />
      )}
      {limits_request?.kind === "limits" && (
        <Waits
          text={`${limits_request.by} asked for up to ${cedis(limits_request.new.payment_limit)} for one payment and ${cedis(limits_request.new.daily_limit)} in a day.`}
          canAnswer={canChangeLimits}
        />
      )}
      {(canChangeLimits || (canAskFee && (isAdmin || !fee_request))) && (
        <div className="flex flex-wrap gap-3">
          {canAskFee && !fee_request && (
            <Button
              variant="outline"
              className="h-11 px-4"
              onClick={show("fee")}
            >
              {isAdmin ? "Change the fee" : "Ask for another fee"}
            </Button>
          )}
          {canChangeLimits && (
            <Button
              variant="outline"
              className="h-11 px-4"
              onClick={show("limits")}
            >
              Change the limits
            </Button>
          )}
        </div>
      )}

      {open === "fee" && (
        <Dialog title={`Another fee for ${name}?`} onClose={close}>
          <AuthForm
            submit={isAdmin ? "Change the fee" : "Ask a colleague"}
            onSend={async (fields) => {
              const fee_bps = basisPoints(fields.fee);
              if (fee_bps === null)
                throw new ApiError("Write a fee like 1.95.");
              await send(
                "fee",
                { fee_bps, reason: typedReason(fields), code: fields.code },
                ({ fee_request }) =>
                  fee_request
                    ? WAITS
                    : "The fee has changed. The owner gets an email.",
              );
            }}
          >
            <p>
              {isAdmin
                ? `It is ${percent(fee_bps)} now. The new fee counts for payments that start from now on.`
                : `It is ${percent(fee_bps)} until a colleague approves this. They have 7 days. The new fee counts for payments that start after that.`}
            </p>
            <Field
              label="New fee, in percent"
              name="fee"
              inputMode="decimal"
              autoComplete="off"
              maxLength={7}
              autoFocus
            />
            <ReasonField
              label="Why another fee?"
              hint="Only colleagues read this."
            />
            {isAdmin && <NewCodeField isFirst={false} />}
          </AuthForm>
          {cancel}
        </Dialog>
      )}
      {open === "limits" && (
        <Dialog title={`Change the limits of ${name}?`} onClose={close}>
          <LimitsForm
            now={{ payment_limit, daily_limit }}
            isAsked={limits_request !== null}
            isAdmin={isAdmin}
            onSend={(body) =>
              send("limits", body, ({ limits_request }) =>
                limits_request
                  ? WAITS
                  : "The limits have changed. The owner gets an email.",
              )
            }
          />
          {cancel}
        </Dialog>
      )}
    </Section>
  );
}

function Waits({ text, canAnswer }: { text: string; canAnswer: boolean }) {
  return (
    <div>
      <p className="wrap-anywhere">{text} A colleague has to approve it.</p>
      {canAnswer && <TextLink href="/staff">Go to To do</TextLink>}
    </div>
  );
}

/** Like 1000 or 7.50, which can be typed again */
const typed = (amount: number) =>
  amount % 100 ? (amount / 100).toFixed(2) : String(amount / 100);

function LimitsForm({
  now,
  isAsked,
  isAdmin,
  onSend,
}: {
  now: Limits;
  /** Higher ones wait for a colleague already */
  isAsked: boolean;
  isAdmin: boolean;
  onSend: (body: object) => Promise<void>;
}) {
  const [payment, setPayment] = useState(typed(now.payment_limit));
  const [day, setDay] = useState(typed(now.daily_limit));
  const payment_limit = pesewas(payment);
  const daily_limit = pesewas(day);
  const isHigher =
    (payment_limit ?? 0) > now.payment_limit ||
    (daily_limit ?? 0) > now.daily_limit;

  function howItWorks() {
    if (!isHigher) return "Lower limits work at once, without a colleague.";
    if (isAdmin) return "Higher limits work at once, with a new code.";
    return isAsked
      ? "Higher limits wait for a colleague already. Only lower ones are possible now."
      : "Higher limits need a colleague, who has 7 days to approve them.";
  }

  return (
    <AuthForm
      submit={
        !isHigher
          ? "Lower them now"
          : isAdmin
            ? "Change them"
            : "Ask a colleague"
      }
      onSend={async (fields) => {
        if (payment_limit === null || daily_limit === null) {
          throw new ApiError("Write amounts in cedis, like 1000 or 1,000.50.");
        }
        await onSend({
          payment_limit,
          daily_limit,
          seen: now,
          reason: typedReason(fields),
          code: fields.code,
        });
      }}
    >
      <Field
        label="Largest payment, in GHS"
        name="payment"
        inputMode="decimal"
        autoComplete="off"
        maxLength={12}
        value={payment}
        onChange={(event) => setPayment(event.target.value)}
        autoFocus
      />
      <Field
        label="Most in a day, in GHS"
        name="day"
        inputMode="decimal"
        autoComplete="off"
        maxLength={12}
        value={day}
        onChange={(event) => setDay(event.target.value)}
      />
      <p role="status" className="font-medium">
        {howItWorks()}
      </p>
      <ReasonField
        label="Why other limits?"
        hint="Only colleagues read this. The owner gets an email with the new limits."
      />
      {isAdmin && isHigher && <NewCodeField isFirst={false} />}
    </AuthForm>
  );
}
