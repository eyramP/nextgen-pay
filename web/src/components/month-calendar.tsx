import { cn } from "cn";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** This month, one box for each day. Ghana keeps UTC all year. */
export function MonthCalendar({ today }: { today: Date }) {
  const year = today.getUTCFullYear();
  const month = today.getUTCMonth();
  const date = today.getUTCDate();
  const days = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  const blanks = (new Date(Date.UTC(year, month, 1)).getUTCDay() + 6) % 7;
  const name = today.toLocaleDateString("en-GB", {
    month: "long",
    timeZone: "UTC",
  });

  return (
    <div className="flex flex-col gap-4 rounded-md bg-card p-4 text-card-foreground sm:p-6">
      <h3 className="text-3xl leading-none font-extrabold sm:text-4xl">{name}</h3>
      <div>
        <div
          aria-hidden="true"
          className="mb-1.5 grid grid-cols-7 gap-1.5 text-center text-sm text-muted-foreground"
        >
          {WEEKDAYS.map((day) => (
            <span key={day}>{day}</span>
          ))}
        </div>
        <ol className="grid grid-cols-7 gap-1.5">
          {Array.from({ length: days }, (_, i) => i + 1).map((day) => (
            <li
              key={day}
              aria-current={day === date ? "date" : undefined}
              style={day === 1 ? { gridColumnStart: blanks + 1 } : undefined}
              className={cn(
                "flex h-10 items-center justify-center rounded-sm border-[1.5px] text-sm font-semibold text-muted-foreground sm:h-14 sm:items-start sm:justify-start sm:px-2 sm:py-1",
                day > date ? "border-dashed border-border" : "border-border bg-background",
                day === date &&
                  "outline-3 outline-offset-2 outline-foreground",
              )}
            >
              {day}
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}
