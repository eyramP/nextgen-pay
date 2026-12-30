"use client";

import { Button } from "@/components/ui/button";

export default function DashboardError({ retry }: { retry: () => void }) {
  return (
    <div className="flex max-w-sm flex-col gap-5">
      <h1 className="text-3xl font-extrabold tracking-tight">
        We couldn&apos;t load your account
      </h1>
      <p className="text-muted-foreground">
        Your money and data are safe. Please try again in a moment.
      </p>
      <Button className="h-11" onClick={() => retry()}>
        Try again
      </Button>
    </div>
  );
}
