"use client";

import { useState } from "react";

import {
  AuthForm,
  Field,
  linkToken,
  PageTitle,
  TextLink,
} from "@/components/auth-form";
import { post } from "@/lib/api";

export function ResetPasswordForm() {
  const [done, setDone] = useState("");
  return (
    <>
      <PageTitle title={done ? "Password changed" : "Choose a new password"}>
        {done
          ? "Every device was signed out. Sign in with your new password."
          : "This signs you out on every device."}
      </PageTitle>
      {done ? (
        <TextLink href="/login">Go to sign in</TextLink>
      ) : (
        <>
          <AuthForm
            submit="Change password"
            onSend={async ({ new_password }) =>
              setDone(
                await post("/auth/reset-password", {
                  token: linkToken(),
                  new_password,
                }),
              )
            }
          >
            <Field
              label="New password"
              name="new_password"
              type="password"
              autoComplete="new-password"
              minLength={8}
              maxLength={128}
              hint="At least 8 characters"
            />
          </AuthForm>
          <TextLink href="/forgot-password">Ask for a new link</TextLink>
        </>
      )}
    </>
  );
}
