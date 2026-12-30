import { getSignedIn, postSignedIn } from "./api";
import type { Kind } from "./notifications";

/** One line of the list behind the bell, for shops and for our staff */
export type BellLine = {
  id: string;
  /** Something they may have to act on */
  problem: boolean;
  title: string;
  text: string;
  path: string;
  simulated: boolean;
  /** Its name, for someone in more than one */
  shop: string | null;
  created_at: string;
  new: boolean;
};

export type NewsLine = BellLine & { kind: Kind };

export type News = {
  /** Stops at 100 */
  new: number;
  /** Send this back once these were seen. Null when there are none */
  up_to: string | null;
  news: NewsLine[];
  /** What came after the moment that was asked about. Stops at 10 */
  arrived: NewsLine[];
};

export type NewsPage = { news: NewsLine[]; more: boolean };

export const NEWS_PAGE = "/dashboard/notifications";
export const SETTINGS_PAGE = `${NEWS_PAGE}/settings`;

export const NEWS_PATH = "/notifications";

/** A page of the full list, which goes on after this line */
export function allNewsPath(after?: NewsLine) {
  const path = `${NEWS_PATH}/all`;
  if (!after) return path;
  const query = new URLSearchParams({
    before: after.created_at,
    before_id: after.id,
  });
  return `${path}?${query}`;
}

export const getNews = (after?: string) =>
  getSignedIn<News>(
    after ? `${NEWS_PATH}?${new URLSearchParams({ after })}` : NEWS_PATH,
  );

export const seeNews = (up_to: string) =>
  postSignedIn<News>(`${NEWS_PATH}/seen`, { up_to });

export const countText = (count: number) => (count > 99 ? "99+" : `${count}`);

/** As a message on the page: the one that arrived, or how many */
export function inShort(arrived: BellLine[], all: string) {
  const [first] = arrived;
  if (arrived.length === 1) return first;
  const problem = arrived.find((line) => line.problem);
  return {
    title: `${arrived.length > 9 ? "10+" : arrived.length} new notifications`,
    // It would be missed in a number
    text: problem?.title ?? "",
    path: all,
    simulated: arrived.some((line) => line.simulated),
    shop: null,
  };
}

/** The latest, followed by the older ones that were loaded before. What was shown as new
 * stays so */
export function withLatest(shown: NewsPage, latest: NewsPage): NewsPage {
  const there = new Map(shown.news.map((line) => [line.id, line]));
  const news = latest.news.map((line) => there.get(line.id) ?? line);
  const last = shown.news.findIndex(({ id }) => id === news.at(-1)?.id);
  // Without an overlap there may be some in between, so start over from the latest
  if (!latest.more || last < 0) return { news, more: latest.more };
  return { news: [...news, ...shown.news.slice(last + 1)], more: shown.more };
}

let refreshList: (() => Promise<void>) | undefined;
let tellBell: (() => void) | undefined;

/** The bell checks for new ones on every page. Through this the full list hears about
 * them without asking too, and the bell knows that they were seen. */
export const theList = {
  isShown: () => !!refreshList,
  refresh: async () => refreshList?.(),
  show(refresh: () => Promise<void>) {
    refreshList = refresh;
    tellBell?.();
    return () => {
      if (refreshList === refresh) refreshList = undefined;
    };
  },
  whenShown(tell: () => void) {
    tellBell = tell;
    if (refreshList) tell();
    return () => {
      if (tellBell === tell) tellBell = undefined;
    };
  },
};
