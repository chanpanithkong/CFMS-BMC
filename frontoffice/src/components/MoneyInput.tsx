'use client';

import { ChangeEvent } from 'react';
import { cleanAmount, Currency, groupAmount } from '../lib/currency';

interface MoneyInputProps {
  label: string;
  currency: Currency;
  /** Plain number text without separators, for example "1234.50". */
  value: string;
  onChange: (value: string) => void;
  required?: boolean;
  large?: boolean;
  /** Typed on the number pad of the page: the tablet's own keyboard stays closed. */
  pad?: boolean;
}

/** Amount field that shows $1,234.50 or 71,100៛ while typing. */
export function MoneyInput({
  label,
  currency,
  value,
  onChange,
  required,
  large,
  pad,
}: MoneyInputProps) {
  const handleChange = (e: ChangeEvent<HTMLInputElement>) => {
    const el = e.target;
    const fromEnd = el.value.length - (el.selectionStart ?? el.value.length);
    onChange(cleanAmount(el.value, currency));
    // Separators come and go while typing, so keep the cursor beside the same digit.
    requestAnimationFrame(() => {
      const pos = Math.max(0, el.value.length - fromEnd);
      if (document.activeElement === el) el.setSelectionRange(pos, pos);
    });
  };

  return (
    <label className="block">
      <span className="text-xs font-medium text-zinc-600">{label}</span>
      <span
        className={`mt-1.5 flex items-center gap-2 border border-zinc-300 rounded-xl bg-white px-4 focus-within:border-brand-800 focus-within:ring-2 focus-within:ring-brand-800/20 ${
          large ? 'min-h-[60px]' : 'min-h-[46px]'
        }`}
      >
        {currency === 'USD' && (
          <span className={`text-zinc-500 ${large ? 'text-2xl' : 'text-sm'}`}>$</span>
        )}
        <input
          type="text"
          inputMode={pad ? 'none' : currency === 'USD' ? 'decimal' : 'numeric'}
          autoFocus={pad}
          autoComplete="off"
          required={required}
          placeholder={currency === 'USD' ? '0.00' : '0'}
          value={groupAmount(value)}
          onChange={handleChange}
          onFocus={(e) => e.target.select()}
          onBlur={() => {
            if (!pad && value && currency === 'USD') onChange(Number(value).toFixed(2));
          }}
          className={`w-full min-w-0 bg-transparent text-right tabular-nums text-zinc-950 focus:outline-none ${
            large ? 'text-3xl font-bold' : 'text-sm font-medium'
          }`}
        />
        {currency === 'KHR' && (
          <span className={`text-zinc-500 ${large ? 'text-2xl' : 'text-sm'}`}>៛</span>
        )}
      </span>
    </label>
  );
}
