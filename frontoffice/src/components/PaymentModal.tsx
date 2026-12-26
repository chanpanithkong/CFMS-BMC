'use client';

import { CheckCircle2, Printer, QrCode, Split, Undo2, Wallet } from 'lucide-react';
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { sendOrder } from '../lib/actions';
import { api, ApiError, newKey, post } from '../lib/api';
import { useApp } from '../lib/app';
import { money, type Currency } from '../lib/currency';
import { useI18n } from '../lib/i18n';
import { has, orderName, quantityText } from '../lib/orders';
import { useSession } from '../lib/session';
import type { BoardOrder, CheckDetail, Tender } from '../lib/types';
import { Spinner, useBusy } from '../lib/useBusy';
import { MoneyInput } from './MoneyInput';
import { Slip, type SlipDoc } from './Slip';
import { Button, Choice, Field, inputClass, Modal, Notice, Stepper } from './ui/kit';

type Method = 'cash_usd' | 'cash_khr' | 'qr';

const isWaiting = (p: Tender) => p.method !== 'cash' && ['pending', 'uncertain', 'verified'].includes(p.status);
const upTo = (value: number, step: number) => Math.ceil(value / step - 1e-9) * step;

/** Notes a guest is likely to hand over for this amount. */
function quickCash(due: number, currency: Currency): number[] {
  const steps = currency === 'USD' ? [1, 5, 10, 20, 50, 100] : [1000, 5000, 10000, 20000, 50000, 100000];
  return [...new Set([due, ...steps.map((s) => upTo(due, s))])].sort((a, b) => a - b).slice(0, 5);
}

export function PaymentModal({ order: opened, onClose, onDrawer }: { order: BoardOrder; onClose: () => void; onDrawer: () => void }) {
  const { board, refresh, act } = useApp();
  const { t, errorText } = useI18n();
  const { me, can } = useSession();
  const { run, is } = useBusy();
  const order = board.orders.find((o) => o.id === opened.id) ?? opened;
  const rootId = opened.check!.id;
  const [root, setRoot] = useState<CheckDetail | null>(null);
  const [check, setCheck] = useState<CheckDetail | null>(null);
  const [method, setMethod] = useState<Method>('cash_usd');
  const [amount, setAmount] = useState('');
  const [reference, setReference] = useState('');
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [splitting, setSplitting] = useState(false);
  const [parts, setParts] = useState(2);
  const [slip, setSlip] = useState(false);
  const chosen = useRef<string | null>(null);
  const attempt = useRef({ for: '', key: '' });

  const load = useCallback(async () => {
    const top = await api<CheckDetail>(`/checks/${rootId}`);
    top.children.sort((a, b) => a.doc_no.localeCompare(b.doc_no, 'en', { numeric: true }));
    let now = top;
    // The whole bill reads as settled once its last share is paid; the cashier still needs that share's change and receipt
    const shares = top.children.filter((c) => c.status !== 'closed');
    if (shares.length) {
      const pick = shares.find((c) => c.id === chosen.current) ?? shares.find((c) => c.balance_due > 0) ?? shares[0];
      chosen.current = pick.id;
      now = await api<CheckDetail>(`/checks/${pick.id}`);
    }
    setRoot(top);
    setCheck(now);
    return { top, now };
  }, [rootId]);

  useEffect(() => {
    load().catch((err) => setError(errorText(err)));
    // The language may change errorText; the bill does not need to be read again for that
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [load]);

  const shares = root?.children.filter((c) => c.status !== 'closed') ?? [];
  const paid = check ? check.balance_due <= 0 && check.status !== 'open' : false;
  const nextShare = shares.find((c) => c.balance_due > 0);
  const waiting = check?.tenders.find(isWaiting);
  const rate = board.khr_rate;
  const currency: Currency = method === 'cash_khr' ? 'KHR' : 'USD';
  const balance = check?.balance_due ?? 0;
  // The server counts change from the exact riel amount; there are no notes below 100 riel to pay it with
  const exact = currency === 'KHR' ? Math.round(balance * (rate ?? 0)) : balance;
  const due = currency === 'KHR' ? upTo(exact, 100) : balance;
  const drawerOpen = (cur?: string) => board.shifts.some((s) => s.status === 'open' && (!cur || s.currency === cur));
  const needsDrawer = method === 'qr' ? !drawerOpen() : !drawerOpen(currency);
  const mayPay = can('PAY', 'create');
  const typed = Number(amount || 0);
  const seatedAll = order.lines.every((l) => l.seats.reduce((n, s) => n + s.quantity, 0) === l.quantity);
  const seatCount = new Set(order.lines.flatMap((l) => l.seats.map((s) => s.seat_no))).size;

  /** After money came in: read the bill again, and send a prepaid order to the kitchen once it is fully paid. */
  const afterPayment = useCallback(async () => {
    const { top, now } = await load();
    const done = now.balance_due <= 0 && top.children.every((c) => c.status === 'closed' || c.balance_due <= 0);
    const fresh = (await refresh()).orders.find((o) => o.id === opened.id);
    if (done && fresh && fresh.service_policy === 'prepay' && has(fresh, 'unsent') && can('ORD', 'execute')) {
      await sendOrder(fresh.id);
      await refresh();
      setNotice('Paid and sent to the kitchen.');
    }
  }, [load, refresh, opened.id, can]);

  const guard = (id: string, fn: () => Promise<unknown>) =>
    run(id, id, async () => {
      setError('');
      try {
        await fn();
      } catch (err) {
        setError(errorText(err));
      }
    });

  // While the bank has not confirmed yet, look every few seconds
  const waitingId = waiting?.id;
  useEffect(() => {
    if (!waitingId) return;
    const timer = setInterval(() => {
      load()
        .then(({ now }) => (now.tenders.some((p) => p.id === waitingId && p.status === 'applied') ? afterPayment() : undefined))
        .catch(() => {});
    }, 4000);
    return () => clearInterval(timer);
  }, [waitingId, load, afterPayment]);

  const choose = (shareId: string) => {
    chosen.current = shareId;
    setAmount('');
    setSlip(false);
    void guard('pick', load);
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void guard('pay', async () => {
      const received = method === 'qr' ? balance : typed;
      // The same key for the same try: after a lost connection the payment is not taken twice
      const what = `${check!.id}:${method}:${received}:${balance}`;
      if (attempt.current.for !== what) attempt.current = { for: what, key: newKey() };
      const tender = await post<Tender>('/tenders', {
        check_id: check!.id,
        method: method === 'qr' ? 'qr' : 'cash',
        currency,
        received,
        auto_post: method !== 'qr',
        operation_key: attempt.current.key,
        ...(reference.trim() && method === 'qr' ? { provider_ref: reference.trim() } : {}),
      });
      attempt.current = { for: '', key: '' };
      setAmount('');
      setReference('');
      if (method === 'qr') {
        try {
          // Demo and training systems confirm the payment themselves; a real one refuses this
          await post('/payment-events/simulate', { tender_id: tender.id });
        } catch (err) {
          if (!(err instanceof ApiError && err.status === 403)) throw err;
        }
      }
      await afterPayment();
    });
  };

  const verify = () =>
    guard('verify', async () => {
      if (waiting!.status !== 'verified') await post(`/tenders/${waiting!.id}/authorize`, { provider_ref: reference.trim() || waiting!.provider_ref }, newKey());
      await post(`/tenders/${waiting!.id}/post`, {}, newKey());
      setReference('');
      await afterPayment();
    });

  const split = (body: object) =>
    guard('split', async () => {
      await post(`/checks/${rootId}/split`, body, newKey());
      chosen.current = null;
      setSplitting(false);
      await load();
      await refresh();
    });

  const undoSplit = () =>
    guard('undo', async () => {
      const list = await api<{ id: string; reversed: boolean }[]>(`/splits?source_id=${rootId}&page_size=50`);
      const active = list.find((s) => !s.reversed);
      if (active) await post(`/splits/${active.id}/reverse`, { reason: 'Split undone at the front office' }, newKey());
      chosen.current = null;
      await load();
      await refresh();
    });

  const lastCash = check?.tenders.filter((p) => p.method === 'cash' && p.status === 'applied').at(-1);
  const doc: SlipDoc | null =
    check &&
    (check.receipt
      ? { ...check.receipt.snapshot, receipt_no: check.receipt.receipt_no, at: check.receipt.created_at, bill_no: check.doc_no, table_label: opened.table_label, balance: 0 }
      : {
          order_no: opened.doc_no,
          pickup_no: opened.pickup_no,
          currency: check.currency,
          subtotal: String(check.subtotal),
          discount: String(check.discount),
          service: String(check.service),
          tax: String(check.tax),
          total: String(check.total),
          tenders: check.tenders.filter((p) => p.status === 'applied').map((p) => ({ method: p.method, currency: p.currency, received: String(p.received), change: String(p.change_amount) })),
          bill_no: check.doc_no,
          table_label: opened.table_label,
          at: board.server_time,
          balance: check.balance_due,
          ...(shares.length
            ? { share_of: root!.doc_no }
            : {
                lines: order.lines.map((l) => ({
                  label_en: l.label_en,
                  label_km: l.label_km,
                  size_code: l.size_code,
                  quantity: quantityText(l.quantity),
                  options: l.options.map((o) => o.label_en),
                  net: l.amount ?? 0,
                })),
              }),
        });

  return (
    <Modal
      title={t('Pay {order}', { order: orderName(opened) })}
      subtitle={check?.doc_no}
      wide
      onClose={onClose}
      footer={
        check && (
          <div className="flex gap-2">
            <Button tone="outline" big onClick={() => (slip ? window.print() : setSlip(true))}>
              <Printer className="w-4 h-4" /> {t(slip ? 'Print now' : paid ? 'Receipt' : 'Bill')}
            </Button>
            {paid && nextShare ? (
              <Button big className="flex-1" onClick={() => choose(nextShare.id)}>
                {t('Next share')}
              </Button>
            ) : paid || !mayPay || waiting ? (
              <Button big className="flex-1" tone={paid ? 'primary' : 'soft'} onClick={onClose}>
                {t(paid ? 'Done' : 'Close')}
              </Button>
            ) : needsDrawer ? (
              <Button big className="flex-1" onClick={onDrawer} disabled={!can('FIN', 'execute')}>
                <Wallet className="w-4 h-4" /> {t('Open cash drawer')}
              </Button>
            ) : (
              <Button big type="submit" form="fo-pay" className="flex-1" busy={is('pay')} disabled={method === 'qr' ? balance <= 0 : typed <= 0}>
                {t('Take {amount}', { amount: money(method === 'qr' ? balance : typed, currency) })}
              </Button>
            )}
          </div>
        )
      }
    >
      {!check || !root ? (
        error ? (
          <Notice tone="bad">{error}</Notice>
        ) : (
          <div className="py-12 flex justify-center">
            <Spinner className="w-6 h-6 text-brand-700" />
          </div>
        )
      ) : (
        <div className="space-y-5">
          {shares.length > 0 && (
            <div className="space-y-2">
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                {shares.map((c, i) => (
                  <button
                    key={c.id}
                    type="button"
                    aria-pressed={c.id === check.id}
                    onClick={() => choose(c.id)}
                    className={`min-h-[52px] rounded-xl border px-3 py-2 text-left text-sm ${c.id === check.id ? 'border-brand-900 ring-1 ring-brand-900 bg-brand-50' : 'border-zinc-200 hover:border-zinc-400'}`}
                  >
                    <span className="block font-semibold">{t('Share {number}', { number: i + 1 })}</span>
                    <span className="font-mono text-xs tabular-nums">
                      {c.balance_due > 0 ? money(c.balance_due, c.currency) : <span className="text-emerald-700 font-sans font-semibold">{t('Paid')}</span>}
                    </span>
                  </button>
                ))}
              </div>
              {can('BIL', 'execute') && shares.every((c) => c.paid_total <= 0 && c.balance_due > 0) && (
                <Button tone="soft" busy={is('undo')} onClick={() => void undoSplit()}>
                  <Undo2 className="w-4 h-4" /> {t('Undo split')}
                </Button>
              )}
            </div>
          )}

          <div className="rounded-2xl bg-zinc-50 border border-zinc-200 p-4 flex items-end justify-between gap-4 flex-wrap">
            <div>
              <p className="text-xs text-zinc-600">{t(paid ? 'Paid' : check.paid_total > 0 ? 'Still to pay' : 'To pay')}</p>
              <p className="font-mono text-3xl font-bold tabular-nums">{money(paid ? check.total : balance, check.currency)}</p>
              {rate && !paid && <p className="font-mono text-sm text-zinc-600 tabular-nums">{money(balance * rate, 'KHR')}</p>}
            </div>
            <dl className="text-xs text-zinc-600 space-y-0.5 min-w-[9rem]">
              <Line label={t('Subtotal')} value={money(check.subtotal, check.currency)} />
              {check.discount > 0 && <Line label={t('Discount')} value={money(-check.discount, check.currency)} />}
              {check.service > 0 && <Line label={t('Service charge')} value={money(check.service, check.currency)} />}
              {check.tax > 0 && <Line label={t('Tax')} value={money(check.tax, check.currency)} />}
            </dl>
          </div>

          {error && <Notice tone="bad">{error}</Notice>}

          {paid && (
            <Notice tone="good">
              <p className="flex items-center gap-2 font-semibold">
                <CheckCircle2 className="w-5 h-5" /> {t(notice || 'Payment complete.')}
              </p>
              {lastCash && lastCash.change_amount > 0 && (
                <p className="mt-2 text-base">
                  {t('Change')}: <span className="font-mono text-2xl font-bold tabular-nums">{money(lastCash.change_amount, lastCash.currency)}</span>
                </p>
              )}
            </Notice>
          )}

          {!paid && waiting && (
            <div className="space-y-3">
              <Notice>
                <p className="flex items-center gap-2 font-semibold">
                  <Spinner /> {t('Waiting for the bank to confirm {amount}', { amount: money(waiting.received, waiting.currency) })}
                </p>
                <p className="mt-1 text-xs">{t('A supervisor can confirm it with the reference from the bank app.')}</p>
              </Notice>
              {can('PAY', 'approve') && waiting.created_by !== me?.user.id && (
                <>
                  <Field label={t('Bank reference')}>
                    <input className={inputClass} value={reference || waiting.provider_ref || ''} onChange={(e) => setReference(e.target.value)} autoComplete="off" />
                  </Field>
                  <Button className="w-full" busy={is('verify')} disabled={!reference.trim() && !waiting.provider_ref} onClick={() => void verify()}>
                    {t('Confirm payment')}
                  </Button>
                </>
              )}
            </div>
          )}

          {!paid && !waiting && mayPay && (
            <form id="fo-pay" onSubmit={submit} className="space-y-4">
              <Choice
                label={t('How does the guest pay?')}
                value={method}
                onChange={(m) => {
                  setMethod(m);
                  setAmount('');
                }}
                options={[
                  { value: 'cash_usd', label: t('Cash $') },
                  { value: 'cash_khr', label: t('Cash ៛'), disabled: !rate },
                  { value: 'qr', label: 'KHQR' },
                ]}
              />
              {needsDrawer && <Notice>{t(method === 'qr' ? 'Open a cash drawer before taking payments.' : 'The drawer for this currency is closed. Open it before taking cash.')}</Notice>}
              {method === 'qr' ? (
                <>
                  <p className="flex items-center gap-3 text-sm">
                    <QrCode className="w-8 h-8 text-brand-800 shrink-0" />
                    {t('Show the café’s KHQR code. The guest scans it and pays {amount}.', { amount: money(balance, 'USD') })}
                  </p>
                  <Field label={t('Bank reference (optional)')}>
                    <input className={inputClass} value={reference} onChange={(e) => setReference(e.target.value)} autoComplete="off" />
                  </Field>
                </>
              ) : (
                <>
                  <MoneyInput label={t('Money received')} currency={currency} value={amount} onChange={setAmount} large />
                  <div className="flex flex-wrap gap-2">
                    {quickCash(due, currency).map((v) => (
                      <Button key={v} tone={v === due ? 'primary' : 'outline'} className="flex-1 font-mono tabular-nums" onClick={() => setAmount(currency === 'USD' ? v.toFixed(2) : String(v))}>
                        {money(v, currency)}
                      </Button>
                    ))}
                  </div>
                  {typed > 0 && (
                    <p className="flex items-baseline justify-between border-t border-zinc-200 pt-3" aria-live="polite">
                      <span className="text-sm text-zinc-600">{t(typed < exact ? 'Still to pay after this' : 'Change')}</span>
                      <span className={`font-mono text-2xl font-bold tabular-nums ${typed < exact ? 'text-amber-800' : ''}`}>{money(Math.abs(typed - exact), currency)}</span>
                    </p>
                  )}
                </>
              )}
            </form>
          )}

          {!shares.length && !paid && !waiting && check.paid_total <= 0 && can('BIL', 'execute') && (
            <div className="border-t border-zinc-200 pt-4">
              {splitting ? (
                <div className="space-y-3">
                  <div className="flex items-center justify-between gap-3 flex-wrap">
                    <Stepper label={t('Shares')} value={parts} min={2} max={20} onChange={setParts} />
                    <Button busy={is('split')} onClick={() => void split({ split_method: 'equal', parts })}>
                      {t('Split into {count} equal shares', { count: parts })}
                    </Button>
                  </div>
                  {opened.session_id && seatCount > 1 && (
                    <Button tone="outline" className="w-full" busy={is('split')} disabled={!seatedAll} onClick={() => void split({ split_method: 'by_seat' })}>
                      {t(seatedAll ? 'Split by seat' : 'Split by seat: some items have no seat')}
                    </Button>
                  )}
                </div>
              ) : (
                <Button tone="soft" onClick={() => setSplitting(true)}>
                  <Split className="w-4 h-4" /> {t('Split the bill')}
                </Button>
              )}
            </div>
          )}

          {!mayPay && !paid && !waiting && <Notice>{t('The cashier takes the payment.')}</Notice>}
          {slip && doc && <Slip doc={doc} />}
        </div>
      )}
    </Modal>
  );
}

function Line({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between gap-4">
      <dt>{label}</dt>
      <dd className="font-mono tabular-nums">{value}</dd>
    </div>
  );
}
