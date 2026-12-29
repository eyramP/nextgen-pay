import { cn } from "cn";

import { Button } from "@/components/ui/button";

/** A row of buttons of which one is chosen */
export function Choices<T extends string>({
  label,
  options,
  chosen,
  onChoose,
  className,
}: {
  label: string;
  options: Partial<Record<T, string>>;
  chosen: string;
  onChoose: (value: T) => void;
  className?: string;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className={cn("flex flex-wrap gap-2", className)}
    >
      {(Object.entries(options) as [T, string][]).map(([value, name]) => (
        <Button
          key={value}
          variant={chosen === value ? "default" : "outline"}
          aria-pressed={chosen === value}
          className="h-auto min-h-11 min-w-0 shrink px-3 text-sm wrap-anywhere whitespace-normal sm:px-4"
          onClick={() => onChoose(value)}
        >
          {name}
        </Button>
      ))}
    </div>
  );
}
