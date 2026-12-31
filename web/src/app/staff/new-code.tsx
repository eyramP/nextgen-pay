import { Field } from "@/components/auth-form";

/** For what needs more than being signed in */
export function NewCodeField({
  isFirst = true,
}: {
  /** In its form, so typing starts here */
  isFirst?: boolean;
}) {
  return (
    <Field
      label="Code from your authenticator app"
      name="code"
      hint="Open the app on your phone, such as Google Authenticator, and enter its 6 digits for your staff email. Backup codes don't work here."
      inputMode="numeric"
      autoComplete="one-time-code"
      maxLength={20}
      autoFocus={isFirst}
    />
  );
}
