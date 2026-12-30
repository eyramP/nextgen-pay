import { unstable_rethrow } from "next/navigation";
import { Suspense } from "react";

import { SimulatedBanner } from "@/components/simulated-banner";
import { SITE_NAME } from "@/lib/config";
import { canSeePayouts, getMe } from "@/lib/session";

import { KeepNotifications } from "./keep-notifications";
import { Menu } from "./menu";
import { SignOutButton } from "./sign-out-button";

export default function DashboardLayout({
  children,
}: LayoutProps<"/dashboard">) {
  return (
    <>
      <div className="print:hidden">
        <SimulatedBanner />
      </div>
      <div className="mx-auto flex w-full max-w-5xl flex-col gap-8 px-5 pt-5 pb-28 sm:pb-10 print:p-0">
        <header className="print:hidden flex items-center justify-between gap-6">
          <p className="font-heading text-lg font-extrabold">{SITE_NAME}</p>
          <Suspense fallback={<Menu />}>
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
  let payouts = false;
  let user = "";
  try {
    const me = await getMe();
    payouts = me.merchants.some(canSeePayouts);
    user = me.id;
  } catch (e) {
    unstable_rethrow(e); // goes to the sign-in page, for example
    // An error here would replace the whole page, and the page has its own
  }
  return (
    <>
      <Menu payouts={payouts} />
      {user && <KeepNotifications user={user} />}
    </>
  );
}
