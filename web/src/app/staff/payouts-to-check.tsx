"use client";

import Link from "next/link";
import { useState } from "react";

import { AuthForm } from "@/components/auth-form";
import { Dialog } from "@/components/dialog";
import { Button } from "@/components/ui/button";
import { postSignedIn } from "@/lib/api";
import { cedis } from "@/lib/money";
import { staffShopPath, type PayoutToCheck } from "@/lib/staff";
import { dateAndTime } from "@/lib/time";

import { useDone } from "./done";
import { Fact } from "./fact";
import { NewCodeField } from "./new-code";
import { typedWhy, WhyFields } from "./why";

/** Why it can't be approved now, if it can't */
function inTheWay({ account, paused }: PayoutToCheck): string | null {
  if (paused) return "This shop's payouts are paused, so it can't be sent now.";
  if (!account) return "This shop has no payout account.";
  if (account.stopped)
    return "This account couldn't receive an earlier payout. The owner has to solve that first.";
  return null;
}

function madeUpOf(payout: PayoutToCheck): [string, string][] {
  const { sales, fees, refunds, held_back, released, left_over } = payout;
  const parts: [string, number][] = [
    ["Customers paid", sales],
    ["Our fees", -fees],
    ["Refunds", -refunds],
    ["Held back", -held_back],
    ["Released from earlier", released],
    ["Came back from earlier", left_over],
  ];
  return parts
    .filter(([, amount]) => amount !== 0)
    .map(([name, amount]) => [name, cedis(amount)]);
}

/** Large payouts, which finance and admins check before they are sent */
export function PayoutsToCheck({ payouts }: { payouts: PayoutToCheck[] }) {
  const { say, clear, line } = useDone();
  const [open, setOpen] = useState<{
    payout: PayoutToCheck;
    answer: "approve" | "refuse";
  } | null>(null);
  const close = () => setOpen(null);
  const answer =
    (payout: PayoutToCheck, answer: "approve" | "refuse") => () => {
      clear();
      setOpen({ payout, answer });
    };

  return (
    <>
      {line}
      {payouts.length > 0 && (
        <ul className="flex flex-col gap-4">
          {payouts.map((payout) => (
            <ToCheck
              key={payout.id}
              payout={payout}
              approve={answer(payout, "approve")}
              refuse={answer(payout, "refuse")}
            />
          ))}
        </ul>
      )}
      {open?.answer === "approve" && (
        <Approve payout={open.payout} close={close} say={say} />
      )}
      {open?.answer === "refuse" && (
        <Refuse payout={open.payout} close={close} say={say} />
      )}
    </>
  );
}

function ToCheck({
  payout,
  approve,
  refuse,
}: {
  payout: PayoutToCheck;
  approve: () => void;
  refuse: () => void;
}) {
  const { shop, amount, account, usual, created_at } = payout;
  const { checks_needed, approved_by, approved_by_me } = payout;
  const problem = inTheWay(payout);
  const what = `the payout of ${cedis(amount)} to ${shop.business_name}`;
  return (
    <li className="flex flex-col gap-4 rounded-lg bg-card p-5 text-card-foreground">
      <div>
        <h2 className="font-bold wrap-anywhere">
          Payout to{" "}
          <Link
            href={staffShopPath(shop.id)}
            // Loading it early would count as opening it
            prefetch={false}
            className="inline-flex min-h-11 items-center underline underline-offset-4"
          >
            {shop.business_name}
          </Link>
        </h2>
        <p className="text-3xl font-extrabold tracking-tight wrap-anywhere">
          {cedis(amount)}
        </p>
        <p className="text-sm text-muted-foreground">
          Waiting since{" "}
          <time dateTime={created_at}>{dateAndTime(created_at)}</time>
        </p>
      </div>
      <dl className="grid gap-4 sm:grid-cols-3">
        <Fact name="Made up of">
          <ul>
            {madeUpOf(payout).map(([name, amount]) => (
              <li key={name}>
                {name}: {amount}
              </li>
            ))}
          </ul>
        </Fact>
        <Fact name="Usual payouts">
          {usual.count
            ? `${usual.count} so far, ${cedis(usual.average)} on average. The largest was ${cedis(usual.largest)}.`
            : "None yet. This is the first."}
        </Fact>
        <Fact name="Goes to">
          {account ? (
            <>
              <Account account={account} />
              <span className="block text-sm">
                In use since {dateAndTime(account.since)}
                {account.changes_at &&
                  `. Another one takes over on ${dateAndTime(account.changes_at)}`}
              </span>
            </>
          ) : (
            "No account"
          )}
        </Fact>
      </dl>
      {checks_needed > 1 && (
        <p className="wrap-anywhere">
          Two people have to approve this one.{" "}
          {approved_by.length > 0 && `Approved by ${approved_by.join(", ")}.`}
        </p>
      )}
      {problem && <p className="font-medium">{problem}</p>}
      {approved_by_me && (
        <p className="font-medium">
          You approved it. It waits for a colleague.
        </p>
      )}
      <div className="flex flex-wrap gap-3">
        {!problem && !approved_by_me && (
          <Button
            className="h-11 px-4"
            aria-label={`Approve ${what}`}
            onClick={approve}
          >
            Approve
          </Button>
        )}
        <Button
          variant="outline"
          className="h-11 px-4"
          aria-label={`Refuse ${what}`}
          onClick={refuse}
        >
          Refuse
        </Button>
      </div>
    </li>
  );
}

const Account = ({
  account,
}: {
  account: NonNullable<PayoutToCheck["account"]>;
}) => (
  <>
    {account.institution_name}, {account.number}, {account.holder_name}
    {account.simulated && " (simulated)"}
  </>
);

type AnswerProps = {
  payout: PayoutToCheck;
  close: () => void;
  say: (text: string, first: () => void) => void;
};

function Approve({ payout, close, say }: AnswerProps) {
  const { id, amount, shop, account, checks_needed, approved_by } = payout;
  const isLast = approved_by.length + 1 >= checks_needed;
  return (
    <Dialog title={`Approve ${cedis(amount)}?`} onClose={close}>
      <AuthForm
        submit={isLast ? "Approve and send" : "Approve"}
        onSend={async ({ code }) => {
          await postSignedIn(`/staff/payouts/${id}/approve`, {
            code,
            account_id: account?.id,
          });
          say(
            isLast
              ? `${cedis(amount)} is on its way to ${shop.business_name}.`
              : "Your approval was saved.",
            close,
          );
        }}
      >
        <p className="wrap-anywhere">
          {isLast
            ? "It is sent at once, and can't be taken back. "
            : "It is sent once a colleague approves it too. "}
          It goes from {shop.business_name}&apos;s balance to{" "}
          {account && <Account account={account} />}.
        </p>
        <NewCodeField />
      </AuthForm>
      <Button variant="ghost" className="h-11" onClick={close}>
        Cancel
      </Button>
    </Dialog>
  );
}

function Refuse({ payout, close, say }: AnswerProps) {
  const { id, amount, shop, paused } = payout;
  return (
    <Dialog title={`Refuse ${cedis(amount)}?`} onClose={close}>
      <AuthForm
        submit="Refuse this payout"
        onSend={async (fields) => {
          await postSignedIn(`/staff/payouts/${id}/refuse`, typedWhy(fields));
          say(
            `The payout to ${shop.business_name} was refused. The shop's payouts are paused.`,
            close,
          );
        }}
      >
        <p>
          The money goes back to the shop&apos;s balance
          {paused
            ? ". Its payouts are paused already."
            : ", and its payouts are paused. Letting them continue takes two people."}
        </p>
        <WhyFields
          readsIt={
            paused
              ? "The owner reads the reason in an email."
              : "The owner reads the reason, in an email and on their Home."
          }
          hears="that it wasn't sent and that payouts are paused"
        />
      </AuthForm>
      <Button variant="ghost" className="h-11" onClick={close}>
        Cancel
      </Button>
    </Dialog>
  );
}
