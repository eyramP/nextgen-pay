"use client";

import type { ComponentProps } from "react";

// One function for every render, or it would take the focus back while someone types
const focus = (heading: HTMLHeadingElement | null) => heading?.focus();

/** The step before it is gone, and the focus with it, so this takes it */
export function StepTitle(props: ComponentProps<"h3">) {
  return (
    <h3
      ref={focus}
      tabIndex={-1}
      className="text-xl font-bold outline-none"
      {...props}
    />
  );
}
