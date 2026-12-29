"use client";

import { PageTitle } from "@/components/auth-form";
import { Button } from "@/components/ui/button";

export default function CheckoutError({ retry }: { retry: () => void }) {
  return (
    <>
      <PageTitle title="We couldn't load this page">
        Please try again in a moment.
      </PageTitle>
      <Button className="h-11" onClick={() => retry()}>
        Try again
      </Button>
    </>
  );
}
