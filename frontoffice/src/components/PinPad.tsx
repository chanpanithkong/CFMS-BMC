'use client';

import { Delete } from 'lucide-react';
import { useEffect, useRef } from 'react';
import { useI18n } from '../lib/i18n';
import { Spinner } from '../lib/useBusy';

export const PIN_LENGTH = 4;

const KEY =
  'min-h-[64px] rounded-2xl bg-zinc-100 hover:bg-zinc-200 active:bg-zinc-300 text-2xl font-bold tabular-nums inline-flex items-center justify-center select-none transition-colors disabled:opacity-50';

/** Large keys for a PIN. A real keyboard works too. The last digit sends it. */
export function PinPad({ value, busy, onChange, onFull }: { value: string; busy: boolean; onChange: (v: string) => void; onFull: (pin: string) => void }) {
  const { t } = useI18n();
  // Two quick taps can come before the next drawing, so the digits are kept here as well
  const typed = useRef(value);
  useEffect(() => {
    typed.current = value;
  }, [value]);

  const press = (key: string) => {
    if (busy || (key !== '' && typed.current.length >= PIN_LENGTH)) return;
    typed.current = key === '' ? typed.current.slice(0, -1) : typed.current + key;
    onChange(typed.current);
    if (typed.current.length === PIN_LENGTH) onFull(typed.current);
  };
  const latest = useRef(press);
  useEffect(() => {
    latest.current = press;
  });
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      if (/^\d$/.test(e.key)) latest.current(e.key);
      else if (e.key === 'Backspace') latest.current('');
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  return (
    <div>
      <div role="status" aria-label={t('{count} of {total} digits', { count: value.length, total: PIN_LENGTH })} className="h-8 flex items-center justify-center gap-4">
        {busy ? (
          <Spinner className="w-6 h-6 text-brand-800" />
        ) : (
          Array.from({ length: PIN_LENGTH }, (_, i) => (
            <span key={i} className={`w-4 h-4 rounded-full border-2 ${i < value.length ? 'bg-brand-900 border-brand-900' : 'border-zinc-400'}`} />
          ))
        )}
      </div>
      <div role="group" aria-label={t('Number pad')} className="mt-5 grid grid-cols-3 gap-2.5">
        {['1', '2', '3', '4', '5', '6', '7', '8', '9', '', '0'].map((k) =>
          k === '' ? (
            <span key="gap" />
          ) : (
            <button key={k} type="button" className={KEY} disabled={busy} onClick={() => press(k)}>
              {k}
            </button>
          ),
        )}
        <button type="button" className={KEY} disabled={busy} title={t('Delete last number')} aria-label={t('Delete last number')} onClick={() => press('')}>
          <Delete className="w-6 h-6" />
        </button>
      </div>
    </div>
  );
}
