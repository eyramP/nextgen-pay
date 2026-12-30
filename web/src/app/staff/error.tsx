"use client";

import { Button } from "@/components/ui/button";

export default function StaffError({ retry }: { retry: () => void }) {
  return (
    <div className="flex max-w-sm flex-col gap-5">
      <h1 className="text-3xl font-extrabold tracking-tight">
        We couldn&apos;t load this page
      </h1>
      <p className="text-muted-foreground">Please try again in a moment.</p>
      <Button className="h-11" onClick={() => retry()}>
        Try again
      </Button>
    </div>
  );
}
