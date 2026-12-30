import { useSyncExternalStore } from "react";

const never = () => () => {};

/** False on the server and for the first moment, when window can't be used yet */
export function useInBrowser(): boolean {
  return useSyncExternalStore(
    never,
    () => true,
    () => false,
  );
}
