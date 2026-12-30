const HOME = "/dashboard";

/** The page someone wanted before they had to sign in. Only our own, or a link in a
 * message could send people anywhere. */
export function pageAfterSignIn(search: string, origin: string): string {
  const next = new URLSearchParams(search).get("next");
  if (!next || !URL.canParse(next, origin)) return HOME;
  const url = new URL(next, origin);
  const ours =
    url.origin === origin &&
    (url.pathname === HOME || url.pathname.startsWith(`${HOME}/`));
  return ours ? url.pathname + url.search : HOME;
}
