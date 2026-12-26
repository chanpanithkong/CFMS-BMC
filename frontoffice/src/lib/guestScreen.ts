import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, hasTokens, put, readStore, writeStore } from './api';

/** What the guest pays right now: the bill or one share of it. */
export interface GuestPayment {
  check_id: string;
  method: 'cash' | 'qr' | null;
}

/** Shorter than the time after which the server takes a silent till's order off the screen. */
const REPEAT_MS = 20_000;

/** Keeps the customer screen of this till up to date. The link belongs to this device and outlet, not to a person. */
export function useGuestScreen(outletId: string | undefined, orderId: string | null, payment: GuestPayment | null) {
  const key = `cfms_fo_customer_screen.${outletId}`;
  const [screenId, setScreenId] = useState<string | null>(null);
  const chain = useRef<Promise<unknown>>(Promise.resolve());

  useEffect(() => setScreenId(outletId ? readStore(key) : null), [key, outletId]);

  const link = useCallback(
    (id: string | null) => {
      writeStore(key, id);
      setScreenId(id);
    },
    [key],
  );

  const send = useCallback(
    (body: object) => {
      // One after the other, so an older order never replaces a newer one
      chain.current = chain.current.then(async () => {
        if (!screenId || !hasTokens()) return;
        await put(`/front-office/customer-screens/${screenId}`, body).catch((err) => {
          if (err instanceof ApiError && err.code === 'SCREEN_NOT_FOUND') link(null);
        });
      });
    },
    [screenId, link],
  );

  const checkId = payment?.check_id ?? null;
  const method = payment?.method ?? null;
  useEffect(() => {
    if (!screenId) return;
    const show = () => send({ order_id: orderId, check_id: checkId, method });
    show();
    const timer = setInterval(show, REPEAT_MS);
    return () => clearInterval(timer);
  }, [screenId, orderId, checkId, method, send]);

  // Locked or signed out: nothing stays on the screen
  useEffect(() => () => send({ order_id: null }), [send]);

  return { screenId, link };
}
