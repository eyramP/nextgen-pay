"use client";

import { useRouter } from "next/navigation";
import { useCallback, useState, type ComponentProps } from "react";

import { AuthForm, Field } from "@/components/auth-form";
import { Choice } from "@/components/choice";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { ApiError, postSignedIn } from "@/lib/api";
import { NETWORKS } from "@/lib/checkout";
import type { PayoutAccount, PayoutAccountPage } from "@/lib/payouts";

const BANK = "bank";

// One function for every render, or it would take the focus back while someone types
const focus = (heading: HTMLHeadingElement | null) => heading?.focus();

/** The step before it is gone, and the focus with it, so this takes it */
export function StepTitle(props: ComponentProps<"h3">) {
  return (
    <h3
      ref={focus}
      tabIndex={-1}
      className="text-xl font-bold outline-none"
      {...props}
    />
  );
}

/** Three steps: the number, whose it is, and the emailed code */
export function AddAccount({
  path,
  banks,
  email,
  onAdded,
  onKeep,
}: {
  path: string;
  banks: PayoutAccountPage["banks"];
  email: string;
  onAdded: (account: PayoutAccount) => void;
  /** When there is an account already: go back to it */
  onKeep?: () => void;
}) {
  const router = useRouter();
  const [found, setFound] = useState<PayoutAccount>();
  const [codeSent, setCodeSent] = useState(false);
  const [again, setAgain] = useState("");

  function startAgain() {
    setFound(undefined);
    setCodeSent(false);
    setAgain("");
  }

  /** Shows the page as it is now when someone else has just added an account */
  async function ask<T>(address: string, data?: object): Promise<T> {
    try {
      return await postSignedIn<T>(`${path}${address}`, data);
    } catch (e) {
      if (e instanceof ApiError && [403, 404, 409].includes(e.status)) {
        router.refresh();
      }
      throw e;
    }
  }

  const sendCode = (id: string) => ask(`/checks/${id}/code`);

  if (!found) {
    return (
      <Details
        banks={banks}
        onKeep={onKeep}
        onSend={async (institution, number) =>
          setFound(await ask("/checks", { institution, number }))
        }
      />
    );
  }

  const holder = (
    <div className="rounded-lg bg-card p-5 text-card-foreground">
      <p className="text-2xl font-extrabold tracking-tight wrap-anywhere">
        {found.holder_name}
      </p>
      {found.simulated && <p>Simulated name. We didn&apos;t look anyone up.</p>}
      <p className="text-muted-foreground">
        {found.institution_name}, {found.number}
      </p>
    </div>
  );

  return (
    <div className="flex flex-col gap-5">
      <StepTitle key={String(codeSent)}>
        {codeSent ? "Check your email" : "Is this the right person?"}
      </StepTitle>
      {codeSent && (
        <p>
          Enter the 6-digit code we sent to{" "}
          <span className="font-medium wrap-anywhere">{email}</span>.
        </p>
      )}
      {holder}
      {codeSent ? (
        <>
          <AuthForm
            key="code"
            submit="Use this account"
            onSend={async ({ code }) => {
              onAdded(await ask(`/checks/${found.id}/confirm`, { code }));
            }}
          >
            <Field
              label="Code from the email"
              name="code"
              inputMode="numeric"
              autoComplete="one-time-code"
              pattern="[0-9]{6}"
              title="The 6 numbers from the email"
              maxLength={6}
            />
          </AuthForm>
          <AuthForm
            key="again"
            submit="Send a new code"
            variant="outline"
            onSend={async () => {
              setAgain("");
              await sendCode(found.id);
              setAgain("We sent a new code. The old one no longer works.");
            }}
          >
            <p role="status">{again}</p>
          </AuthForm>
        </>
      ) : (
        <AuthForm
          key="holder"
          submit="Yes, email me a code"
          onSend={async () => {
            await sendCode(found.id);
            setCodeSent(true);
          }}
        >
          <p>
            Your payouts will go to this person
            {onKeep && ", starting 24 hours after you confirm"}. Check the name
            carefully.
          </p>
        </AuthForm>
      )}
      <Button variant="ghost" className="h-11" onClick={startAgain}>
        Use a different number
      </Button>
    </div>
  );
}

function Details({
  banks,
  onKeep,
  onSend,
}: {
  banks: PayoutAccountPage["banks"];
  onKeep?: () => void;
  onSend: (institution: string, number: string) => Promise<void>;
}) {
  const [where, setWhere] = useState("mtn");
  // Also when it was chosen before the page was ready
  const showChoice = useCallback((field: HTMLInputElement | null) => {
    if (field?.checked) setWhere(field.value);
  }, []);
  const toBank = where === BANK;
  return (
    <div className="flex flex-col gap-5">
      <div>
        {onKeep ? (
          <StepTitle>Change your payout account</StepTitle>
        ) : (
          <h3 className="text-xl font-bold">Add a payout account</h3>
        )}
        <p className="text-muted-foreground">
          {onKeep
            ? "The new one starts 24 hours after you confirm it. Until then nothing changes."
            : "The mobile money wallet or bank account your money goes to."}
        </p>
      </div>
      <AuthForm
        submit="Check the name"
        onSend={({ where, bank, number }) =>
          onSend(where === BANK ? bank : where, number)
        }
      >
        <fieldset>
          <legend className="mb-2 text-sm font-medium">Send my money to</legend>
          <div className="grid grid-cols-2 gap-2">
            {Object.entries({ ...NETWORKS, [BANK]: "Bank account" }).map(
              ([value, name]) => (
                <Choice
                  key={value}
                  name="where"
                  value={value}
                  defaultChecked={value === "mtn"}
                  ref={showChoice}
                  onChange={() => setWhere(value)}
                >
                  {name}
                </Choice>
              ),
            )}
          </div>
        </fieldset>
        {toBank && (
          <div className="flex flex-col gap-2">
            <Label htmlFor="bank">Bank</Label>
            <select
              id="bank"
              name="bank"
              required
              defaultValue=""
              className="h-11 w-full rounded-lg border border-input bg-background px-2.5 text-base outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
            >
              <option value="" disabled>
                Choose your bank
              </option>
              {banks.map(({ code, name }) => (
                <option key={code} value={code}>
                  {name}
                </option>
              ))}
            </select>
          </div>
        )}
        <Field
          key={toBank ? "bank" : "wallet"}
          label={toBank ? "Account number" : "Mobile money number"}
          name="number"
          type={toBank ? "text" : "tel"}
          inputMode={toBank ? "numeric" : undefined}
          autoComplete={toBank ? "off" : "tel"}
          maxLength={toBank ? 30 : 20}
          placeholder={toBank ? undefined : "024 412 3456"}
        />
      </AuthForm>
      {onKeep && (
        <Button variant="ghost" className="h-11" onClick={onKeep}>
          Keep the account I have
        </Button>
      )}
    </div>
  );
}
