"use client";

import { Copy } from "lucide-react";
import { QRCodeSVG } from "qrcode.react";
import { useState } from "react";

import { AuthForm, Field, PageTitle } from "@/components/auth-form";
import { Button } from "@/components/ui/button";
import { postFor } from "@/lib/api";
import { copyText } from "@/lib/copy-text";

export type Setup = { key: string; link: string };

/** For someone who works for us, at their first sign-in */
export function SetUpApp({
  setup,
  onDone,
  onStartAgain,
}: {
  setup: Setup;
  onDone: () => void;
  onStartAgain: () => void;
}) {
  const [codes, setCodes] = useState<string[]>([]);

  if (codes.length) return <BackupCodes codes={codes} onDone={onDone} />;

  return (
    <>
      <PageTitle title="Set up your authenticator app" isNextStep>
        You need a code from it each time you sign in. Google Authenticator,
        Microsoft Authenticator and most password managers work.
      </PageTitle>
      <div className="flex flex-col gap-2">
        <p>Scan this with the app:</p>
        {/* Always dark on white, or many phones can't read it */}
        <div className="aspect-square w-full max-w-60 self-center rounded-lg border bg-white text-teal-900">
          <QRCodeSVG
            value={setup.link}
            title="QR code for your authenticator app"
            level="M"
            marginSize={4}
            fgColor="currentColor"
            bgColor="transparent"
            className="size-full"
          />
        </div>
        <a
          href={setup.link}
          className="flex min-h-11 items-center text-sm font-medium underline underline-offset-4"
        >
          Is the app on this device? Open it here
        </a>
        <p className="text-sm">
          Or type this key into the app:{" "}
          <span className="font-mono font-medium select-all wrap-anywhere">
            {setup.key.match(/.{1,4}/g)?.join(" ")}
          </span>
        </p>
      </div>
      <AuthForm
        key="first-code"
        submit="Finish"
        onSend={async ({ code }) => {
          const { backup_codes } = await postFor<{ backup_codes: string[] }>(
            "/auth/authenticator/confirm",
            { code },
          );
          setCodes(backup_codes);
        }}
      >
        <Field
          label="Code from the app"
          name="code"
          inputMode="numeric"
          autoComplete="one-time-code"
          pattern="[0-9]{3} ?[0-9]{3}"
          title="The 6 numbers in the app"
          maxLength={7}
        />
      </AuthForm>
      <Button variant="ghost" className="h-11" onClick={onStartAgain}>
        Start again
      </Button>
    </>
  );
}

function BackupCodes({
  codes,
  onDone,
}: {
  codes: string[];
  onDone: () => void;
}) {
  const [message, setMessage] = useState("");
  return (
    <>
      <PageTitle title="Save your backup codes" isNextStep>
        Each one signs you in once if you lose your phone. Keep them somewhere
        safe. We can&apos;t show them again.
      </PageTitle>
      <ul className="grid grid-cols-2 gap-x-6 gap-y-2 rounded-lg border p-4 font-mono">
        {codes.map((code) => (
          <li key={code}>{code}</li>
        ))}
      </ul>
      <Button
        variant="outline"
        className="h-11 gap-2"
        onClick={async () => {
          setMessage("");
          setMessage(
            (await copyText(codes.join("\n")))
              ? "Codes copied."
              : "We couldn't copy them. Write them down instead.",
          );
        }}
      >
        <Copy aria-hidden="true" />
        Copy codes
      </Button>
      <p role="status" className="min-h-6 text-sm">
        {message}
      </p>
      <Button className="h-11" onClick={onDone}>
        I&apos;ve saved them
      </Button>
    </>
  );
}
