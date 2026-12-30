import { cn } from "cn";
import { ChevronLeft, ChevronRight } from "lucide-react";

import { Button } from "@/components/ui/button";
import { cedis } from "@/lib/money";
import type { Home } from "@/lib/payments";
import { monthAndYear, monthsFrom, weekdayAndDate } from "@/lib/time";

const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

// From a day without sales to the shop's best day
const SHADES = [
  "bg-background",
  "bg-teal-100 text-teal-900 dark:bg-teal-700 dark:text-white",
  "bg-teal-300 text-teal-900 dark:bg-teal-500 dark:text-white",
  "bg-teal-600 text-white dark:bg-teal-100 dark:text-teal-900",
];

function Arrow({
  to,
  label,
  onChoose,
}: {
  /** Null at the first or last month. Not disabled, or the keyboard loses its place */
  to: string | null;
  label: string;
  onChoose: (month: string) => void;
}) {
  const Icon = label === "Previous month" ? ChevronLeft : ChevronRight;
  return (
    <Button
      variant="outline"
      className="size-11 aria-disabled:cursor-default aria-disabled:opacity-40"
      aria-label={label}
      aria-disabled={!to}
      onClick={() => to && onChoose(to)}
    >
      <Icon aria-hidden="true" />
    </Button>
  );
}

/** One month, each day shaded by its sales. Pressing a day shows that day. */
export function SalesCalendar({
  home,
  chosen,
  onChoose,
  month: asked,
  onChooseMonth,
}: {
  home: Home;
  chosen: string;
  onChoose: (day: string) => void;
  /** The month that was asked for. Home still has the one before while it loads */
  month: string;
  onChooseMonth: (month: string) => void;
}) {
  const sales = new Map(home.days.map(({ day, total }) => [day, total]));
  const best = Math.max(0, ...sales.values());
  const shade = (total: number) =>
    total && Math.ceil((total / best) * (SHADES.length - 1));

  const [year, month] = home.month.split("-").map(Number);
  const length = new Date(Date.UTC(year, month, 0)).getUTCDate();
  const firstColumn = ((new Date(home.month).getUTCDay() + 6) % 7) + 1;
  const days = Array.from(
    { length },
    (_, i) => home.month.slice(0, 8) + String(i + 1).padStart(2, "0"),
  );

  const earliest = home.first_paid_on ?? home.today;
  // Months are compared as 2026-12
  const previous = asked.slice(0, 7) > earliest.slice(0, 7);
  const next = asked.slice(0, 7) < home.today.slice(0, 7);

  return (
    <div className="flex w-full max-w-80 flex-col gap-2">
      <div className="flex items-center justify-between gap-2">
        <Arrow
          label="Previous month"
          to={previous ? monthsFrom(asked, -1) : null}
          onChoose={onChooseMonth}
        />
        <h2 aria-live="polite" className="text-lg font-bold">
          {monthAndYear(home.month)}
        </h2>
        <Arrow
          label="Next month"
          to={next ? monthsFrom(asked, 1) : null}
          onChoose={onChooseMonth}
        />
      </div>
      <div
        aria-hidden="true"
        className="grid grid-cols-7 gap-1 text-center text-xs text-muted-foreground"
      >
        {WEEKDAYS.map((day) => (
          <span key={day}>{day}</span>
        ))}
      </div>
      {/* Always room for six weeks, so the page doesn't jump */}
      <ol
        aria-busy={asked !== home.month}
        className="grid min-h-65 grid-cols-7 content-start gap-1 aria-busy:opacity-50"
      >
        {days.map((day, i) => {
          const total = sales.get(day) ?? 0;
          const box = "flex h-10 w-full items-center justify-center rounded-sm text-sm";
          return (
            <li key={day} style={i ? undefined : { gridColumnStart: firstColumn }}>
              {day > home.today ? (
                <span className={cn(box, "text-muted-foreground")}>{i + 1}</span>
              ) : (
                <button
                  type="button"
                  aria-label={`${weekdayAndDate(day)}, ${total ? cedis(total) : "no sales"}`}
                  aria-current={day === home.today ? "date" : undefined}
                  aria-pressed={day === chosen}
                  onClick={() => onChoose(day)}
                  className={cn(
                    box,
                    "cursor-pointer border font-medium outline-offset-1 focus-visible:ring-3 focus-visible:ring-ring/50 aria-[current=date]:font-extrabold aria-[current=date]:underline aria-pressed:outline-3 aria-pressed:outline-foreground",
                    SHADES[shade(total)],
                  )}
                >
                  {i + 1}
                </button>
              )}
            </li>
          );
        })}
      </ol>
      <p className="flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
        No sales
        {SHADES.map((colours) => (
          <span
            key={colours}
            aria-hidden="true"
            className={cn("size-3 rounded-xs border", colours)}
          />
        ))}
        {best ? `Best day, ${cedis(best)}` : "Best day"}
      </p>
    </div>
  );
}
