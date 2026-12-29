const format = new Intl.NumberFormat("en-GH", {
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

/** 5000 pesewas becomes GHS 50.00 */
export function cedis(pesewas: number): string {
  return `GHS ${format.format(pesewas / 100)}`;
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
