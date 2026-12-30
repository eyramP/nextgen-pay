import type { Metadata } from "next";

import { ActivateForm } from "./activate-form";

export const metadata: Metadata = {
  title: "Activate your account",
  referrer: "no-referrer",
};

export default function ActivatePage() {
  return <ActivateForm />;
}
