import { useEffect, useEffectEvent } from "react";

/**
 * Runs check again and again, each time after the last one has finished. Stops
 * while the page is hidden, and checks at once when it is looked at again.
 */
export function usePolling(
  check: () => Promise<void>,
  everyMs: number,
  enabled = true,
) {
  const latestCheck = useEffectEvent(check);

  useEffect(() => {
    if (!enabled) return;
    let stopped = false;
    let checking = false;
    let timer: ReturnType<typeof setTimeout>;

    async function run() {
      clearTimeout(timer);
      if (stopped || checking || document.hidden) return;
      checking = true;
      try {
        await latestCheck();
      } finally {
        checking = false;
        if (!stopped) timer = setTimeout(run, everyMs);
      }
    }

    timer = setTimeout(run, everyMs);
    document.addEventListener("visibilitychange", run);
    return () => {
      stopped = true;
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", run);
    };
  }, [everyMs, enabled]);
}
