"use client";

import { useState } from "react";

import { AuthForm } from "@/components/auth-form";
import { post } from "@/lib/api";

export function ResendLink({ email }: { email: string }) {
  const [sent, setSent] = useState("");
  if (sent) return <p role="status">{sent}.</p>;
  return (
    <AuthForm
      submit="Send the link again"
      onSend={async () =>
        setSent(await post("/auth/resend-activation", { email }))
      }
    />
  );
}
