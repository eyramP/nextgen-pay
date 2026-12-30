"use client";

import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { AuthForm, Field } from "@/components/auth-form";
import { ApiError, postSignedIn } from "@/lib/api";
import { newKey } from "@/lib/checkout";
import { MAX_FILE_SIZE, type Business, type Papers } from "@/lib/papers";
import { dateAndTime } from "@/lib/time";

import { StepTitle } from "../step-title";

// A large photo can take minutes on a slow connection
const TIMEOUT_MS = 5 * 60_000;

/** The numbers and certificate that show a business is registered */
export function SendPapers({
  path,
  papers,
}: {
  path: string;
  papers: Papers | null;
}) {
  const router = useRouter();
  // Shown at once, until the page has caught up
  const [justSent, setJustSent] = useState<Papers | null>(null);
  // The same key for the same papers, so sending them again after a lost reply counts once
  const tried = useRef({ what: "", key: "" });
  const sent =
    justSent &&
    (!papers || new Date(papers.sent_at) < new Date(justSent.sent_at))
      ? justSent
      : papers;

  if (sent && sent.status !== "refused") {
    return <Sent papers={sent} isNew={justSent !== null} />;
  }

  async function send(fields: Record<string, string>) {
    const { registration_number, tin } = fields;
    const file = fields.certificate as unknown as File;
    if (file.size > MAX_FILE_SIZE) {
      throw new ApiError(
        "This file is larger than 5 MB. Take a smaller photo, or save it as a PDF.",
      );
    }
    const what = JSON.stringify([
      registration_number,
      tin,
      file.name,
      file.size,
      file.lastModified,
    ]);
    if (tried.current.what !== what) tried.current = { what, key: newKey() };
    const certificate = await inBase64(file);
    try {
      const business = await postSignedIn<Business>(
        path,
        { registration_number, tin, certificate },
        { "Idempotency-Key": tried.current.key },
        TIMEOUT_MS,
      );
      setJustSent(business.papers);
      // If these are refused, the same ones can be sent once more
      tried.current = { what: "", key: "" };
    } catch (e) {
      // Sent from another tab, or no longer the owner
      if (e instanceof ApiError && [403, 404, 409].includes(e.status)) {
        router.refresh();
      }
      throw e;
    }
  }

  return (
    <>
      {sent ? (
        <div className="flex flex-col gap-2 rounded-lg border border-input p-5">
          <h3 className="text-xl font-bold">
            We couldn&apos;t approve your business
          </h3>
          <p className="whitespace-pre-line wrap-anywhere">
            Why: {sent.reason}
          </p>
          <p>Please send everything again.</p>
        </div>
      ) : (
        <p>
          Show us that your business is registered. Once we&apos;ve checked it,
          you can take larger payments.
        </p>
      )}
      <AuthForm submit="Send for checking" onSend={send}>
        <Field
          label="Registration number"
          name="registration_number"
          hint="On your certificate, like CS123456789"
          autoComplete="off"
          autoCapitalize="characters"
          spellCheck={false}
          maxLength={40}
        />
        <Field
          label="TIN"
          name="tin"
          hint="Like C0001234567, or your Ghana Card number"
          autoComplete="off"
          autoCapitalize="characters"
          spellCheck={false}
          maxLength={30}
        />
        <Field
          label="Certificate"
          name="certificate"
          type="file"
          // An iPhone turns its own kind of photo into a JPG for this
          accept="image/jpeg,image/png,application/pdf"
          hint="A clear photo or a PDF, up to 5 MB"
          className="h-auto cursor-pointer py-1.5 file:mr-3 file:h-8 file:cursor-pointer file:rounded-md file:bg-muted file:px-3"
        />
        <p className="text-sm text-muted-foreground">
          We store them encrypted. Only the people who check businesses can open
          them.
        </p>
      </AuthForm>
    </>
  );
}

function Sent({ papers, isNew }: { papers: Papers; isNew: boolean }) {
  // Only after sending, when the form and its button are gone
  const Title = isNew ? StepTitle : "h3";
  return (
    <div className="flex flex-col gap-2 rounded-lg bg-card p-5 text-card-foreground">
      <Title className="text-xl font-bold outline-none">
        {papers.status === "approved"
          ? "Your business is approved"
          : "We are checking your papers"}
      </Title>
      <p>
        {papers.status === "approved"
          ? "You can take larger payments now. We no longer hold back a part of new ones."
          : "You don't have to do anything. You can keep taking payments."}
      </p>
      <p className="text-sm text-muted-foreground">
        Sent on{" "}
        <time dateTime={papers.sent_at}>{dateAndTime(papers.sent_at)}</time>
      </p>
    </div>
  );
}

/** The file as text, so it is in the same request as the numbers */
function inBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] ?? "");
    reader.onerror = () =>
      reject(
        new ApiError("We couldn't open this file. Please choose it again."),
      );
    reader.readAsDataURL(file);
  });
}
