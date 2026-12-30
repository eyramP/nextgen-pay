import { PageTitle } from "@/components/auth-form";
import type { Shop } from "@/lib/checkout";

/** Before anyone types anything */
export function NoPayments({ shop }: { shop: Shop }) {
  return (
    <PageTitle title={`${shop.business_name} can't take payments right now`}>
      You haven&apos;t been charged. Ask the shop how you can pay, or try again
      later.
    </PageTitle>
  );
}
