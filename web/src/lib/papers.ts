/** Whether our staff have checked that a business is registered. Only for its owner */
export type Business = {
  /** What they told us, until we have checked it */
  kind: "individual" | "business";
  papers: Papers | null;
};

export type Papers = {
  status: "waiting" | "approved" | "refused";
  sent_at: string;
  decided_at: string | null;
  /** Why they were refused */
  reason: string | null;
};

export const papersPath = (merchantId: string) =>
  `/merchants/${merchantId}/papers`;

/** The same as in the API */
export const MAX_FILE_SIZE = 5 * 1024 * 1024;
