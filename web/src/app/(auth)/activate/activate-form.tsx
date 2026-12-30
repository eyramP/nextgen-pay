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

export function ActivateForm() {
  const [done, setDone] = useState("");

  if (done) {
    return (
      <>
        <PageTitle title="Done">{done}.</PageTitle>
        <TextLink href="/login">Go to sign in</TextLink>
      </>
    );
  }

  return (
    <>
      <PageTitle title="Activate your account">
        One tap and you can sign in.
      </PageTitle>
      {/* A button, because some email apps open links on their own */}
      <AuthForm
        submit="Activate my account"
        onSend={async () =>
          setDone(await post("/auth/activate", { token: linkToken() }))
        }
      />
      <details>
        <summary className="flex min-h-11 cursor-pointer items-center text-sm underline underline-offset-4">
          The link doesn&apos;t work
        </summary>
        <div className="pt-3">
          <AuthForm
            submit="Send a new link"
            onSend={async ({ email }) =>
              setDone(await post("/auth/resend-activation", { email }))
            }
          >
            <Field
              label="Email"
              name="email"
              type="email"
              autoComplete="email"
            />
          </AuthForm>
        </div>
      </details>
    </>
  );
}
