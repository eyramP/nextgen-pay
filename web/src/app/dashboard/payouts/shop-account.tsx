"use client";

import { useRouter } from "next/navigation";
import {
  startTransition,
  useOptimistic,
  useState,
  type ComponentProps,
} from "react";

import { AuthForm } from "@/components/auth-form";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { ApiError, postSignedIn } from "@/lib/api";
import type { PayoutAccount } from "@/lib/payouts";
import { dateAndTime } from "@/lib/time";

import { StepTitle } from "../step-title";
import { AddAccount } from "./add-account";

/** Where a shop's money goes, and the steps to add or change it */
export function ShopAccount({
  canManage,
  ...props
}: Omit<ComponentProps<typeof AddAccount>, "onAdded" | "onKeep"> & {
  account: PayoutAccount | null;
  /** The one that takes over later */
  change: PayoutAccount | null;
  canManage: boolean;
}) {
  const router = useRouter();
  const [changing, setChanging] = useState(false);
  // What was just done here is shown at once, until the page has caught up
  const [{ account, change }, show] = useOptimistic({
    account: props.account,
    change: props.change,
  });
  const [problem, setProblem] = useState("");
  // The button that was pressed is gone after each step, so a title takes the focus
  const [focus, setFocus] = useState({ on: "", steps: 0 });
  const moveTo = (on: "account" | "change") =>
    setFocus(({ steps }) => ({ on, steps: steps + 1 }));

  function update(shown?: {
    account?: PayoutAccount;
    change?: PayoutAccount | null;
  }) {
    startTransition(() => {
      if (shown) show({ account, change, ...shown });
      router.refresh();
    });
  }

  if (!account && !canManage) {
    return (
      <p>
        There is no payout account yet. Only the owner of the business can add
        one.
      </p>
    );
  }
  if (!account || changing) {
    return (
      <AddAccount
        path={props.path}
        banks={props.banks}
        email={props.email}
        onAdded={(added) => {
          update(added.starts_at ? { change: added } : { account: added });
          setChanging(false);
          moveTo(added.starts_at ? "change" : "account");
        }}
        onKeep={
          account
            ? () => {
                setChanging(false);
                moveTo("account");
              }
            : undefined
        }
      />
    );
  }

  async function cancel(id: string) {
    try {
      await postSignedIn(`${props.path}/${id}/cancel`);
      update({ change: null });
    } catch (e) {
      if (!(e instanceof ApiError && [403, 404, 409].includes(e.status))) {
        throw e;
      }
      // It has started, or someone else cancelled it. The button goes away with the
      // refresh, so the reason is shown outside its form.
      setProblem(e.message);
      update();
    }
    moveTo("account");
  }

  return (
    <div className="flex flex-col gap-4">
      <Card
        key={`account ${focus.steps}`}
        title="Your money goes to"
        account={account}
        focused={focus.on === "account"}
      />
      {change?.starts_at && (
        <Card
          key={change.id}
          title={`From ${dateAndTime(change.starts_at)} it goes to`}
          account={change}
          focused={focus.on === "change"}
        >
          {canManage && (
            <AuthForm
              submit="Cancel this change"
              variant="outline"
              onSend={() => cancel(change.id)}
            >
              <p>
                We wait a day, so nobody else can quickly send your money away.
              </p>
            </AuthForm>
          )}
        </Card>
      )}
      {problem && (
        <Alert variant="destructive">
          <AlertDescription>{problem}</AlertDescription>
        </Alert>
      )}
      {canManage && (
        <Button
          variant="outline"
          className="h-11 self-start px-4"
          onClick={() => {
            setProblem("");
            setChanging(true);
          }}
        >
          {change ? "Choose a different account" : "Change the account"}
        </Button>
      )}
    </div>
  );
}

function Card({
  title,
  account,
  focused,
  children,
}: ComponentProps<"div"> & {
  title: string;
  account: PayoutAccount;
  focused?: boolean;
}) {
  const Title = focused ? StepTitle : "h3";
  return (
    <div className="flex flex-col gap-4 rounded-lg bg-card p-5 text-card-foreground">
      <div className="flex flex-col gap-1">
        <Title className="font-medium outline-none">{title}</Title>
        <p className="text-2xl font-extrabold tracking-tight wrap-anywhere">
          {account.institution_name}
        </p>
        <p>{account.number}</p>
        <p className="wrap-anywhere">
          {account.holder_name}
          {account.simulated && " (simulated name)"}
        </p>
      </div>
      {children}
    </div>
  );
}
