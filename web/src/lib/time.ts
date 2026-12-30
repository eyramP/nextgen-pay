// Ghana keeps UTC all year
const format = (options: Intl.DateTimeFormatOptions) => {
  const formatter = new Intl.DateTimeFormat("en-GB", {
    ...options,
    timeZone: "UTC",
  });
  return (moment: string) => formatter.format(new Date(moment));
};

/** 29 Dec 2026, 13:41 */
export const dateAndTime = format({ dateStyle: "medium", timeStyle: "short" });

/** 29 Dec 2026 */
export const shortDate = format({ dateStyle: "medium" });

/** 29 Dec, 13:41 */
export const shortDateAndTime = format({
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
});

/** Tuesday 29 December */
export const weekdayAndDate = format({
  weekday: "long",
  day: "numeric",
  month: "long",
});

/** Tuesday, 29 December 2026 */
export const weekdayAndFullDate = format({
  weekday: "long",
  day: "numeric",
  month: "long",
  year: "numeric",
});

/** The first day of the month before (-1) or after (1) this one */
export function monthsFrom(month: string, change: number): string {
  const [year, number] = month.split("-").map(Number);
  return new Date(Date.UTC(year, number - 1 + change, 1))
    .toISOString()
    .slice(0, 10);
}

/** December 2026 */
export const monthAndYear = format({ month: "long", year: "numeric" });
