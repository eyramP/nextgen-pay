const format = new Intl.NumberFormat("en-GH", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

/** 5000 pesewas becomes GHS 50.00, and -5000 becomes −GHS 50.00 */
export function cedis(pesewas: number): string {
  const sign = pesewas < 0 ? "−" : "";
  return `${sign}GHS ${format.format(Math.abs(pesewas) / 100)}`;
}

/** 195 becomes 1.95% */
export const percent = (bps: number) => `${bps / 100}%`;

/** What someone typed, like 1.95 or 1.95%, as 195. Null if it is unclear. */
export function basisPoints(typed: string): number | null {
  const match = /^(\d{1,2})(?:\.(\d{1,2}))?\s*%?$/.exec(typed.trim());
  if (!match) return null;
  return Number(match[1]) * 100 + Number((match[2] ?? "").padEnd(2, "0"));
}

/** What someone typed, like 50, 1,200 or 7.5, in pesewas. Null if it is unclear. */
export function pesewas(typed: string): number | null {
  const match = /^(\d{1,7}|\d{1,3}(?:,\d{3}){1,2})(?:\.(\d{1,2}))?$/.exec(
    typed.trim(),
  );
  if (!match) return null;
  return (
    Number(match[1].replaceAll(",", "")) * 100 +
    Number((match[2] ?? "").padEnd(2, "0"))
  );
}
