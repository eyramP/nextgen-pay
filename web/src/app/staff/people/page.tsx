import type { Metadata } from "next";

import { getMe, signedInGet } from "@/lib/session";
import { PEOPLE_PATH, type Person } from "@/lib/staff";

import { AdminPage } from "../admin-page";
import { People } from "./people";

export const metadata: Metadata = { title: "Our staff" };

export default function PeoplePage() {
  return (
    <AdminPage title="Our staff">
      <Everyone />
    </AdminPage>
  );
}

async function Everyone() {
  const [me, people] = await Promise.all([
    getMe(),
    signedInGet<Person[]>(PEOPLE_PATH),
  ]);
  return <People people={people} me={me.id} />;
}
