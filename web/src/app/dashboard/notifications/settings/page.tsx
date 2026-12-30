import { ChevronLeft } from "lucide-react";
import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import { NEWS_PAGE } from "@/lib/news";
import {
  choicesPath,
  CONFIG_PATH,
  type KindChoice,
  type NotificationConfig,
} from "@/lib/notifications";
import { getMe, hearsNews, signedInGet, type Me } from "@/lib/session";

import { NoBusiness } from "../../no-business";
import { KindSwitches } from "./kind-switches";
import { SoundSwitch } from "./sound-switch";
import { ThisDevice } from "./this-device";

export const metadata: Metadata = { title: "Notification settings" };

export default function SettingsPage() {
  return (
    <div className="flex max-w-md flex-col gap-8">
      <div className="flex flex-col items-start gap-1">
        <Link
          href={NEWS_PAGE}
          className="flex min-h-11 items-center gap-1 font-medium underline-offset-4 hover:underline"
        >
          <ChevronLeft aria-hidden="true" className="size-5" />
          All notifications
        </Link>
        <h1 className="text-3xl font-extrabold tracking-tight">
          Notification settings
        </h1>
      </div>
      <Suspense fallback={<p role="status">Loading your choices…</p>}>
        <Settings />
      </Suspense>
    </div>
  );
}

async function Settings() {
  const [{ id, merchants, email }, { firebase }] = await Promise.all([
    getMe(),
    signedInGet<NotificationConfig>(CONFIG_PATH),
  ]);
  if (!merchants.length) return <NoBusiness email={email} />;
  const shops = merchants.filter(hearsNews);
  if (!shops.length) {
    return <p>There are no notifications for your role in this business.</p>;
  }
  return (
    <>
      <section className="flex flex-col items-start gap-3">
        <h2 className="text-xl font-bold">Payment sound</h2>
        <p className="text-muted-foreground">
          Plays on this device for each payment, while the dashboard is open.
        </p>
        <SoundSwitch />
      </section>
      {firebase ? (
        <>
          <ThisDevice user={id} keys={firebase} />
          {shops.map((shop) => (
            <Shop key={shop.merchant_id} shop={shop} named={shops.length > 1} />
          ))}
        </>
      ) : (
        <p>
          Notifications can&apos;t pop up on phones and computers yet. The list
          shows everything.
        </p>
      )}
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
        named ? `What pops up about ${shop.business_name}` : "What pops up"
      }
    />
  );
}
