/** The page someone wanted before they had to sign in, if it is one of theirs. Only our
 * own, or a link in a message could send people anywhere. */
export function pageAfterSignIn(
  search: string,
  origin: string,
  home: "/dashboard" | "/staff" = "/dashboard",
): string {
  const next = new URLSearchParams(search).get("next");
  if (!next || !URL.canParse(next, origin)) return home;
  const url = new URL(next, origin);
  const theirs =
    url.origin === origin &&
    (url.pathname === home || url.pathname.startsWith(`${home}/`));
  return theirs ? url.pathname + url.search : home;
}
