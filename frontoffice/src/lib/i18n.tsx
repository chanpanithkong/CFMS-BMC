'use client';

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { ApiError, readStore, writeStore } from './api';
import { KM } from './km';

export type Lang = 'en' | 'km';
type Vars = Record<string, string | number>;

const STORAGE_KEY = 'cfms_fo_lang';

/** What the most common refusals mean to the person at the counter. */
const ERRORS: Record<string, string> = {
  OFFLINE: 'No connection. Check the Wi-Fi and try again.',
  UNPAID_CHECK_REMAINS: 'This table still has an unpaid bill.',
  PREPARATION_IN_PROGRESS: 'The kitchen is still preparing items for this table.',
  OPEN_SHIFT_REQUIRED: 'Open the cash drawer for this currency first.',
  SHIFT_ALREADY_OPEN: 'This drawer is already open.',
  TABLE_NOT_IN_AREA: 'The tables of this area have changed. Open the map again.',
  INVALID_PHOTO: 'This file is not a JPG, PNG or WebP picture.',
  PHOTO_TOO_LARGE: 'The picture is too large. Use a smaller one.',
  VARIANT_SOLD_OUT: 'This item is sold out.',
  PREPAY_BALANCE_UNSETTLED: 'This order must be paid before it goes to the kitchen.',
  PREPAY_REQUIRED: 'This order must be paid before it goes to the kitchen.',
  OUTSTANDING_STATION_ITEMS: 'Some items are not ready yet.',
  ALREADY_HANDED_OVER: 'This order was already handed over.',
  DISPOSITION_REQUIRED_AFTER_START: 'The kitchen has already started this item. Remove it and add a new one.',
  CLOSED_CHECK_IMMUTABLE: 'This bill is already paid.',
  CHECK_SPLIT: 'The bill is split. Undo the split before changing items.',
  PAID_PORTION_PROTECTED: 'Part of this bill is already paid.',
  PAYMENT_PENDING: 'A payment for this bill is still waiting for confirmation.',
  UNALLOCATED_SHARED_ITEMS: 'Every item needs a seat before the bill can be split by seat.',
  SEPARATION_OF_DUTIES: 'Someone else must confirm this payment.',
  TARGET_TABLE_OCCUPIED: 'That table is already taken.',
  PERMISSION_DENIED: 'Your role cannot do this.',
  DIETARY_ACK_REQUIRED: 'Read and confirm the note on this ticket first.',
  INVALID_PASSWORD: 'The password is not correct.',
  INVALID_PIN: 'Wrong PIN. Tries left: {tries_left}.',
  PIN_BLOCKED: 'Too many wrong PINs. Sign in with your password to use the PIN again.',
  PIN_NOT_ALLOWED: 'Please sign in with your password.',
  WEAK_PIN: 'This PIN is too easy to guess. Choose another one.',
  ACCOUNT_LOCKED: 'Too many wrong tries. Wait 15 minutes and try again.',
  INVALID_CREDENTIALS: 'The login name or password is not correct.',
  DEMO_PASSWORD_BLOCKED: 'The demo password no longer works. Ask an administrator for a new password.',
  DEMO_PASSWORD: 'This is the published demo password. Choose another one.',
  WEAK_PASSWORD: 'The password needs at least 8 characters, with letters and digits or signs.',
  SAME_PASSWORD: 'Choose a password that differs from the temporary one.',
  INVALID_CHALLENGE: 'This step has expired. Sign in again.',
};

const I18nContext = createContext({
  lang: 'en' as Lang,
  setLang: (_: Lang) => {},
  t: (en: string, _vars?: Vars) => en,
  /** Picks the Khmer or English text of a record. */
  pick: (en: string | null | undefined, _km?: string | null) => en ?? '',
  /** A readable sentence for anything that was thrown. */
  errorText: (_: unknown): string => '',
});

function fill(text: string, vars?: Vars) {
  return vars ? text.replace(/\{(\w+)\}/g, (all, name) => String(vars[name] ?? all)) : text;
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>('en');

  useEffect(() => {
    if (readStore(STORAGE_KEY) === 'km') setLangState('km');
  }, []);
  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  const setLang = useCallback((next: Lang) => {
    setLangState(next);
    writeStore(STORAGE_KEY, next);
  }, []);

  const value = useMemo(() => {
    const t = (en: string, vars?: Vars) => fill(lang === 'km' ? (KM[en] ?? en) : en, vars);
    return {
      lang,
      setLang,
      t,
      pick: (en: string | null | undefined, km?: string | null) => (lang === 'km' && km ? km : (en ?? '')),
      errorText: (err: unknown) => {
        if (!(err instanceof ApiError)) return t('Something went wrong. Please try again.');
        if (ERRORS[err.code]) return t(ERRORS[err.code], err.details as Vars);
        // Requirement numbers in the server's messages mean nothing to the staff
        return err.message.replace(/\s*\([^()]*\b(?:FR|AC|TS|NFR|SEC|WF|LOC|BR|Section)\b[^()]*\)/g, '');
      },
    };
  }, [lang, setLang]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export const useI18n = () => useContext(I18nContext);
