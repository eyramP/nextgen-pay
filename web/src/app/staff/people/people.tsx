"use client";

import { useState } from "react";

import { AuthForm, Field } from "@/components/auth-form";
import { Dialog } from "@/components/dialog";
import { Button } from "@/components/ui/button";
import { postSignedIn } from "@/lib/api";
import {
  PEOPLE_PATH,
  STAFF_ROLES,
  type Person,
  type StaffRole,
} from "@/lib/staff";

import { useDone } from "../done";
import { NewCodeField } from "../new-code";
import { ReasonField, typedReason } from "../reason";

type Open =
  { what: "add" } | { what: "role" | "remove" | "phone"; person: Person };

const ACTIONS = [
  { what: "role", name: "Change role" },
  { what: "phone", name: "Lost phone" },
  { what: "remove", name: "Remove" },
] as const;

/** Who works for us. Each change works at once, and takes a new code */
export function People({ people, me }: { people: Person[]; me: string }) {
  const { say, clear, line } = useDone();
  const [open, setOpen] = useState<Open | null>(null);
  const close = () => setOpen(null);
  const show = (open: Open) => () => {
    clear();
    setOpen(open);
  };

  async function send(path: string, body: object, done: string) {
    await postSignedIn(`${PEOPLE_PATH}${path}`, body);
    say(done, close);
  }

  return (
    <>
      {line}
      <Button className="h-11 self-start px-4" onClick={show({ what: "add" })}>
        Add a colleague
      </Button>
      <ul className="divide-y border-y">
        {people.map((person) => (
          <li
            key={person.id}
            className="grid items-center gap-x-6 gap-y-1 py-3 lg:min-h-17 lg:grid-cols-[2fr_7rem_11rem_22rem]"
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
            {person.id !== me && (
              <div className="mt-2 flex flex-wrap gap-2 lg:mt-0 lg:justify-end">
                {ACTIONS.filter(
                  ({ what }) => what !== "phone" || person.has_authenticator,
                ).map(({ what, name }) => (
                  <Button
                    key={what}
                    variant="outline"
                    className="h-11 px-3"
                    aria-label={`${name}: ${person.name}`}
                    onClick={show({ what, person })}
                  >
                    {name}
                  </Button>
                ))}
              </div>
            )}
          </li>
        ))}
      </ul>
      {open && (
        <Dialog title={titleOf(open)} onClose={close}>
          {/* Two colleagues can have the same name */}
          {open.what !== "add" && (
            <p className="font-medium wrap-anywhere">{open.person.email}</p>
          )}
          <OpenForm open={open} send={send} />
          <Button variant="ghost" className="h-11" onClick={close}>
            Cancel
          </Button>
        </Dialog>
      )}
    </>
  );
}

function titleOf(open: Open): string {
  if (open.what === "add") return "Add a colleague";
  const { name } = open.person;
  if (open.what === "role") return `Another role for ${name}`;
  return open.what === "remove"
    ? `Remove ${name}?`
    : `Reset the authenticator app of ${name}?`;
}

function OpenForm({
  open,
  send,
}: {
  open: Open;
  send: (path: string, body: object, done: string) => Promise<void>;
}) {
  if (open.what === "add") {
    return (
      <AuthForm
        submit="Add them"
        onSend={(fields) => {
          const { email, first_name, last_name, role, code } = fields;
          return send(
            "",
            {
              email,
              first_name,
              last_name,
              role,
              code,
              reason: typedReason(fields),
            },
            `${first_name} ${last_name} was added, and gets an email.`,
          );
        }}
      >
        <Field
          label="Email"
          name="email"
          type="email"
          hint="They get a link here to choose a password. It can't be in a shop's team."
          autoComplete="off"
          maxLength={255}
          autoFocus
        />
        <Field
          label="First name"
          name="first_name"
          autoComplete="off"
          maxLength={50}
        />
        <Field
          label="Last name"
          name="last_name"
          autoComplete="off"
          maxLength={50}
        />
        <Roles />
        <WhyField />
        <NewCodeField isFirst={false} />
      </AuthForm>
    );
  }
  const { id, name, role } = open.person;
  if (open.what === "role") {
    return (
      <AuthForm
        submit="Change the role"
        onSend={(fields) =>
          send(
            `/${id}/role`,
            {
              role: fields.role,
              code: fields.code,
              reason: typedReason(fields),
            },
            `${name} is now ${fields.role}.`,
          )
        }
      >
        <p>It works at once. What they asked for and may no longer do ends.</p>
        <Roles now={role} />
        <WhyField />
        <NewCodeField isFirst={false} />
      </AuthForm>
    );
  }
  if (open.what === "remove") {
    return (
      <AuthForm
        submit="Remove them"
        onSend={({ code }) =>
          send(`/${id}/remove`, { code }, `${name} was removed.`)
        }
      >
        <p>
          It works at once. They&apos;re signed out everywhere, and what they
          asked for or approved and isn&apos;t done yet ends. What they did
          stays in the log.
        </p>
        <NewCodeField />
      </AuthForm>
    );
  }
  return (
    <AuthForm
      submit="Reset their app"
      onSend={({ code }) =>
        send(
          `/${id}/authenticator/reset`,
          { code },
          `The authenticator app of ${name} was reset.`,
        )
      }
    >
      <p>
        Only after you&apos;ve spoken to them, so you know it&apos;s really
        them. They&apos;re signed out everywhere and get an email. They set the
        app up again when they next sign in.
      </p>
      <NewCodeField />
    </AuthForm>
  );
}

const WhyField = () => (
  <ReasonField label="Reason" hint="It's kept in the log." />
);

/** Without the one they have now */
function Roles({ now }: { now?: StaffRole }) {
  const roles = Object.entries(STAFF_ROLES).filter(([role]) => role !== now);
  return (
    <fieldset>
      <legend className="mb-2 text-sm font-medium">
        {now ? `New role, now ${now}` : "Role"}
      </legend>
      <div className="flex flex-col gap-2">
        {roles.map(([role, what]) => (
          <label
            key={role}
            className="flex min-h-14 cursor-pointer items-center gap-3 rounded-lg border border-input px-3 py-2 has-checked:border-primary has-focus-visible:ring-3 has-focus-visible:ring-ring/50"
          >
            <input
              type="radio"
              name="role"
              value={role}
              required
              className="size-5 shrink-0 accent-primary"
            />
            <span className="min-w-0">
              <span className="block font-medium first-letter:uppercase">
                {role}
              </span>
              <span className="block text-sm text-muted-foreground">
                {what}
              </span>
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
