import { redirect, unstable_rethrow } from "next/navigation";
import { Suspense } from "react";

import { SignOutButton } from "@/components/sign-out-button";
import { SimulatedBanner } from "@/components/simulated-banner";
import { SITE_NAME } from "@/lib/config";
import { NEWS_PATH, type News } from "@/lib/news";
import { canSeePayouts, getMe, hearsNews, signedInGet } from "@/lib/session";

import { Bell } from "./bell";
import { KeepNotifications } from "./keep-notifications";
import { Menu } from "./menu";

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
  let payouts = false;
  let user = "";
  try {
    const me = await getMe();
    if (me.staff_role) redirect("/staff");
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

async function MyBell() {
  try {
    if (!(await getMe()).merchants.some(hearsNews)) return null;
  } catch (e) {
    unstable_rethrow(e);
    return null; // as in the menu
  }
  let news: News | null = null;
  try {
    news = await signedInGet<News>(NEWS_PATH);
  } catch (e) {
    unstable_rethrow(e);
    // The bell says so and tries again
  }
  return <Bell first={news} />;
}
