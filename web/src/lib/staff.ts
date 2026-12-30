import type { Papers } from "./papers";
import type { Payment } from "./payments";
import type { Payout, PayoutAccount } from "./payouts";
import type { Refund } from "./refunds";
import type { Me } from "./session";

export type Person = {
  id: string;
  name: string;
  email: string;
  role: NonNullable<Me["staff_role"]>;
  has_authenticator: boolean;
};

export const PEOPLE_PATH = "/staff/people";

export type ShopName = { id: string; code: string; business_name: string };

export type LogLine = {
  id: number;
  at: string;
  event: string;
  /** Null when it was done with a command on the server */
  by: string | null;
  about: string | null;
  shop: ShopName | null;
  /** What was searched for, without private parts */
  detail: string | null;
};

export type LogPage = { lines: LogLine[]; next: number | null };

export const EVENTS: Record<string, string> = {
  signed_in: "Signed in",
  signed_in_with_backup_code: "Signed in with a backup code",
  password_failed: "Entered a wrong password",
  code_failed: "Entered a wrong code",
  authenticator_set_up: "Set up their authenticator app",
  authenticator_reset: "Reset an authenticator app",
  shop_searched: "Searched for a shop",
  shop_opened: "Opened a shop",
  note_added: "Added a note",
  shop_paused: "Paused a shop",
  limits_lowered: "Lowered a shop's limits",
  payout_approved: "Approved a payout",
  payout_refused: "Refused a payout",
  change_made: "Changed without a colleague",
  change_asked: "Asked a colleague to approve",
  change_approved: "Approved a request",
  change_refused: "Refused a request",
  change_taken_back: "Took back a request",
  papers_opened: "Opened a business's certificate",
  business_approved: "Approved a business",
  business_refused: "Refused a business's papers",
  holiday_added: "Added a holiday",
  holiday_renamed: "Renamed a holiday",
  holiday_removed: "Removed a holiday",
  holidays_confirmed: "Confirmed the holidays of a year",
  staff_added: "Added a colleague",
  practice_shop_filled: "Filled the practice shop",
  role_changed: "Changed a role",
  staff_removed: "Removed a colleague",
};

export type LogFilters = {
  person: string;
  /** Its code */
  shop: string;
  event: string;
  first_day: string;
  last_day: string;
};

export function activityPath(
  filters?: LogFilters,
  before?: number | null,
): string {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries({ ...filters, before })) {
    if (value) query.set(name, String(value));
  }
  return `/staff/activity?${query}`;
}

/** What happened, and what was searched for */
export const whatHappened = ({
  event,
  detail,
}: Pick<LogLine, "event" | "detail">) =>
  `${EVENTS[event] ?? event}${detail ? `: ${detail}` : ""}`;

export type FoundShop = ShopName & {
  /** Their emails */
  owners: string[];
};

export type FoundShops = { shops: FoundShop[]; next: string | null };

export type ListedShop = ShopName & {
  created_at: string;
  paused: "none" | Pause["level"];
  /** For a check by our staff */
  papers_wait: boolean;
};

export type ListedShops = { shops: ListedShop[]; next: string | null };

/** Which shops to list */
export const SHOW = {
  all: "All",
  paused: "Paused",
  papers: "Papers waiting",
} as const;

export type Show = keyof typeof SHOW;

export type Pause = {
  level: "payouts" | "all";
  reason: string;
  /** Then the shop never hears the reason */
  about_fraud: boolean;
  at: string;
  /** By refusing a payout */
  by_check: boolean;
};

export const PAUSED: Record<Pause["level"], string> = {
  payouts: "Payouts are paused",
  all: "Payouts and new payments are paused",
};

/** 195 is 1.95% */
export type Fee = { fee_bps: number };

export type Limits = { payment_limit: number; daily_limit: number };

export type StaffRole = NonNullable<Me["staff_role"]>;

/** What each of our roles may do, in short. The same as in the API */
export const STAFF_ROLES: Record<StaffRole, string> = {
  support: "Finds shops and helps them",
  compliance: "Checks businesses, pauses shops and changes limits",
  finance: "Checks payouts and the money, and changes fees",
  admin: "Everything, also our staff and the log",
};

/** What one of us asked for, that a colleague approves */
type Asked = {
  id: string;
  reason: string;
  by: string;
  at: string;
  ends_at: string;
  status: "waiting" | "approved" | "refused" | "taken_back" | "ended";
  answered_by: string | null;
  /** Why it was refused */
  answer: string | null;
  closed_at: string | null;
};

export type Change = ShopChange | StaffChange;

/** From when admins asked each other. Now it is only in what someone asked before */
type StaffChange = Asked & { shop: null; colleague: string } & (
    | { kind: "colleague"; new: NewColleague }
    | { kind: "role"; old: { role: StaffRole }; new: { role: StaffRole } }
  );

export type NewColleague = {
  email: string;
  first_name: string;
  last_name: string;
  role: StaffRole;
};

export type ShopChange = Asked & { shop: ShopName } & (
    | { kind: "continue"; old: Omit<Pause, "by_check"> }
    | { kind: "fee"; old: Fee; new: Fee }
    | { kind: "limits"; old: Limits; new: Limits }
  );

/** A large payout, before it is sent */
export type PayoutToCheck = Pick<
  Payout,
  | "id"
  | "amount"
  | "sales"
  | "fees"
  | "refunds"
  | "held_back"
  | "released"
  | "left_over"
  | "created_at"
> & {
  shop: ShopName;
  /** In use now, which is where it goes */
  account:
    | (PayoutAccount & {
        since: string;
        stopped: boolean;
        /** When another one takes over */
        changes_at: string | null;
      })
    | null;
  /** What this shop was paid before */
  usual: { count: number; average: number; largest: number };
  paused: boolean;
  checks_needed: number;
  approved_by: string[];
  approved_by_me: boolean;
};

/** That sent its papers. What is in them is on the shop's page */
export type BusinessToCheck = { shop: ShopName; sent_at: string };

export type ShopPapers = Papers & {
  /** Only for those who check them */
  details: {
    id: string;
    /** Null when they were saved with another key */
    registration_number: string | null;
    tin: string | null;
    /** Null once it was deleted */
    file_kind: string | null;
  } | null;
};

/** What the check of one day found, for one provider, without what was under way */
export type MoneyCheck = {
  id: string;
  day: string;
  provider: string;
  simulated: boolean;
  checked_at: string;
  held: number;
  recorded: number;
  difference: number;
};

export type MoneyChecks = { checks: MoneyCheck[]; next: string | null };

export type MoneyProblem = Pick<MoneyCheck, "provider" | "simulated"> & {
  /** The last one, when it found a difference */
  check: MoneyCheck | null;
  /** How many payments, refunds and payouts are under way for more than a day */
  late: number;
  late_since: string | null;
};

export const MONEY_CHECKS_PATH = "/staff/money-checks";

export const providerName = ({
  provider,
  simulated,
}: Pick<MoneyCheck, "provider" | "simulated">) =>
  simulated ? "The simulator" : provider;

export type Holiday = { day: string; name: string; can_change: boolean };

export type YearOfHolidays = {
  year: number;
  /** That can be opened */
  years: number[];
  days: Holiday[];
  /** Null while they are only what we expect */
  confirmed_at: string | null;
  confirmed_by: string | null;
  /** Between which days one can be added */
  first_change: string;
  last_change: string;
};

/** In the API, and the address of the page too */
export const HOLIDAYS_PATH = "/staff/holidays";

export const holidaysOf = (year: string | number) =>
  `${HOLIDAYS_PATH}?year=${year}`;

export type ToDo = {
  businesses: BusinessToCheck[];
  payouts: PayoutToCheck[];
  money: MoneyProblem[];
  /** The year whose holidays someone has to confirm */
  holidays: number | null;
  waiting: ShopChange[];
  mine: Change[];
  /** Of what waits, the same as behind the bell */
  ids: string[];
};

export const TO_DO_PATH = "/staff/to-do";
export const TO_DO_PAGE = "/staff";

export type ShopState = Fee &
  Limits & {
    pause: Pause | null;
    /** What waits for a colleague: to let it continue, and the other two */
    request: Change | null;
    fee_request: Change | null;
    limits_request: Change | null;
  };

/** The same as in the API */
export const canPause = (role: Me["staff_role"]) =>
  role === "compliance" || role === "admin";
export const canChangeLimits = canPause;
export const canAskFee = (role: Me["staff_role"]) =>
  role === "finance" || role === "admin";
export const canSeeMoney = canAskFee;
export const isAdmin = (role: Me["staff_role"]) => role === "admin";

export type StaffShop = ShopName &
  ShopState & {
    kind: "individual" | "business";
    created_at: string;
    balance: number;
    team: {
      name: string;
      email: string;
      role: Me["merchants"][number]["role"];
      status: "pending" | "active" | "locked";
    }[];
    account: PayoutAccount | null;
    /** The one that takes over later */
    change: PayoutAccount | null;
    papers: ShopPapers | null;
  };

export type ShopRefund = Refund &
  Pick<Payment, "customer_phone" | "card_brand" | "card_last4"> & {
    payment_id: string;
  };

export type ShopRefunds = { refunds: ShopRefund[]; next: string | null };

export type Note = { id: number; text: string; by: string; at: string };

export type Notes = { notes: Note[]; next: number | null };

const SHOPS_PATH = "/staff/shops";

export const SEARCH_PATH = `${SHOPS_PATH}/search`;

/** Both the page and where its list comes from */
export const shopsPath = (show: Show) =>
  show === "all" ? SHOPS_PATH : `${SHOPS_PATH}?show=${show}`;

export const staffShopPath = (id: string) => `${SHOPS_PATH}/${id}`;
