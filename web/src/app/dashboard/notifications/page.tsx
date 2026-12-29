import type { Metadata } from "next";
import { Suspense } from "react";

import {
  choicesPath,
  CONFIG_PATH,
  type KindChoice,
  type NotificationConfig,
} from "@/lib/notifications";
import { getMe, hearsNews, signedInGet, type Me } from "@/lib/session";

import { NoBusiness } from "../no-business";
import { KindSwitches } from "./kind-switches";
import { ThisDevice } from "./this-device";

export const metadata: Metadata = { title: "Notifications" };

export default function NotificationsPage() {
  return (
    <div className="flex max-w-md flex-col gap-8">
      <h1 className="text-3xl font-extrabold tracking-tight">Notifications</h1>
      <Suspense fallback={<p role="status">Loading your choices…</p>}>
        <Notifications />
      </Suspense>
    </div>
  );
}

async function Notifications() {
  const [{ id, merchants, email }, { firebase }] = await Promise.all([
    getMe(),
    signedInGet<NotificationConfig>(CONFIG_PATH),
  ]);
  if (!merchants.length) return <NoBusiness email={email} />;
  if (!firebase) return <p>Notifications aren&apos;t switched on yet.</p>;
  const shops = merchants.filter(hearsNews);
  if (!shops.length) {
    return <p>There are no notifications for your role in this business.</p>;
  }
  return (
    <>
      <ThisDevice user={id} keys={firebase} />
      {shops.map((shop) => (
        <Shop key={shop.merchant_id} shop={shop} named={shops.length > 1} />
      ))}
    </>
  );
}

async function Shop({
  shop,
  named,
}: {
  shop: Me["merchants"][number];
  named: boolean;
}) {
  const path = choicesPath(shop.merchant_id);
  const { kinds } = await signedInGet<{ kinds: KindChoice[] }>(path);
  return (
    <KindSwitches
      path={path}
      first={kinds}
      title={
        named
          ? `What you hear about ${shop.business_name}`
          : "What you hear about"
      }
    />
  );
}
