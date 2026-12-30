"use client";

import Link from "next/link";
import { useId, useRef, useState, type ComponentProps, type ReactNode } from "react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError } from "@/lib/api";

// One function for every render, or it would take the focus back while someone types
const focus = (heading: HTMLHeadingElement | null) => heading?.focus();

export function PageTitle({
  title,
  isNextStep = false,
  children,
}: {
  title: string;
  /** The step before it is gone, and the focus with it, so this takes it */
  isNextStep?: boolean;
  children?: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-2">
      <h1
        ref={isNextStep ? focus : undefined}
        tabIndex={isNextStep ? -1 : undefined}
        className="text-3xl font-extrabold tracking-tight wrap-anywhere outline-none"
      >
        {title}
      </h1>
      {children && <p className="text-muted-foreground">{children}</p>}
    </div>
  );
}

export function TextLink(props: ComponentProps<typeof Link>) {
  return (
    <Link
      {...props}
      className="inline-flex min-h-11 items-center text-sm font-medium underline underline-offset-4"
    />
  );
}

export function Field({
  label,
  hint,
  ...props
}: ComponentProps<"input"> & { label: string; hint?: string }) {
  const id = useId();
  return (
    <div className="flex flex-col gap-2">
      <Label htmlFor={id}>{label}</Label>
      <Input
        id={id}
        required
        className="h-11"
        aria-describedby={hint ? `${id}-hint` : undefined}
        {...props}
      />
      {hint && (
        <p id={`${id}-hint`} className="text-sm text-muted-foreground">
          {hint}
        </p>
      )}
    </div>
  );
}

/** Sends its fields to onSend, and shows any error the API explains. */
export function AuthForm({
  submit,
  variant,
  onSend,
  children,
}: {
  submit: string;
  variant?: ComponentProps<typeof Button>["variant"];
  onSend: (fields: Record<string, string>) => Promise<void>;
  children?: ReactNode;
}) {
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  // The button is only disabled at the next render, too late for a quick second tap
  const busy = useRef(false);

  async function send(form: HTMLFormElement) {
    if (busy.current) return;
    busy.current = true;
    setError("");
    setSending(true);
    try {
      await onSend(
        Object.fromEntries(new FormData(form)) as Record<string, string>,
      );
    } catch (e) {
      if (!(e instanceof ApiError)) throw e;
      setError(e.message);
    } finally {
      busy.current = false;
      setSending(false);
    }
  }

  return (
    <form
      // POST, so a click before the page is ready never puts fields in the address
      method="post"
      className="flex flex-col gap-5"
      onSubmit={(event) => {
        event.preventDefault();
        void send(event.currentTarget);
      }}
    >
      {children}
      {error && (
        <Alert variant="destructive">
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}
      <Button
        type="submit"
        variant={variant}
        disabled={sending}
        className="h-11"
      >
        {sending ? "Please wait…" : submit}
      </Button>
    </form>
  );
}

/** The token from an emailed link. It sits after the #, so servers never see it. */
export function linkToken(): string {
  const token = new URLSearchParams(window.location.hash.slice(1)).get("token");
  if (!token) {
    throw new ApiError("This link is incomplete. Open it from the email again.");
  }
  return token;
}
