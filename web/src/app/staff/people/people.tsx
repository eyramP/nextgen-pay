"use client";

import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { flushSync } from "react-dom";

import { AuthForm, Field } from "@/components/auth-form";
import { Dialog } from "@/components/dialog";
import { Button } from "@/components/ui/button";
import { postSignedIn } from "@/lib/api";
import type { Person } from "@/lib/staff";

export function People({ people, me }: { people: Person[]; me: string }) {
  const router = useRouter();
  const [resetting, setResetting] = useState<Person | null>(null);
  const [done, setDone] = useState("");
  const message = useRef<HTMLParagraphElement>(null);

  return (
    <>
      <p
        ref={message}
        role="status"
        tabIndex={-1}
        className="font-medium outline-none empty:hidden"
      >
        {done}
      </p>
      <ul className="divide-y border-y">
        {people.map((person) => (
          <li
            key={person.id}
            className="grid items-center gap-x-6 gap-y-1 py-3 sm:min-h-17 sm:grid-cols-[2fr_1fr_1fr_11rem]"
          >
            <div className="min-w-0">
              <p className="font-medium wrap-anywhere">
                {person.name}
                {person.id === me && " (you)"}
              </p>
              <p className="text-sm text-muted-foreground wrap-anywhere">
                {person.email}
              </p>
            </div>
            <p className="first-letter:uppercase">{person.role}</p>
            <p className="text-sm text-muted-foreground">
              {person.has_authenticator
                ? "Authenticator set up"
                : "No authenticator yet"}
            </p>
            {person.has_authenticator && person.id !== me && (
              <Button
                variant="outline"
                className="mt-2 h-11 justify-self-start px-4 sm:mt-0 sm:justify-self-end"
                aria-label={`Lost phone: ${person.name}`}
                onClick={() => {
                  setDone("");
                  setResetting(person);
                }}
              >
                Lost phone
              </Button>
            )}
          </li>
        ))}
      </ul>
      {resetting && (
        <Dialog
          title={`Reset the authenticator app of ${resetting.name}?`}
          onClose={() => setResetting(null)}
        >
          <p>
            Only after you&apos;ve spoken to them, so you know it&apos;s really
            them. They&apos;re signed out everywhere and get an email. They set
            the app up again when they next sign in.
          </p>
          <AuthForm
            submit="Reset their app"
            onSend={async ({ code }) => {
              await postSignedIn(
                `/staff/people/${resetting.id}/authenticator/reset`,
                { code },
              );
              flushSync(() => {
                setResetting(null);
                setDone(
                  `The authenticator app of ${resetting.name} was reset.`,
                );
              });
              // Their button is about to go
              message.current?.focus();
              router.refresh();
            }}
          >
            <Field
              label="Code from your own app"
              name="code"
              hint="A new one. Backup codes don't work here."
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={20}
              autoFocus
            />
          </AuthForm>
          <Button
            variant="ghost"
            className="h-11"
            onClick={() => setResetting(null)}
          >
            Cancel
          </Button>
        </Dialog>
      )}
    </>
  );
}
