'use client';

import { Delete } from 'lucide-react';
import { useRef, type ReactNode } from 'react';
import { cleanAmount, money, type Currency } from '../lib/currency';
import { useI18n } from '../lib/i18n';

const KEY = 'min-h-[56px] sm:min-h-[64px] rounded-xl font-bold tabular-nums inline-flex items-center justify-center select-none transition-colors';

/** Large number keys for an amount, with ready amounts in the last column. */
export function NumberPad({ value, currency, quick, onChange }: { value: string; currency: Currency; quick: number[]; onChange: (v: string) => void }) {
  const { t } = useI18n();
  // After a ready amount, the first number starts a new one
  const fresh = useRef(false);

  const press = (key: string) => {
    const base = fresh.current ? '' : value;
    fresh.current = false;
    const next = cleanAmount(base + (key === '.' && base.includes('.') ? '' : key), currency);
    if (next.length <= 9) onChange(next);
  };
  const digit = (key: string) => (
    <Key key={key} className="bg-zinc-100 hover:bg-zinc-200 active:bg-zinc-300 text-2xl" onPress={() => press(key)}>
      {key}
    </Key>
  );
  const ready = (i: number) => {
    const amount = quick[i];
    if (amount === undefined) return <span key={`q${i}`} />;
    return (
      <Key
        key={`q${i}`}
        className={`text-sm sm:text-lg ${i === 0 ? 'bg-brand-900 hover:bg-brand-800 text-white' : 'bg-brand-50 hover:bg-brand-200 text-brand-950 border border-brand-200'}`}
        onPress={() => {
          fresh.current = true;
          onChange(currency === 'USD' ? amount.toFixed(2) : String(amount));
        }}
      >
        {money(amount, currency)}
      </Key>
    );
  };

  return (
    <div role="group" aria-label={t('Number pad')} className="grid grid-cols-[1fr_1fr_1fr_1.25fr] gap-2">
      {['1', '2', '3'].map(digit)}
      {ready(0)}
      {['4', '5', '6'].map(digit)}
      {ready(1)}
      {['7', '8', '9'].map(digit)}
      {ready(2)}
      {digit(currency === 'USD' ? '.' : '000')}
      {digit('0')}
      <Key
        className="bg-zinc-200 hover:bg-zinc-300"
        label={t('Delete last number')}
        onPress={() => {
          onChange(fresh.current ? '' : value.slice(0, -1));
          fresh.current = false;
        }}
      >
        <Delete className="w-6 h-6" />
      </Key>
      {ready(3)}
    </div>
  );
}

function Key({ className, label, onPress, children }: { className: string; label?: string; onPress: () => void; children: ReactNode }) {
  return (
    // The amount keeps the cursor, so a real keyboard works at the same time
    <button type="button" title={label} aria-label={label} onMouseDown={(e) => e.preventDefault()} onClick={onPress} className={`${KEY} ${className}`}>
      {children}
    </button>
  );
}
