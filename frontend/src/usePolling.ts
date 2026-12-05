import { useEffect } from "react";

export function usePolling(
  callback: () => void,
  active: boolean,
  intervalMs = 2_000,
): void {
  useEffect(() => {
    if (!active) {
      return;
    }
    const timer = window.setInterval(callback, intervalMs);
    return () => window.clearInterval(timer);
  }, [active, callback, intervalMs]);
}
