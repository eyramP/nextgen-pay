export type PayoutAccount = {
  id: string;
  institution_name: string;
  /** Partly hidden, like 024 ••• 3456 */
  number: string;
  holder_name: string;
  simulated: boolean;
};

export type PayoutAccountPage = {
  account: PayoutAccount | null;
  banks: { code: string; name: string }[];
};

export const payoutAccountPath = (merchantId: string) =>
  `/merchants/${merchantId}/payout-account`;
