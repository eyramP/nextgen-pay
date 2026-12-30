import type { Metadata } from "next";
import { unstable_rethrow } from "next/navigation";
import { Suspense } from "react";

import { SignOutButton } from "@/components/sign-out-button";
import { SimulatedBanner } from "@/components/simulated-banner";
import { SITE_NAME } from "@/lib/config";
import { getStaff, type Me } from "@/lib/session";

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
          <SignOutButton />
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
