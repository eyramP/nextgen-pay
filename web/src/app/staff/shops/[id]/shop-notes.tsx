"use client";

import { useRef, useState } from "react";

import { AuthForm } from "@/components/auth-form";
import { TextArea } from "@/components/text-area";
import { ApiError, postSignedIn } from "@/lib/api";
import type { Note, Notes } from "@/lib/staff";
import { dateAndTime } from "@/lib/time";

import { Section } from "./lists";
import { PagedList } from "./paged-list";

const LONGEST = 1000;

export function ShopNotes({ path, first }: { path: string; first: Notes }) {
  const field = useRef<HTMLTextAreaElement>(null);
  const [added, setAdded] = useState<Note[]>([]);
  const [saved, setSaved] = useState(false);

  return (
    <Section title="Notes">
      <div className="max-w-xl">
        <AuthForm
          submit="Save note"
          variant="outline"
          onSend={async (fields) => {
            setSaved(false);
            const text = fields.text.trim();
            if (!text) throw new ApiError("Write something first.");
            const note = await postSignedIn<Note>(path, { text });
            setAdded((before) => [note, ...before]);
            setSaved(true);
            if (field.current) {
              field.current.value = "";
              field.current.focus();
            }
          }}
        >
          <TextArea
            label="New note for colleagues"
            hint="The shop never sees it. A note can't be changed or removed, so leave out phone numbers, account numbers and codes."
            ref={field}
            name="text"
            maxLength={LONGEST}
          />
        </AuthForm>
      </div>
      <p role="status" className="font-medium empty:hidden">
        {saved && "Your note was saved."}
      </p>
      <PagedList<Notes, Note>
        path={path}
        first={first}
        added={added}
        itemsOf={(page) => page.notes}
        empty="No notes yet."
      >
        {({ text, by, at }) => (
          <div className="flex flex-col gap-1">
            <p className="max-w-prose whitespace-pre-line wrap-anywhere">
              {text}
            </p>
            <p className="text-sm text-muted-foreground">
              {by}, <time dateTime={at}>{dateAndTime(at)}</time>
            </p>
          </div>
        )}
      </PagedList>
    </Section>
  );
}
