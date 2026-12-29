"use client";

import { useState } from "react";

import {
  AuthForm,
  Field,
  PageTitle,
  TextLink,
} from "@/components/auth-form";
import { post } from "@/lib/api";

import { ResendLink } from "../activate/resend-link";

export function SignUpForm() {
  const [email, setEmail] = useState("");

  if (email) {
    return (
      <>
        <PageTitle title="Check your email">
          We sent a link to {email}. Open it to activate your account.
        </PageTitle>
        <ResendLink email={email} />
      </>
    );
  }

  return (
    <>
      <PageTitle title="Create an account">
        You can try everything in test mode straight away.
      </PageTitle>
      <AuthForm
        submit="Create account"
        onSend={async (fields) => {
          await post("/auth/sign-up", fields);
          setEmail(fields.email);
        }}
      >
        <Field
          label="Business name"
          name="business_name"
          autoComplete="organization"
          minLength={2}
          maxLength={100}
        />
        <div className="grid gap-5 sm:grid-cols-2">
          <Field
            label="First name"
            name="first_name"
            autoComplete="given-name"
            maxLength={50}
          />
          <Field
            label="Last name"
            name="last_name"
            autoComplete="family-name"
            maxLength={50}
          />
        </div>
        <Field label="Email" name="email" type="email" autoComplete="email" />
        <Field
          label="Password"
          name="password"
          type="password"
          autoComplete="new-password"
          minLength={8}
          maxLength={128}
          hint="At least 8 characters"
        />
      </AuthForm>
      <TextLink href="/login">I already have an account</TextLink>
    </>
  );
}
