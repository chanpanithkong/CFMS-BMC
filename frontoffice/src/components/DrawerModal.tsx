'use client';

import { Wallet } from 'lucide-react';
import { useState } from 'react';
import { ApiError, newKey, post } from '../lib/api';
import { useApp } from '../lib/app';
import { money, type Currency } from '../lib/currency';
import { useI18n } from '../lib/i18n';
import { since } from '../lib/orders';
import { useSession } from '../lib/session';
import type { BoardShift } from '../lib/types';
import { useBusy } from '../lib/useBusy';
import { MoneyInput } from './MoneyInput';
import { Button, Choice, Empty, Field, inputClass, Modal, Notice } from './ui/kit';

/** Opening and closing the cash drawers. Each till has one drawer in dollars and one in riel. */
export function DrawerModal({ onClose }: { onClose: () => void }) {
  const { board, refresh } = useApp();
  const { t, errorText } = useI18n();
  const { me, can } = useSession();
  const { run, is } = useBusy();
  const terminals = (me?.terminals ?? []).filter((x) => x.outlet_id === board.outlet.id);
  const [terminal, setTerminal] = useState(board.shifts[0]?.terminal_id ?? terminals[0]?.id ?? '');
  const [floats, setFloats] = useState<Record<Currency, string>>({ USD: '', KHR: '' });
  const [closing, setClosing] = useState<BoardShift | null>(null);
  const [error, setError] = useState('');

  const mayWork = can('FIN', 'execute');
  const openHere = (currency: Currency) => board.shifts.some((s) => s.terminal_id === terminal && s.currency === currency);

  const open = (currency: Currency) =>
    run(currency, currency, async () => {
      setError('');
      try {
        await post('/shifts/start', { terminal_id: terminal, currency, float_amount: Number(floats[currency] || 0) }, newKey());
        setFloats((f) => ({ ...f, [currency]: '' }));
      } catch (err) {
        setError(errorText(err));
      }
      await refresh().catch(() => {});
    });

  if (closing) {
    return (
      <CloseDrawer
        shift={board.shifts.find((s) => s.id === closing.id) ?? closing}
        onBack={() => setClosing(null)}
        onClose={onClose}
      />
    );
  }

  return (
    <Modal title={t('Cash drawer')} onClose={onClose}>
      <div className="space-y-5">
        {error && <Notice tone="bad">{error}</Notice>}
        {board.shifts.length ? (
          <ul className="space-y-2">
            {board.shifts.map((s) => (
              <li key={s.id} className="border border-zinc-200 rounded-xl p-3.5 flex items-center justify-between gap-3">
                <div className="min-w-0 text-sm">
                  <p className="font-semibold">
                    {t(s.currency === 'USD' ? 'Dollar drawer' : 'Riel drawer')} <span className="font-mono text-xs font-normal text-zinc-500">{s.terminal_code}</span>
                  </p>
                  <p className="text-xs text-zinc-600">
                    {s.cashier_name} · {since(s.opened_at, new Date(board.server_time).getTime())} · {t('Opened with {amount}', { amount: money(s.float_amount, s.currency) })}
                  </p>
                  {s.status === 'counted' && <p className="text-xs font-semibold text-amber-800">{t('Waiting for a supervisor')}</p>}
                </div>
                {mayWork && (
                  <Button tone="outline" onClick={() => setClosing(s)}>
                    {t(s.status === 'counted' ? 'Review' : 'Close drawer')}
                  </Button>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <Empty icon={<Wallet className="w-6 h-6" />} title={t('No drawer is open')} text={t('Open a drawer before taking payments.')} />
        )}

        {mayWork && terminals.length > 0 && (
          <div className="border-t border-zinc-200 pt-4 space-y-4">
            {terminals.length > 1 && (
              <Choice label={t('Till')} value={terminal} onChange={setTerminal} options={terminals.map((x) => ({ value: x.id, label: x.terminal_code }))} />
            )}
            {(['USD', 'KHR'] as const)
              .filter((c) => !openHere(c))
              .map((c) => (
                <div key={c} className="flex items-end gap-2">
                  <div className="flex-1">
                    <MoneyInput
                      label={t(c === 'USD' ? 'Dollars in the drawer now' : 'Riel in the drawer now')}
                      currency={c}
                      value={floats[c]}
                      onChange={(v) => setFloats((f) => ({ ...f, [c]: v }))}
                    />
                  </div>
                  <Button className="min-h-[46px]" busy={is(c)} onClick={() => void open(c)}>
                    {t('Open drawer')}
                  </Button>
                </div>
              ))}
          </div>
        )}
      </div>
    </Modal>
  );
}

function CloseDrawer({ shift, onBack, onClose }: { shift: BoardShift; onBack: () => void; onClose: () => void }) {
  const { refresh } = useApp();
  const { t, errorText } = useI18n();
  const { me, can } = useSession();
  const { run, is } = useBusy();
  const [counted, setCounted] = useState('');
  const [note, setNote] = useState('');
  const [error, setError] = useState('');
  const [difference, setDifference] = useState<number | null>(null);
  const [closed, setClosed] = useState(false);
  // A second person with approval rights may accept a difference; the cashier of the drawer may not
  const reviewer = can('FIN', 'approve') && shift.cashier_id !== me?.user.id;
  const review = shift.status === 'counted' && reviewer;

  const submit = () =>
    run('close', 'close', async () => {
      setError('');
      try {
        await post(`/shifts/${shift.id}/close`, { ...(counted ? { counted: Number(counted) } : {}), disposition_note: note.trim() || null }, newKey());
        setClosed(true);
      } catch (err) {
        if (err instanceof ApiError && err.code === 'VARIANCE_REVIEW_REQUIRED') setDifference(Number(err.details.difference));
        else setError(errorText(err));
      }
      await refresh().catch(() => {});
    });

  return (
    <Modal
      title={t(shift.currency === 'USD' ? 'Close the dollar drawer' : 'Close the riel drawer')}
      subtitle={`${shift.terminal_code} · ${shift.cashier_name}`}
      onClose={onClose}
      footer={
        <div className="flex gap-2">
          <Button big tone="soft" onClick={onBack}>
            {t('Back')}
          </Button>
          {!closed && (
            <Button big className="flex-1" busy={is('close')} disabled={review ? !note.trim() : !counted} onClick={() => void submit()}>
              {t('Close drawer')}
            </Button>
          )}
        </div>
      }
    >
      {closed ? (
        <Notice tone="good">{t('The drawer is closed.')}</Notice>
      ) : (
        <div className="space-y-4">
          <p className="text-sm text-zinc-600">{t(review ? 'Count again if needed, and write why the drawer does not match.' : 'Count all the money in the drawer, including the money you started with.')}</p>
          <MoneyInput label={t(review ? 'New count (optional)' : 'Money counted')} currency={shift.currency} value={counted} onChange={setCounted} large />
          <Field label={t(review ? 'Reason for the difference' : 'Note (optional)')}>
            <textarea rows={2} maxLength={300} className={`${inputClass} py-2.5`} value={note} onChange={(e) => setNote(e.target.value)} />
          </Field>
          {error && <Notice tone="bad">{error}</Notice>}
          {difference !== null && (
            <Notice>
              {t(difference < 0 ? 'The drawer is {amount} short. Count again, or ask a supervisor to review it.' : 'The drawer has {amount} too much. Count again, or ask a supervisor to review it.', {
                amount: money(Math.abs(difference), shift.currency),
              })}
            </Notice>
          )}
        </div>
      )}
    </Modal>
  );
}
