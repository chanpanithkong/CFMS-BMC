'use client';

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import {
  api,
  ApiError,
  clearTokens,
  deviceToken,
  hasTokens,
  PERSON,
  pinSignIn,
  post,
  readStore,
  refreshTokens,
  saveDeviceToken,
  setSignedOutHandler,
  storeTokens,
  writeStore,
  type Tokens,
} from './api';
import type { Me } from './types';

const LAST_TOUCH = 'cfms_fo_last_touch';

interface Session {
  /** undefined while the saved sign-in is being checked */
  me: Me | null | undefined;
  /** The saved sign-in could not be checked because the server did not answer */
  offline: boolean;
  /** idle: nobody touched the screen; switch: somebody asked for another person */
  locked: false | 'idle' | 'switch';
  can: (module: string, action?: string) => boolean;
  signIn: (tokens: Tokens) => Promise<void>;
  signOut: () => Promise<void>;
  switchOutlet: (id: string) => Promise<void>;
  unlock: (secret: { password: string } | { pin: string }) => Promise<void>;
  lock: () => void;
  signInWithPin: (userId: string, pin: string) => Promise<void>;
  setPin: (password: string, pin: string) => Promise<void>;
  removePin: () => Promise<void>;
  forgetDevice: () => Promise<void>;
  retry: () => void;
}

const SessionContext = createContext<Session>(null as unknown as Session);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const [offline, setOffline] = useState(false);
  const [locked, setLocked] = useState<Session['locked']>(false);

  const load = useCallback(async () => {
    if (!hasTokens()) return setMe(null);
    try {
      setMe(await api<Me>('/auth/me'));
      setOffline(false);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) setMe(null);
      else setOffline(true);
    }
  }, []);

  useEffect(() => {
    setSignedOutHandler(() => setMe(null));
    void load();
  }, [load]);

  // Another window of this app switched the person: this one shows the same person
  const myId = me?.user.id;
  useEffect(() => {
    if (myId) writeStore(PERSON, myId);
    const onStorage = (e: StorageEvent) => {
      if (e.key === PERSON && e.newValue && e.newValue !== myId) void load();
    };
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
  }, [myId, load]);

  // The same idle lock as the back office (SEC-10). The time of the last touch is stored, so a reload does not skip it.
  const idleMs = (me?.tenant?.idle_lock_minutes || 15) * 60_000;
  const signedIn = Boolean(me);
  useEffect(() => {
    if (!signedIn) return;
    const check = () => {
      if (Date.now() - Number(readStore(LAST_TOUCH) ?? Date.now()) > idleMs) setLocked((was) => was || 'idle');
    };
    let written = 0;
    const touched = () => {
      // Checked first: a touch after the time is up must not count as activity
      check();
      if (Date.now() - written < 5000) return;
      if (Date.now() - Number(readStore(LAST_TOUCH) ?? Date.now()) > idleMs) return;
      written = Date.now();
      writeStore(LAST_TOUCH, String(written));
    };
    check();
    const timer = setInterval(check, 10_000);
    window.addEventListener('pointerdown', touched, true);
    window.addEventListener('keydown', touched, true);
    return () => {
      clearInterval(timer);
      window.removeEventListener('pointerdown', touched, true);
      window.removeEventListener('keydown', touched, true);
    };
  }, [signedIn, idleMs]);

  const value = useMemo<Session>(
    () => ({
      me,
      offline,
      locked,
      can: (module, action = 'view') => {
        const p = me?.permissions?.[module];
        if (!p) return false;
        return action === 'execute' ? Boolean(p.execute || p.manage || p.approve) : Boolean(p[action]);
      },
      signIn: async (tokens) => {
        storeTokens(tokens);
        writeStore(LAST_TOUCH, String(Date.now()));
        setLocked(false);
        setMe(await api<Me>('/auth/me'));
      },
      signOut: async () => {
        await post('/auth/logout').catch(() => {});
        clearTokens();
        setLocked(false);
        setMe(null);
      },
      switchOutlet: async (id) => {
        if (await refreshTokens(id)) await load();
      },
      unlock: async (secret) => {
        await post('/auth/unlock', secret);
        writeStore(LAST_TOUCH, String(Date.now()));
        setLocked(false);
      },
      lock: () => {
        // A reload must not open the screen again
        writeStore(LAST_TOUCH, '0');
        setLocked('switch');
      },
      signInWithPin: async (userId, pin) => {
        await pinSignIn(userId, pin);
        writeStore(LAST_TOUCH, String(Date.now()));
        const next = await api<Me>('/auth/me');
        setLocked(false);
        setMe(next);
      },
      setPin: async (password, pin) => {
        const { device_token } = await post<{ device_token: string }>('/auth/pin', { password, pin, device_token: deviceToken() });
        saveDeviceToken(device_token);
        await load();
      },
      removePin: async () => {
        await api('/auth/pin', { method: 'DELETE' });
        await load();
      },
      forgetDevice: () => post('/auth/pin/forget-device', { device_token: deviceToken() }),
      retry: () => void load(),
    }),
    [me, offline, locked, load],
  );

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>;
}

export const useSession = () => useContext(SessionContext);
