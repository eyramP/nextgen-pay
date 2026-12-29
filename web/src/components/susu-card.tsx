import { cn } from "cn";

/* How full a day is, from nothing to a great day */
const LEVELS = [
  "border-border bg-background",
  "border-teal-600 bg-teal-200 dark:border-teal-500 dark:bg-teal-600",
  "border-teal-600 bg-teal-400 dark:border-teal-400",
  "border-teal-600 bg-teal-600 dark:border-teal-100 dark:bg-teal-100",
];

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** Rows of filled days, as on a susu collector's card. Decoration only. */
export function SusuPattern({
  levels,
  className,
}: {
  levels: string;
  className?: string;
}) {
  return (
    <div aria-hidden="true" className={cn("grid grid-cols-7 gap-1.5", className)}>
      {[...levels].map((level, i) => (
        <div
          key={i}
          className={cn("rounded-sm border-[1.5px]", LEVELS[Number(level)])}
        />
      ))}
    </div>
  );
}

/** This month, one box for each day. Ghana keeps UTC all year. */
export function MonthCard({ today }: { today: Date }) {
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
                day > date ? "border-dashed border-border" : LEVELS[0],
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
