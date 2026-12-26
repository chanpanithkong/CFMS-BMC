'use client';

import { Check } from 'lucide-react';
import { useState } from 'react';
import { money } from '../lib/currency';
import { useI18n } from '../lib/i18n';
import type { MenuItem } from '../lib/types';
import { Button, inputClass, Modal, Stepper } from './ui/kit';

export interface NewLine {
  variantId: string;
  optionIds: string[];
  quantity: number;
  note: string;
  allergy: boolean;
}

/** Size, choices, quantity and note of one item. */
export function OptionsModal({ item, currency, onAdd, onClose }: { item: MenuItem; currency: string; onAdd: (line: NewLine) => void; onClose: () => void }) {
  const { t, pick } = useI18n();
  const sizes = item.variants;
  const [variantId, setVariantId] = useState((sizes.find((v) => v.available) ?? sizes[0]).id);
  const [chosen, setChosen] = useState<Record<string, string[]>>({});
  const [quantity, setQuantity] = useState(1);
  const [note, setNote] = useState('');
  const [allergy, setAllergy] = useState(false);

  const groups = item.modifier_groups.filter((g) => g.options.length);
  const missing = groups.filter((g) => (chosen[g.id]?.length ?? 0) < g.min_choices);
  const variant = sizes.find((v) => v.id === variantId)!;
  const extras = groups.flatMap((g) => g.options.filter((o) => chosen[g.id]?.includes(o.id)));
  const total = (variant.effective_price + extras.reduce((sum, o) => sum + o.price_delta, 0)) * quantity;

  const toggle = (groupId: string, optionId: string, max: number) =>
    setChosen((prev) => {
      const now = prev[groupId] ?? [];
      if (now.includes(optionId)) return { ...prev, [groupId]: now.filter((x) => x !== optionId) };
      // One choice only: the new one replaces the old one
      if (max === 1) return { ...prev, [groupId]: [optionId] };
      return now.length >= max ? prev : { ...prev, [groupId]: [...now, optionId] };
    });

  const pill = (on: boolean) =>
    `min-h-[48px] px-3.5 py-2 rounded-xl border text-sm text-left flex items-center justify-between gap-2 transition-colors disabled:opacity-40 ${
      on ? 'border-brand-900 bg-brand-50 text-brand-950 font-semibold ring-1 ring-brand-900' : 'border-zinc-200 bg-white hover:border-zinc-400'
    }`;

  return (
    <Modal
      title={pick(item.label_en, item.label_km)}
      subtitle={item.sku}
      onClose={onClose}
      footer={
        <div className="flex items-center gap-3">
          <Stepper label={t('Quantity')} value={quantity} onChange={setQuantity} />
          <Button
            big
            className="flex-1 !px-3"
            disabled={!variant.available || missing.length > 0 || (allergy && !note.trim())}
            onClick={() => onAdd({ variantId, optionIds: extras.map((o) => o.id), quantity, note: note.trim(), allergy })}
          >
            {allergy && !note.trim() ? t('Write the allergy in the note') : missing.length ? t('Choose: {group}', { group: pick(missing[0].group_name, missing[0].group_name_km) }) : `${t('Add')} · ${money(total, currency)}`}
          </Button>
        </div>
      }
    >
      <div className="space-y-5">
        {sizes.length > 1 && (
          <fieldset>
            <legend className="text-sm font-semibold mb-2">{t('Size')}</legend>
            <div className="grid grid-cols-2 gap-2">
              {sizes.map((v) => (
                <button key={v.id} type="button" disabled={!v.available} aria-pressed={v.id === variantId} onClick={() => setVariantId(v.id)} className={pill(v.id === variantId)}>
                  <span>
                    {pick(v.label_en, v.label_km)}
                    {!v.available && <span className="block text-xs text-red-700">{t('Sold out')}</span>}
                  </span>
                  <span className="font-mono tabular-nums">{money(v.effective_price, currency)}</span>
                </button>
              ))}
            </div>
          </fieldset>
        )}
        {groups.map((g) => (
          <fieldset key={g.id}>
            <legend className="text-sm font-semibold mb-2">
              {pick(g.group_name, g.group_name_km)}{' '}
              <span className={`text-xs font-medium ${missing.includes(g) ? 'text-rose-700' : 'text-zinc-500'}`}>
                {g.min_choices > 0
                  ? t('Required · choose {count}', { count: g.min_choices })
                  : g.max_choices > 1
                    ? t('Optional · up to {count}', { count: g.max_choices })
                    : t('Optional')}
              </span>
            </legend>
            <div className="grid grid-cols-2 gap-2">
              {g.options.map((o) => {
                const on = Boolean(chosen[g.id]?.includes(o.id));
                return (
                  <button key={o.id} type="button" aria-pressed={on} onClick={() => toggle(g.id, o.id, g.max_choices)} className={pill(on)}>
                    <span className="flex items-center gap-1.5">
                      {on && <Check className="w-4 h-4 shrink-0" />} {pick(o.label_en, o.label_km)}
                    </span>
                    {o.price_delta !== 0 && (
                      <span className="font-mono text-xs tabular-nums whitespace-nowrap">
                        {o.price_delta > 0 ? '+' : ''}
                        {money(o.price_delta, currency)}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
          </fieldset>
        ))}
        <div className="space-y-2">
          <label className="block text-sm font-semibold" htmlFor="fo-note">
            {t('Note for the kitchen')}
          </label>
          <textarea id="fo-note" rows={2} maxLength={200} value={note} onChange={(e) => setNote(e.target.value)} className={`${inputClass} py-2.5`} />
          <label className="flex items-center gap-3 min-h-[44px] text-sm">
            <input type="checkbox" checked={allergy} onChange={(e) => setAllergy(e.target.checked)} className="w-5 h-5 accent-red-600" />
            <span>
              <span className="font-semibold">{t('Allergy')}</span>
              <span className="block text-xs text-zinc-500">{t('The kitchen must confirm the note before it starts.')}</span>
            </span>
          </label>
        </div>
      </div>
    </Modal>
  );
}
