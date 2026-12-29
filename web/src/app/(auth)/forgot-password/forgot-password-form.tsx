"use client";

import { useState } from "react";

import {
  AuthForm,
  Field,
  PageTitle,
  TextLink,
} from "@/components/auth-form";
import { post } from "@/lib/api";

export function ForgotPasswordForm() {
  const [sent, setSent] = useState("");
  return (
    <>
      <PageTitle title={sent ? "Check your email" : "Reset your password"}>
        {sent ? `${sent}.` : "We'll email you a link to choose a new one."}
      </PageTitle>
      {!sent && (
        <AuthForm
          submit="Send the link"
          onSend={async ({ email }) =>
            setSent(await post("/auth/forgot-password", { email }))
          }
        >
          <Field label="Email" name="email" type="email" autoComplete="email" />
        </AuthForm>
      )}
      <TextLink href="/login">Back to sign in</TextLink>
    </>
  );
}
