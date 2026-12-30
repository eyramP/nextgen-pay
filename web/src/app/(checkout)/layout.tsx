import { SimulatedBanner } from "@/components/simulated-banner";
import { SITE_NAME } from "@/lib/config";

export default function CheckoutLayout({ children }: LayoutProps<"/">) {
  return (
    <>
      <SimulatedBanner />
      <main className="mx-auto flex w-full max-w-sm flex-1 flex-col gap-6 px-5 py-8 sm:justify-center">
        {children}
      </main>
      <footer className="px-5 pb-6 text-center text-sm text-muted-foreground">
        Payments by {SITE_NAME}
      </footer>
    </>
  );
}
