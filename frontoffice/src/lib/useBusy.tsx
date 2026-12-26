'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { Loader2 } from 'lucide-react';

/** Long enough to be seen, so a fast answer doesn't look like nothing happened. */
const MIN_VISIBLE_MS = 450;

/**
 * Tracks running actions by record id, so several tickets or tables can wait at the same time.
 * `is(id)` disables every button of that record; `is(id, action)` marks the button that was tapped.
 */
export function useBusy() {
  const [busy, setBusy] = useState<Record<string, string>>({});
  const running = useRef(new Set<string>());
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const run = useCallback(
    async (id: string, action: string, fn: () => unknown) => {
      if (running.current.has(id)) return; // a second tap while waiting does nothing
      running.current.add(id);
      setBusy((prev) => ({ ...prev, [id]: action }));
      try {
        await Promise.all([
          fn(),
          new Promise((done) => setTimeout(done, MIN_VISIBLE_MS)),
        ]);
      } finally {
        running.current.delete(id);
        if (mounted.current) {
          setBusy((prev) => {
            const next = { ...prev };
            delete next[id];
            return next;
          });
        }
      }
    },
    [],
  );
  const is = (id: string, action?: string) =>
    action ? busy[id] === action : id in busy;
  return { run, is };
}

export function Spinner({ className = 'w-4 h-4' }: { className?: string }) {
  return (
    <Loader2 aria-hidden="true" className={`${className} shrink-0 pos-spin`} />
  );
}
