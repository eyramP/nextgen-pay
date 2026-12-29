import { SimulatedBanner } from "@/components/simulated-banner";
import { SITE_NAME } from "@/lib/config";

import { Menu } from "./menu";
import { SignOutButton } from "./sign-out-button";

export default function DashboardLayout({ children }: LayoutProps<"/dashboard">) {
  return (
    <>
      <div className="print:hidden">
        <SimulatedBanner />
      </div>
      <div className="mx-auto flex w-full max-w-5xl flex-col gap-8 px-5 pt-5 pb-28 sm:pb-10 print:p-0">
        <header className="print:hidden flex items-center justify-between gap-6">
          <p className="font-heading text-lg font-extrabold">{SITE_NAME}</p>
          <Menu />
          <SignOutButton />
        </header>
        <main>{children}</main>
      </div>
    </>
  );
}
