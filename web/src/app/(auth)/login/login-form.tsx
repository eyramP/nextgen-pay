"use client";

import { useRef, useState } from "react";

import { AuthForm, Field, PageTitle, TextLink } from "@/components/auth-form";
import { Button } from "@/components/ui/button";
import { pageAfterSignIn } from "@/lib/after-sign-in";
import { post, postFor } from "@/lib/api";

import { SetUpApp, type Setup } from "./set-up-app";

type NextStep = { next: "email_code" | "authenticator" | "set_up" | "done" };

/** A full page load in place of this one, so nothing from this form stays in memory and
 * going back can't show it, like the backup codes */
function goTo(home: "/dashboard" | "/staff") {
  window.location.replace(
    pageAfterSignIn(window.location.search, window.location.origin, home),
  );
}

export function LoginForm() {
  const [email, setEmail] = useState("");
  const [step, setStep] = useState<"password" | "email_code" | "authenticator">(
    "password",
  );
  const [setup, setSetup] = useState<Setup | null>(null);
  // The emailed code works once, so a second try goes on from there
  const maySetUp = useRef(false);

  function startAgain() {
    setStep("password");
    setSetup(null);
    maySetUp.current = false;
  }

  if (setup) {
    return (
      <SetUpApp
        setup={setup}
        onDone={() => goTo("/staff")}
        onStartAgain={startAgain}
      />
    );
  }

  if (step === "email_code") {
    return (
      <>
        <PageTitle title="Check your email">
          Enter the 6-digit code we sent to {email}.
        </PageTitle>
        <AuthForm
          key="code"
          submit="Sign in"
          onSend={async ({ otp }) => {
            if (!maySetUp.current) {
              const { next } = await postFor<NextStep>("/auth/login/verify", {
                email,
                otp,
              });
              if (next === "done") return goTo("/dashboard");
              maySetUp.current = true;
            }
            setSetup(await postFor<Setup>("/auth/authenticator"));
          }}
        >
          <Field
            label="Sign-in code"
            name="otp"
            inputMode="numeric"
            autoComplete="one-time-code"
            pattern="[0-9]{6}"
            title="The 6 numbers from the email"
            maxLength={6}
            autoFocus
          />
        </AuthForm>
        <StartAgain onClick={startAgain} />
      </>
    );
  }

  if (step === "authenticator") {
    return (
      <>
        <PageTitle title="Enter your code">
          Open your authenticator app and enter the code for this site.
        </PageTitle>
        <AuthForm
          key="authenticator"
          submit="Sign in"
          onSend={async ({ code }) => {
            await post("/auth/login/authenticator", { code });
            goTo("/staff");
          }}
        >
          <Field
            label="Code"
            name="code"
            hint="Lost your phone? Enter one of your backup codes."
            autoComplete="one-time-code"
            autoCapitalize="none"
            spellCheck={false}
            maxLength={20}
            autoFocus
          />
        </AuthForm>
        <StartAgain onClick={startAgain} />
      </>
    );
  }

  return (
    <>
      <PageTitle title="Sign in" />
      <AuthForm
        key="password"
        submit="Continue"
        onSend={async ({ email, password }) => {
          const { next } = await postFor<NextStep>("/auth/login", {
            email,
            password,
          });
          setEmail(email);
          setStep(next === "authenticator" ? next : "email_code");
        }}
      >
        <Field label="Email" name="email" type="email" autoComplete="email" />
        <Field
          label="Password"
          name="password"
          type="password"
          autoComplete="current-password"
        />
      </AuthForm>
      <div className="flex flex-wrap justify-between gap-x-6">
        <TextLink href="/forgot-password">Forgot your password?</TextLink>
        <TextLink href="/signup">Create an account</TextLink>
      </div>
    </>
  );
}

function StartAgain({ onClick }: { onClick: () => void }) {
  return (
    <Button variant="ghost" className="h-11" onClick={onClick}>
      Start again
    </Button>
  );
}
