/** On every screen that shows payments, until real ones are switched on */
export function SimulatedBanner() {
  return (
    <p className="bg-secondary px-5 py-2 text-center text-sm font-medium text-secondary-foreground">
      Simulated payments. No real money moves.
    </p>
  );
}
