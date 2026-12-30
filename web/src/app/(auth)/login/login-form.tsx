"use client";

import { useState } from "react";

import { AuthForm, Field, PageTitle, TextLink } from "@/components/auth-form";
import { Button } from "@/components/ui/button";
import { pageAfterSignIn } from "@/lib/after-sign-in";
import { post } from "@/lib/api";

export function LoginForm() {
  const [email, setEmail] = useState("");

  if (email) {
    return (
      <>
        <PageTitle title="Check your email">
          Enter the 6-digit code we sent to {email}.
        </PageTitle>
        <AuthForm
          key="code"
          submit="Sign in"
          onSend={async ({ otp }) => {
            await post("/auth/login/verify", { email, otp });
            // A full page load, so nothing from this form stays in memory
            window.location.assign(
              pageAfterSignIn(window.location.search, window.location.origin),
            );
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
        <Button variant="ghost" className="h-11" onClick={() => setEmail("")}>
          Start again
        </Button>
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
          await post("/auth/login", { email, password });
          setEmail(email);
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
