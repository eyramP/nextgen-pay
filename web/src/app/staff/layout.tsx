import type { Metadata } from "next";
import { unstable_rethrow } from "next/navigation";
import { Suspense } from "react";

import { SignOutButton } from "@/components/sign-out-button";
import { SimulatedBanner } from "@/components/simulated-banner";
import { SITE_NAME } from "@/lib/config";
import { getStaff, signedInGet, type Me } from "@/lib/session";
import { BELL_PATH, type StaffBell } from "@/lib/staff-bell";

import { Bell } from "./bell";
import { StaffMenu } from "./menu";
import { StaySignedIn } from "./stay-signed-in";

export const metadata: Metadata = {
  title: { default: "Staff", template: `%s · Staff · ${SITE_NAME}` },
};

export default function StaffLayout({ children }: LayoutProps<"/staff">) {
  return (
    <>
      <SimulatedBanner />
      <div className="mx-auto flex w-full max-w-6xl flex-col gap-6 px-5 pt-5 pb-28 sm:pb-10">
        <header className="flex items-center justify-between gap-6">
          <p className="flex flex-wrap items-center gap-x-2 font-heading text-lg font-extrabold">
            {SITE_NAME}
            <span className="rounded-md bg-primary px-2 py-0.5 text-sm font-bold text-primary-foreground">
              Staff
            </span>
          </p>
          <Suspense fallback={<StaffMenu />}>
            <MyMenu />
          </Suspense>
          <div className="flex items-center gap-2">
            <Suspense>
              <MyBell />
            </Suspense>
            <SignOutButton />
          </div>
        </header>
        <main>{children}</main>
      </div>
    </>
  );
}

async function MyMenu() {
  let role: Me["staff_role"] = null;
  try {
    role = (await getStaff()).staff_role;
  } catch (e) {
    unstable_rethrow(e); // goes to the sign-in page, for example
    // An error here would replace the whole page, and the page has its own
  }
  return (
    <>
      <StaffMenu role={role} />
      <StaySignedIn />
    </>
  );
}

async function MyBell() {
  try {
    // Nothing ever waits for them
    if ((await getStaff()).staff_role === "support") return null;
  } catch (e) {
    unstable_rethrow(e);
    return null; // as in the menu
  }
  let first: StaffBell | null = null;
  try {
    first = await signedInGet<StaffBell>(BELL_PATH);
  } catch (e) {
    unstable_rethrow(e);
    // The bell says so and tries again
  }
  return <Bell first={first?.news ?? null} />;
}
