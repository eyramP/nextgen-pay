import type { Metadata } from "next";

import { signedInGet } from "@/lib/session";
import {
  activityPath,
  isAdmin,
  PEOPLE_PATH,
  type LogPage,
  type Person,
} from "@/lib/staff";

import { RolePage } from "../role-page";
import { ActivityLog } from "./activity-log";

export const metadata: Metadata = { title: "Activity" };

export default function ActivityPage() {
  return (
    <RolePage allows={isAdmin} title="Activity">
      <Log />
    </RolePage>
  );
}

async function Log() {
  const [first, people] = await Promise.all([
    signedInGet<LogPage>(activityPath()),
    signedInGet<Person[]>(PEOPLE_PATH),
  ]);
  return <ActivityLog first={first} people={people} />;
}
