import { getSignedIn, postSignedIn } from "./api";

/** One line of the list behind the bell */
export type NewsLine = {
  id: string;
  title: string;
  text: string;
  path: string;
  simulated: boolean;
  /** Its name, for someone in more than one */
  shop: string | null;
  created_at: string;
  new: boolean;
};

export type News = {
  /** Stops at 100 */
  new: number;
  /** Send this back once these were seen. Null when there are none */
  up_to: string | null;
  news: NewsLine[];
};

export const NEWS_PATH = "/notifications";

export const getNews = () => getSignedIn<News>(NEWS_PATH);

export const seeNews = (up_to: string) =>
  postSignedIn<News>(`${NEWS_PATH}/seen`, { up_to });

export const countText = (count: number) => (count > 99 ? "99+" : `${count}`);
