"use client";

import { Button } from "@/components/ui/button";

export default function DashboardError({ retry }: { retry: () => void }) {
  return (
    <main className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center gap-5 px-5">
      <h1 className="text-2xl font-semibold tracking-tight">
        We couldn&apos;t load your account
      </h1>
      <p className="text-muted-foreground">
        Your money and data are safe. Please try again in a moment.
      </p>
      <Button className="h-11" onClick={() => retry()}>
        Try again
      </Button>
    </main>
  );
}
