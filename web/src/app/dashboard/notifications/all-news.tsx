"use client";

import { useEffect, useEffectEvent, useRef, useState } from "react";
import { flushSync } from "react-dom";

import { NewsRow } from "@/components/news-row";
import { Button } from "@/components/ui/button";
import { getSignedIn } from "@/lib/api";
import { allNewsPath, theList, withLatest, type NewsPage } from "@/lib/news";

/** Everything that is kept, newest first. The bell says when there is something new */
export function AllNews({ first }: { first: NewsPage }) {
  const [list, setList] = useState(first);
  const [problem, setProblem] = useState<"new" | "more">();
  const [loadingMore, setLoadingMore] = useState(false);
  const rows = useRef<HTMLUListElement>(null);
  const cameBefore = useRef(false);

  async function refresh() {
    try {
      const latest = await getSignedIn<NewsPage>(allNewsPath());
      setList((shown) => withLatest(shown, latest));
      setProblem(undefined);
    } catch {
      setProblem("new");
    }
  }

  const start = useEffectEvent(() => {
    // The page is kept while someone looks at another one
    if (cameBefore.current) {
      setList((shown) => ({
        ...shown,
        news: shown.news.map((line) => ({ ...line, new: false })),
      }));
      void refresh();
    }
    cameBefore.current = true;
  });
  const latestRefresh = useEffectEvent(refresh);
  useEffect(() => {
    start();
    return theList.show(() => latestRefresh());
  }, []);

  async function loadMore() {
    const last = list.news.at(-1);
    setLoadingMore(true);
    setProblem(undefined);
    try {
      const more = await getSignedIn<NewsPage>(allNewsPath(last));
      let from = 0;
      flushSync(() =>
        setList((shown) => {
          // It started over meanwhile, so these no longer follow
          if (shown.news.at(-1)?.id !== last?.id) return shown;
          from = shown.news.length;
          return { news: [...shown.news, ...more.news], more: more.more };
        }),
      );
      // The button may be gone now, so go on from the first one that was added
      rows.current?.children[from]
        ?.querySelector("a")
        ?.focus({ preventScroll: true });
    } catch {
      setProblem("more");
    } finally {
      setLoadingMore(false);
    }
  }

  return (
    <>
      {problem && (
        <div role="alert" className="flex flex-wrap items-center gap-3">
          <p className="text-destructive">
            {problem === "new"
              ? "We can't check for new notifications right now."
              : "We couldn't load more notifications."}
          </p>
          <Button
            variant="outline"
            className="h-11 px-4"
            onClick={problem === "new" ? refresh : loadMore}
          >
            Try again
          </Button>
        </div>
      )}
      {!list.news.length && (
        <p role="status">
          Nothing yet. When something happens in your business, it shows here.
        </p>
      )}
      {list.news.length > 0 && (
        <ul ref={rows} className="divide-y border-y">
          {list.news.map((line) => (
            <NewsRow key={line.id} line={line} fresh={line.new} />
          ))}
        </ul>
      )}
      {list.more && (
        <Button
          variant="outline"
          className="h-11 self-start px-4"
          disabled={loadingMore}
          onClick={loadMore}
        >
          {loadingMore ? "Loading…" : "Show more"}
        </Button>
      )}
    </>
  );
}
