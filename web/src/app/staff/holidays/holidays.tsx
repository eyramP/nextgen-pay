"use client";

import { useState } from "react";

import { AuthForm, Field } from "@/components/auth-form";
import { Dialog } from "@/components/dialog";
import { Button } from "@/components/ui/button";
import { postSignedIn } from "@/lib/api";
import { HOLIDAYS_PATH, type Holiday, type YearOfHolidays } from "@/lib/staff";
import { dateAndTime, weekdayAndDate } from "@/lib/time";

import { useDone } from "../done";

type Open =
  { what: "add" | "confirm" } | { what: "rename" | "remove"; holiday: Holiday };

/** The days of one year on which no payouts go out, and changing them */
export function Holidays({ found }: { found: YearOfHolidays }) {
  const { year, days, confirmed_at, confirmed_by } = found;
  const { say, clear, line } = useDone();
  const [open, setOpen] = useState<Open | null>(null);
  const close = () => setOpen(null);
  const show = (open: Open) => () => {
    clear();
    setOpen(open);
  };
  // Written like 2027-01-31, so they compare as text
  const first = [found.first_change, `${year}-01-01`].sort()[1];
  const last = [found.last_change, `${year}-12-31`].sort()[0];
  const canChange = first <= last;

  async function send(path: string, body: object, done: string) {
    await postSignedIn(`${HOLIDAYS_PATH}${path}`, body);
    say(done, close);
  }

  return (
    <div className="flex max-w-2xl flex-col gap-5">
      {line}
      <div>
        <h2 className="text-xl font-bold">
          {confirmed_at ? "Confirmed" : "Expected, not confirmed yet"}
        </h2>
        <p>
          {confirmed_at
            ? `${confirmed_by} compared this list with the government's on ${dateAndTime(confirmed_at)}.`
            : "Compare this list with what the government announced. Days that depend on the moon often move."}
        </p>
      </div>
      {days.length ? (
        <ul className="divide-y border-y">
          {days.map((holiday) => (
            <li
              key={holiday.day}
              className="flex flex-wrap items-center justify-between gap-x-4 gap-y-2 py-3"
            >
              <div className="min-w-0">
                <time
                  dateTime={holiday.day}
                  className="block text-sm text-muted-foreground"
                >
                  {weekdayAndDate(holiday.day)}
                </time>
                <span className="font-medium wrap-anywhere">
                  {holiday.name}
                </span>
              </div>
              {holiday.can_change && (
                <div className="flex gap-2">
                  {(["rename", "remove"] as const).map((what) => (
                    <Button
                      key={what}
                      variant="outline"
                      className="h-11 px-4 capitalize"
                      aria-label={`${what === "rename" ? "Rename" : "Remove"} ${holiday.name}, ${weekdayAndDate(holiday.day)}`}
                      onClick={show({ what, holiday })}
                    >
                      {what}
                    </Button>
                  ))}
                </div>
              )}
            </li>
          ))}
        </ul>
      ) : (
        <p>
          There are no holidays in {year} yet, so payouts would go out on every
          working day.
        </p>
      )}
      {canChange && (
        <>
          <div className="flex flex-wrap gap-3">
            {!confirmed_at && days.length > 0 && (
              <Button className="h-11 px-4" onClick={show({ what: "confirm" })}>
                Confirm {year}
              </Button>
            )}
            <Button
              variant="outline"
              className="h-11 px-4"
              onClick={show({ what: "add" })}
            >
              Add a holiday
            </Button>
          </div>
          <p className="text-sm text-muted-foreground">
            Only days from tomorrow on can change. Shops see their new payout
            day at once.
          </p>
        </>
      )}

      {open && (
        <Dialog title={titleOf(open, year)} onClose={close}>
          {open.what === "add" && (
            <AuthForm
              submit="Add this day"
              onSend={({ day, name }) =>
                send(
                  "",
                  { day, name },
                  `${weekdayAndDate(day)} was added. No payouts go out then.`,
                )
              }
            >
              <Field
                label="Day"
                name="day"
                type="date"
                min={first}
                max={last}
                autoFocus
              />
              <NameField />
            </AuthForm>
          )}
          {open.what === "rename" && (
            <AuthForm
              submit="Save the name"
              onSend={({ name }) =>
                send(
                  `/${open.holiday.day}/rename`,
                  { name },
                  "The name was changed.",
                )
              }
            >
              <p>{weekdayAndDate(open.holiday.day)}</p>
              <NameField name={open.holiday.name} />
            </AuthForm>
          )}
          {open.what === "remove" && (
            <AuthForm
              submit="Remove this day"
              onSend={() =>
                send(
                  `/${open.holiday.day}/remove`,
                  {},
                  `${open.holiday.name} was removed.`,
                )
              }
            >
              <p>
                Payouts go out on {weekdayAndDate(open.holiday.day)}, unless it
                is a weekend.
              </p>
            </AuthForm>
          )}
          {open.what === "confirm" && (
            <AuthForm
              submit={`Confirm ${year}`}
              onSend={() =>
                send(
                  `/years/${year}/confirm`,
                  { days: days.map(({ day }) => day) },
                  `The holidays of ${year} are confirmed.`,
                )
              }
            >
              <p>
                You compared all {days.length} days with the government&apos;s
                list. The list can still change afterwards.
              </p>
            </AuthForm>
          )}
          <Button variant="ghost" className="h-11" onClick={close}>
            Cancel
          </Button>
        </Dialog>
      )}
    </div>
  );
}

function titleOf(open: Open, year: number): string {
  if (open.what === "rename") return "Rename this holiday";
  if (open.what === "remove") return `Remove ${open.holiday.name}?`;
  return open.what === "add"
    ? `Add a holiday in ${year}`
    : `Confirm the holidays of ${year}?`;
}

const NameField = ({ name }: { name?: string }) => (
  <Field
    label="Name"
    name="name"
    defaultValue={name}
    minLength={2}
    maxLength={100}
    autoComplete="off"
    autoFocus={name !== undefined}
  />
);
