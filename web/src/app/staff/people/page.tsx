import type { Metadata } from "next";

import { getMe, signedInGet } from "@/lib/session";
import { isAdmin, PEOPLE_PATH, type Person } from "@/lib/staff";

import { RolePage } from "../role-page";
import { People } from "./people";

export const metadata: Metadata = { title: "Our staff" };

export default function PeoplePage() {
  return (
    <RolePage allows={isAdmin} title="Our staff">
      <Everyone />
    </RolePage>
  );
}

async function Everyone() {
  const [me, people] = await Promise.all([
    getMe(),
    signedInGet<Person[]>(PEOPLE_PATH),
  ]);
  return <People people={people} me={me.id} />;
}
