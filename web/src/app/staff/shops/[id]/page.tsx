import type { Metadata } from "next";
import { Suspense } from "react";

import { TextLink } from "@/components/auth-form";
import { DetailRows } from "@/app/dashboard/row";
import { isId } from "@/lib/id";
import { cedis } from "@/lib/money";
import type { PaymentPage } from "@/lib/payments";
import type { PayoutAccount, PayoutPage } from "@/lib/payouts";
import { getStaff, signedInFind, signedInGet } from "@/lib/session";
import {
  canAskFee,
  canChangeLimits,
  canPause,
  isAdmin,
  staffShopPath,
  type LogPage,
  type Notes,
  type ShopRefunds,
  type StaffShop,
} from "@/lib/staff";
import { dateAndTime } from "@/lib/time";

import { Activity, Payments, Payouts, Refunds, Section } from "./lists";
import { Pausing } from "./pausing";
import { ShopNotes } from "./shop-notes";
import { ShopPapers } from "./shop-papers";
import { Terms } from "./terms";

// Of every list. The rest comes when someone asks for it
const FIRST = 10;

// Without the shop's name, because titles are kept in the browser's history
export const metadata: Metadata = { title: "A shop" };

type Props = PageProps<"/staff/shops/[id]">;

export default function ShopPage({ params }: Props) {
  return (
    <div className="flex flex-col gap-4">
      <div>
        <TextLink href="/staff/shops">Back to the shops</TextLink>
      </div>
      <Suspense fallback={<p role="status">Loading the shop…</p>}>
        <Shop params={params} />
      </Suspense>
    </div>
  );
}

const KINDS = { individual: "A person", business: "Registered business" };

const ACCOUNT = {
  pending: "Email not confirmed yet",
  active: null,
  locked: "Locked",
};

const describe = (account: PayoutAccount) =>
  [
    `${account.institution_name}, ${account.number}, ${account.holder_name}`,
    account.simulated && "(simulated)",
  ]
    .filter(Boolean)
    .join(" ");

async function Shop({ params }: Pick<Props, "params">) {
  const { staff_role } = await getStaff();
  const { id } = await params;
  const path = staffShopPath(id);
  // First, so that this visit is one line in the log
  const shop = isId(id) ? await signedInFind<StaffShop>(path) : null;
  if (!shop) return <p>We couldn&apos;t find that shop.</p>;

  const list = <T,>(name: string) =>
    signedInGet<T>(`${path}/${name}?limit=${FIRST}`);
  const [notes, payments, payouts, refunds, activity] = await Promise.all([
    list<Notes>("notes"),
    list<PaymentPage>("payments"),
    list<PayoutPage>("payouts"),
    list<ShopRefunds>("refunds"),
    list<LogPage>("activity"),
  ]);

  const { account, change } = shop;
  const details: [string, string][] = [
    ["Balance", cedis(shop.balance)],
    ["Payouts go to", account ? describe(account) : "No account yet"],
    [
      "Kind",
      `${KINDS[shop.kind]}, ${shop.papers?.status === "approved" ? "checked by us" : "as they told us"}`,
    ],
    ["Shop code", shop.code],
    ["Joined", dateAndTime(shop.created_at)],
  ];
  if (change) {
    details.splice(2, 0, [
      "New payout account",
      describe(change) +
        (change.starts_at ? `, from ${dateAndTime(change.starts_at)}` : ""),
    ]);
  }

  return (
    <div className="flex flex-col gap-10">
      <div className="flex flex-col gap-4">
        <h1 className="text-3xl font-extrabold tracking-tight wrap-anywhere">
          {shop.business_name}
        </h1>
        <DetailRows rows={details} className="mx-0 mb-0 lg:grid-cols-5" />
      </div>
      {/* Near the top, because To do links here for these */}
      {shop.papers && (
        <ShopPapers name={shop.business_name} papers={shop.papers} />
      )}
      {/* The key: every visit is a new line, so what this page keeps starts again */}
      <Pausing
        key={`pause ${activity.lines[0]?.id}`}
        name={shop.business_name}
        path={path}
        first={shop}
        canPause={canPause(staff_role)}
        canContinue={staff_role === "finance"}
        isAdmin={isAdmin(staff_role)}
      />
      <Terms
        key={`terms ${activity.lines[0]?.id}`}
        name={shop.business_name}
        path={path}
        first={shop}
        canAskFee={canAskFee(staff_role)}
        canChangeLimits={canChangeLimits(staff_role)}
        isAdmin={isAdmin(staff_role)}
      />
      {!shop.papers && (
        <Section title="Business papers">
          <p>None were sent.</p>
        </Section>
      )}
      <section aria-labelledby="team" className="flex flex-col gap-3">
        <h2 id="team" className="text-xl font-bold">
          Team
        </h2>
        <ul className="divide-y border-y">
          {shop.team.map(({ name, email, role, status }) => (
            <li
              key={email}
              className="py-3 sm:grid sm:grid-cols-[1fr_1.5fr_1fr_1fr] sm:gap-x-6"
            >
              <p className="font-medium wrap-anywhere">{name}</p>
              <p className="wrap-anywhere">{email}</p>
              <p className="first-letter:uppercase">{role}</p>
              <p className="text-muted-foreground">{ACCOUNT[status]}</p>
            </li>
          ))}
        </ul>
        {!shop.team.length && <p>Nobody is in this team.</p>}
      </section>
      {/* Every visit is a new line, so the lists start again. They would add what they
          loaded in the visit before to what this one brings */}
      <div key={activity.lines[0]?.id} className="flex flex-col gap-10">
        <ShopNotes path={`${path}/notes`} first={notes} />
        <Payments path={`${path}/payments`} first={payments} />
        <Payouts path={`${path}/payouts`} first={payouts} />
        <Refunds path={`${path}/refunds`} first={refunds} />
        <Activity path={`${path}/activity`} first={activity} />
      </div>
    </div>
  );
}
