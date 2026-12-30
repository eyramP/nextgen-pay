import { useId, type ComponentProps } from "react";

import { Label } from "@/components/ui/label";

/** Like Field, for longer text */
export function TextArea({
  label,
  hint,
  ...props
}: ComponentProps<"textarea"> & { label: string; hint?: string }) {
  const id = useId();
  return (
    <div className="flex flex-col gap-2">
      <Label htmlFor={id}>{label}</Label>
      <textarea
        id={id}
        rows={3}
        required
        aria-describedby={hint ? `${id}-hint` : undefined}
        className="w-full rounded-lg border border-input bg-background px-2.5 py-2 text-base outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
        {...props}
      />
      {hint && (
        <p id={`${id}-hint`} className="text-sm text-muted-foreground">
          {hint}
        </p>
      )}
    </div>
  );
}
