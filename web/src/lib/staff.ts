import type { Me } from "./session";

export type Person = {
  id: string;
  name: string;
  email: string;
  role: NonNullable<Me["staff_role"]>;
  has_authenticator: boolean;
};

export const PEOPLE_PATH = "/staff/people";

export type LogLine = {
  id: number;
  at: string;
  event: string;
  /** Null when it was done with a command on the server */
  by: string | null;
  about: string | null;
};

export type LogPage = { lines: LogLine[]; next: number | null };

export const EVENTS: Record<string, string> = {
  signed_in: "Signed in",
  signed_in_with_backup_code: "Signed in with a backup code",
  password_failed: "Entered a wrong password",
  code_failed: "Entered a wrong code",
  authenticator_set_up: "Set up their authenticator app",
  authenticator_reset: "Reset an authenticator app",
};

export type LogFilters = {
  person: string;
  event: string;
  first_day: string;
  last_day: string;
};

export function activityPath(
  filters?: LogFilters,
  before?: number | null,
): string {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries({ ...filters, before })) {
    if (value) query.set(name, String(value));
  }
  return `/staff/activity?${query}`;
}
