import type { Metadata } from "next";
import { Suspense } from "react";

import { getStaff, signedInGet } from "@/lib/session";
import { TO_DO_PATH, type ToDo } from "@/lib/staff";

import { BusinessesToCheck } from "./businesses-to-check";
import { HolidaysToConfirm, MoneyProblems } from "./money-problems";
import { PayoutsToCheck } from "./payouts-to-check";
import { MyRequests, Waiting } from "./requests";
import { Shown } from "./shown";

export const metadata: Metadata = { title: "To do" };

export default function ToDoPage() {
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-3xl font-extrabold tracking-tight">To do</h1>
      <Suspense fallback={<p role="status">Loading…</p>}>
        <Requests />
      </Suspense>
    </div>
  );
}

async function Requests() {
  const { first_name, staff_role } = await getStaff();
  const { businesses, payouts, money, holidays, waiting, mine, ids } =
    await signedInGet<ToDo>(TO_DO_PATH);
  const nothing =
    !money.length &&
    !payouts.length &&
    !businesses.length &&
    !waiting.length &&
    !holidays;
  return (
    <div className="flex flex-col gap-10">
      <div className="flex flex-col gap-4">
        <div className="flex flex-col gap-1">
          {nothing && <p>Nothing is waiting for you, {first_name}.</p>}
          <p className="text-sm text-muted-foreground">
            You work here as {staff_role}.
          </p>
        </div>
        <Shown ids={ids} />
        <MoneyProblems problems={money} />
        <PayoutsToCheck payouts={payouts} />
        <BusinessesToCheck businesses={businesses} />
        <Waiting changes={waiting} />
        {holidays && <HolidaysToConfirm year={holidays} />}
      </div>
      {mine.length > 0 && <MyRequests changes={mine} />}
    </div>
  );
}
