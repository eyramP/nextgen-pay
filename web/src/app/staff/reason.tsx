import { TextArea } from "@/components/text-area";
import { ApiError } from "@/lib/api";

const LONGEST = 500;
const SHORTEST = 3;

/** Why someone does something. It ends up in the log too */
export function ReasonField({ label, hint }: { label: string; hint: string }) {
  return (
    <TextArea
      label={label}
      hint={hint}
      name="reason"
      minLength={SHORTEST}
      maxLength={LONGEST}
    />
  );
}

/** Spaces count in the browser's own check, and not in the API's */
export function typedReason({ reason }: Record<string, string>): string {
  const text = reason.trim();
  if (text.length < SHORTEST) throw new ApiError("Write a reason first.");
  return text;
}
