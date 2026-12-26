'use client';

import { X } from 'lucide-react';
import { useEffect, useRef, type ButtonHTMLAttributes, type ReactNode } from 'react';
import { useI18n } from '../../lib/i18n';
import { Spinner } from '../../lib/useBusy';

const TONES = {
  primary: 'bg-brand-900 hover:bg-brand-800 text-white disabled:bg-zinc-300 disabled:text-white shadow-xs',
  outline: 'border border-zinc-300 bg-white hover:bg-zinc-50 text-zinc-800 disabled:text-zinc-400',
  soft: 'bg-zinc-100 hover:bg-zinc-200 text-zinc-800 disabled:text-zinc-400',
  danger: 'border border-red-200 bg-white hover:bg-red-50 text-red-700 disabled:text-red-300',
};

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  tone?: keyof typeof TONES;
  busy?: boolean;
  big?: boolean;
}

export function Button({ tone = 'primary', busy, big, disabled, className = '', children, ...props }: ButtonProps) {
  return (
    <button
      type="button"
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={`inline-flex items-center justify-center gap-2 rounded-xl font-semibold transition-colors disabled:cursor-not-allowed ${
        big ? 'min-h-[52px] px-5 text-base' : 'min-h-[42px] px-4 py-2 text-sm'
      } ${TONES[tone]} ${className}`}
      {...props}
    >
      {busy && <Spinner />}
      {children}
    </button>
  );
}

export const iconButton =
  'min-w-[40px] min-h-[40px] px-2.5 rounded-xl border border-zinc-200 bg-white hover:bg-zinc-50 text-zinc-700 inline-flex items-center justify-center gap-1.5 transition-colors shadow-2xs disabled:opacity-50';

export const inputClass =
  'w-full min-h-[46px] px-3.5 text-sm border border-zinc-300 rounded-xl bg-white text-zinc-950 placeholder:text-zinc-400 focus:outline-none focus:border-brand-800 focus:ring-2 focus:ring-brand-800/20';

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block">
      <span className="text-xs font-medium text-zinc-600">{label}</span>
      <span className="mt-1.5 block">{children}</span>
    </label>
  );
}

/** One of a few choices, as a row of buttons. */
export function Choice<T extends string | number>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: { value: T; label: ReactNode; disabled?: boolean }[];
  onChange: (v: T) => void;
}) {
  return (
    <div role="group" aria-label={label} className="flex gap-1 p-1 rounded-xl bg-zinc-100 overflow-x-auto no-scrollbar">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          aria-pressed={o.value === value}
          disabled={o.disabled}
          onClick={() => onChange(o.value)}
          className={`flex-1 min-h-[38px] px-3 rounded-lg text-xs sm:text-sm font-semibold whitespace-nowrap transition-colors disabled:opacity-40 ${
            o.value === value ? 'bg-white text-zinc-950 shadow-xs' : 'text-zinc-600 hover:text-zinc-950'
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Notice({ tone = 'warn', children }: { tone?: 'warn' | 'bad' | 'good'; children: ReactNode }) {
  const tones = {
    warn: 'bg-amber-50 border-amber-200 text-amber-900',
    bad: 'bg-red-50 border-red-200 text-red-800',
    good: 'bg-emerald-50 border-emerald-200 text-emerald-900',
  };
  return (
    <div role={tone === 'bad' ? 'alert' : 'status'} className={`rounded-xl border p-3 text-sm ${tones[tone]}`}>
      {children}
    </div>
  );
}

export function Empty({ icon, title, text }: { icon: ReactNode; title: string; text?: string }) {
  return (
    <div className="bg-white border border-zinc-200 rounded-2xl p-10 text-center shadow-2xs">
      <div className="mx-auto mb-3 w-fit text-zinc-400">{icon}</div>
      <p className="text-sm font-semibold text-zinc-900">{title}</p>
      {text && <p className="text-xs text-zinc-500 mt-1">{text}</p>}
    </div>
  );
}

const openModals: HTMLElement[] = [];

/** A window that rises from the bottom on phones and sits in the middle on tablets. */
export function Modal({
  title,
  subtitle,
  full,
  onClose,
  footer,
  children,
}: {
  title: string;
  subtitle?: ReactNode;
  /** Covers the whole screen. */
  full?: boolean;
  onClose: () => void;
  footer?: ReactNode;
  children: ReactNode;
}) {
  const { t } = useI18n();
  const box = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  useEffect(() => {
    close.current = onClose;
  });

  useEffect(() => {
    const el = box.current!;
    const before = document.activeElement as HTMLElement | null;
    openModals.push(el);
    document.body.style.overflow = 'hidden';
    el.focus();
    const onKey = (e: KeyboardEvent) => {
      // Only the top window, when one opened another
      if (openModals[openModals.length - 1] !== el) return;
      if (e.key === 'Escape') close.current();
      if (e.key !== 'Tab') return;
      const stops = [...el.querySelectorAll<HTMLElement>('button:not(:disabled),input:not(:disabled),textarea,a[href]')];
      const last = stops[stops.length - 1];
      if (e.shiftKey && (document.activeElement === stops[0] || document.activeElement === el)) {
        e.preventDefault();
        last?.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        stops[0]?.focus();
      }
    };
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
      openModals.splice(openModals.indexOf(el), 1);
      if (!openModals.length) document.body.style.overflow = '';
      before?.focus?.();
    };
  }, []);

  return (
    <div
      className={`fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-zinc-950/50 ${full ? '' : 'sm:p-4'}`}
      onPointerDown={(e) => e.target === e.currentTarget && onClose()}
    >
      <div
        ref={box}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        tabIndex={-1}
        className={`pos-sheet w-full flex flex-col bg-white focus:outline-none ${full ? 'h-dvh' : 'sm:max-w-lg max-h-[92dvh] rounded-t-2xl sm:rounded-2xl shadow-xl'}`}
      >
        <div className="flex items-start justify-between gap-3 px-5 py-4 border-b border-zinc-200">
          <div className="min-w-0">
            <h2 className="text-base sm:text-lg font-bold text-zinc-950">{title}</h2>
            {subtitle && <p className="text-xs text-zinc-500 mt-0.5">{subtitle}</p>}
          </div>
          <button type="button" onClick={onClose} title={t('Close')} aria-label={t('Close')} className={iconButton}>
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="flex-1 min-h-0 overflow-y-auto px-5 py-4">{children}</div>
        {footer && <div className="px-5 pt-4 border-t border-zinc-200 pb-[max(1rem,env(safe-area-inset-bottom))]">{footer}</div>}
      </div>
    </div>
  );
}

export function Stepper({
  value,
  min = 1,
  max = 99,
  label,
  onChange,
}: {
  value: number;
  min?: number;
  max?: number;
  label: string;
  onChange: (v: number) => void;
}) {
  const { t } = useI18n();
  const button = 'w-11 h-11 rounded-xl border border-zinc-300 bg-white hover:bg-zinc-50 text-xl leading-none font-medium disabled:opacity-40';
  return (
    <div role="group" aria-label={label} className="inline-flex items-center gap-1.5">
      <button type="button" className={button} disabled={value <= min} aria-label={t('Less')} onClick={() => onChange(value - 1)}>
        −
      </button>
      <span className="w-9 text-center text-lg font-bold tabular-nums" aria-live="polite">
        {value}
      </span>
      <button type="button" className={button} disabled={value >= max} aria-label={t('More')} onClick={() => onChange(value + 1)}>
        +
      </button>
    </div>
  );
}
