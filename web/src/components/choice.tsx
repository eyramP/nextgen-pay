import type { ComponentProps } from "react";

/** One of a few answers, as a button. Put them in a fieldset with a legend. */
export function Choice({
  children,
  ...props
}: Omit<ComponentProps<"input">, "type">) {
  return (
    <label className="relative flex min-h-14 cursor-pointer items-center justify-center rounded-lg border border-input px-2 text-center text-sm font-medium has-checked:bg-primary has-checked:text-primary-foreground has-focus-visible:ring-3 has-focus-visible:ring-ring/50">
      <input type="radio" required className="sr-only" {...props} />
      {children}
    </label>
  );
}
