'use client';

import { Ban, Check, Search } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api, post } from '../lib/api';
import { useApp } from '../lib/app';
import { useI18n } from '../lib/i18n';
import type { SoldOutItem } from '../lib/types';
import { Spinner, useBusy } from '../lib/useBusy';
import { Choice, Empty, inputClass, Modal, Notice } from './ui/kit';

/** Marks what ran out. Every tablet of this outlet stops selling it within seconds. */
export function SoldOutModal({ onClose }: { onClose: () => void }) {
  const { refresh } = useApp();
  const { t, pick, errorText } = useI18n();
  const { run, is } = useBusy();
  const [items, setItems] = useState<SoldOutItem[] | null>(null);
  const [until, setUntil] = useState<'today' | 'manual'>('today');
  const [query, setQuery] = useState('');
  const [error, setError] = useState('');

  useEffect(() => {
    api<SoldOutItem[]>('/front-office/sold-out').then(setItems, (err) => setError(errorText(err)));
    // Read once; every change answers with the new list
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // The list has one state, so changes go one after the other
  const mark = (key: string, ids: string[], soldOut: boolean) =>
    run('mark', key, async () => {
      setError('');
      try {
        setItems(await post<SoldOutItem[]>('/front-office/sold-out', { variant_ids: ids, sold_out: soldOut, only_today: until === 'today' }));
        await refresh().catch(() => {});
      } catch (err) {
        setError(errorText(err));
      }
    });

  const words = query.trim().toLowerCase();
  const shown = (items ?? []).filter((i) => `${i.label_en} ${i.label_km}`.toLowerCase().includes(words));
  const out = (items ?? []).filter((i) => i.variants.some((v) => v.sold_out)).length;

  const row = (item: SoldOutItem) => {
    const gone = item.variants.filter((v) => v.sold_out);
    const all = gone.length === item.variants.length;
    const last = gone.at(-1)?.sold_out;
    const button = (key: string, label: string, ids: string[], off: boolean) => (
      <button
        key={key}
        type="button"
        aria-pressed={off}
        aria-label={`${pick(item.label_en, item.label_km)} ${label}: ${t(off ? 'Sold out' : 'On sale')}`}
        disabled={is('mark')}
        onClick={() => void mark(key, ids, !off)}
        className={`min-h-[52px] min-w-[116px] px-3 rounded-xl border-2 text-sm font-bold inline-flex items-center justify-center gap-2 transition-colors disabled:opacity-60 ${
          off ? 'border-red-600 bg-red-600 text-white' : 'border-zinc-200 bg-white text-zinc-800 hover:border-zinc-400'
        }`}
      >
        {is('mark', key) ? <Spinner /> : off ? <Ban className="w-4 h-4" /> : <Check className="w-4 h-4 text-emerald-700" />}
        {label}
      </button>
    );
    return (
      <li key={item.id} className="py-3 flex flex-wrap items-center gap-x-4 gap-y-2">
        <div className="flex-1 min-w-[170px]">
          <p className="text-base font-semibold leading-tight">{pick(item.label_en, item.label_km)}</p>
          {last && (
            <p className="mt-0.5 text-xs text-red-700">
              {t(last.only_today ? 'Back tomorrow' : 'Until somebody switches it on')}
              {last.by && ` · ${last.by}`}
            </p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {item.variants.length === 1
            ? button(item.id, t(all ? 'Sold out' : 'On sale'), [item.variants[0].id], all)
            : [
                ...item.variants.map((v) => button(v.id, pick(v.label_en, v.label_km) || v.size_code, [v.id], Boolean(v.sold_out))),
                button(item.id, t('All sizes'), item.variants.map((v) => v.id), all),
              ]}
        </div>
      </li>
    );
  };

  return (
    <Modal title={t('Sold out')} subtitle={t('Tap what ran out. Tap again to sell it.')} full onClose={onClose}>
      <div className="mx-auto max-w-3xl space-y-3">
        <div className="flex flex-wrap items-center gap-2">
          <Choice
            label={t('How long')}
            value={until}
            onChange={setUntil}
            options={[
              { value: 'today', label: t('Only today') },
              { value: 'manual', label: t('Until I switch it on') },
            ]}
          />
          <label className="relative flex-1 min-w-[160px]">
            <Search className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input type="search" aria-label={t('Search the menu')} placeholder={t('Search the menu')} value={query} onChange={(e) => setQuery(e.target.value)} className={`${inputClass} pl-9`} />
          </label>
        </div>
        {error && <Notice tone="bad">{error}</Notice>}
        {items && out > 0 && <p className="text-sm font-semibold text-red-700">{t('{count} items sold out', { count: out })}</p>}
        {!items ? (
          !error && (
            <div className="py-16 flex justify-center">
              <Spinner className="w-6 h-6 text-brand-700" />
            </div>
          )
        ) : shown.length ? (
          <ul className="divide-y divide-zinc-200">{shown.map(row)}</ul>
        ) : (
          <Empty icon={<Search className="w-6 h-6" />} title={t('Nothing found')} />
        )}
      </div>
    </Modal>
  );
}
