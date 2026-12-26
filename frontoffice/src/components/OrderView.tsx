'use client';

import { ChevronDown, ChevronUp, Minus, Plus, Receipt, Search, Send, ShoppingBag, SlidersHorizontal, Trash2, UtensilsCrossed } from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { canSend, sendOrder } from '../lib/actions';
import { newKey, patch, post } from '../lib/api';
import { useApp, type Target } from '../lib/app';
import { money } from '../lib/currency';
import { useI18n } from '../lib/i18n';
import { has, isEditable, isPaid, itemCount, LINE_NAMES, mustPayFirst, orderName, quantityText, tableOrders } from '../lib/orders';
import { useSession } from '../lib/session';
import type { Board, BoardLine, BoardOrder, MenuItem } from '../lib/types';
import { Spinner, useBusy } from '../lib/useBusy';
import { OptionsModal, type NewLine } from './OptionsModal';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from './ui/dropdown-menu';
import { Button, Choice, Empty, iconButton, inputClass, Modal, Notice } from './ui/kit';

const targetKey = (t: Target) => (t.kind === 'table' ? t.tableId : t.kind === 'order' ? t.orderId : 'takeaway');

/** The order that new items go to. A table gets a new one when its last bill is split or paid. */
function currentOrder(board: Board, target: Target): BoardOrder | undefined {
  if (target.kind === 'order') return board.orders.find((o) => o.id === target.orderId);
  if (target.kind === 'takeaway') return undefined;
  const table = board.tables.find((tb) => tb.id === target.tableId);
  return table && tableOrders(table, board.orders).filter(isEditable).at(-1);
}

export function OrderView({ target }: { target: Target }) {
  const { board, latest, menu, loadMenu, openOrder, act, pay } = useApp();
  const { t, pick } = useI18n();
  const { can } = useSession();
  const { run, is } = useBusy();
  const [category, setCategory] = useState('all');
  const [query, setQuery] = useState('');
  const [guestNote, setGuestNote] = useState('');
  const [seat, setSeat] = useState(0);
  const [customizing, setCustomizing] = useState<MenuItem | null>(null);
  const [removing, setRemoving] = useState<BoardLine | null>(null);
  const [ticketOpen, setTicketOpen] = useState(false);
  const [waiting, setWaiting] = useState(0);

  const order = currentOrder(board, target);
  const table = target.kind === 'table' ? board.tables.find((tb) => tb.id === target.tableId) : undefined;
  const channel = target.kind === 'table' ? 'dine_in' : (order?.channel ?? 'takeaway');
  const items = menu[channel];
  const currency = order?.check?.currency ?? 'USD';
  const canPay = can('BIL') && can('PAY', 'create');
  const seated = board.tables.filter((tb) => tb.session);
  const finished = target.kind === 'order' && !order;
  const blocked = finished || (target.kind === 'table' && !table?.session) || Boolean(order && !isEditable(order));
  const seatNumbers = table?.session && can('FLR', 'create') ? Array.from({ length: table.session.guests }, (_, i) => i + 1) : [];

  useEffect(() => {
    void loadMenu(channel);
  }, [channel, loadMenu]);

  // Taps are worked off one after the other, so quick taps on a new order do not open it twice
  const chain = useRef<Promise<unknown>>(Promise.resolve());
  const created = useRef<string | null>(null);
  const targetRef = useRef(target);
  const key = targetKey(target);
  useEffect(() => {
    targetRef.current = target;
  }, [target]);
  useEffect(() => {
    created.current = null;
    setSeat(0);
    setTicketOpen(false);
  }, [key]);

  const enqueue = (work: () => Promise<unknown>) => {
    setWaiting((n) => n + 1);
    chain.current = chain.current.then(() => act(work)).finally(() => setWaiting((n) => n - 1));
  };

  const setQuantity = async (line: BoardLine, next: number) => {
    // The seats must never hold more than the line, so they shrink first and grow last
    const share = line.seats.at(-1);
    const resize = () => share && patch(`/seat-allocations/${share.id}`, { quantity: share.quantity + next - line.quantity });
    if (next < line.quantity) await resize();
    await post(`/order-lines/${line.id}/amend`, { quantity: next });
    if (next > line.quantity) await resize();
  };

  const add = (line: NewLine) => {
    const where = target;
    const seatNo = seat;
    enqueue(async () => {
      const now = targetKey(targetRef.current) === targetKey(where) || where.kind === 'takeaway' ? targetRef.current : where;
      let id = created.current ?? currentOrder(latest(), now)?.id;
      if (!id) {
        const session = where.kind === 'table' ? latest().tables.find((tb) => tb.id === where.tableId)?.session : null;
        const opened = await post(
          '/orders/open',
          where.kind === 'table' ? { channel: 'dine_in', session_id: session?.id } : { channel: 'takeaway', guest_note: guestNote.trim() || null },
          newKey(),
        );
        id = opened.id as string;
        created.current = id;
      }
      const plain = !line.optionIds.length && !line.note && !line.allergy;
      const same = plain
        ? latest()
            .orders.find((o) => o.id === id)
            ?.lines.find(
              (l) =>
                l.state === 'unsent' &&
                l.variant_id === line.variantId &&
                !l.options.length &&
                !l.note &&
                !l.dietary_flagged &&
                l.seats.length <= 1 &&
                (l.seats[0]?.seat_no ?? 0) === seatNo,
            )
        : undefined;
      if (same) return setQuantity(same, same.quantity + line.quantity);
      const made = await post('/order-lines/add', {
        order_id: id,
        variant_id: line.variantId,
        quantity: line.quantity,
        option_ids: line.optionIds,
        note: line.note || null,
        dietary_flagged: line.allergy,
      });
      if (seatNo && where.kind === 'table') {
        const session = latest().tables.find((tb) => tb.id === where.tableId)?.session;
        await post('/seat-allocations', { session_id: session?.id, line_id: made.id, seat_no: seatNo, quantity: line.quantity });
      }
      if (where.kind === 'takeaway') {
        setGuestNote('');
        openOrder({ kind: 'order', orderId: id });
      }
    });
  };

  const tap = (item: MenuItem) => {
    const sizes = item.variants.filter((v) => v.available);
    if (!sizes.length) return;
    if (item.variants.length > 1 || item.modifier_groups.some((g) => g.min_choices > 0)) setCustomizing(item);
    else add({ variantId: sizes[0].id, optionIds: [], quantity: 1, note: '', allergy: false });
  };

  const remove = (line: BoardLine, reason: string) =>
    enqueue(async () => {
      const owner = latest().orders.find((o) => o.lines.some((l) => l.id === line.id));
      await post(`/order-lines/${line.id}/void`, { reason });
      if (owner && owner.lines.length === 1 && owner.status === 'open') {
        // Nothing left and nothing sent: do not leave an empty order behind
        await post(`/orders/${owner.id}/cancel`, { reason: 'All items removed' });
        created.current = null;
        if (targetRef.current.kind === 'order') openOrder({ kind: 'takeaway' });
      }
    });

  const change = (line: BoardLine, by: number) =>
    enqueue(async () => {
      // The newest quantity counts: several taps may have come before this one
      const now = latest()
        .orders.flatMap((o) => o.lines)
        .find((l) => l.id === line.id);
      if (!now) return;
      if (now.quantity + by > 0) await setQuantity(now, now.quantity + by);
    });

  const categories = useMemo(() => [...new Set((items ?? []).map((i) => i.category))], [items]);
  const words = query.trim().toLowerCase();
  const shown = (items ?? []).filter(
    (i) => (words ? `${i.label_en} ${i.label_km} ${i.sku}`.toLowerCase().includes(words) : category === 'all' || i.category === category),
  );

  const otherOrders = table ? tableOrders(table, board.orders).filter((o) => o.id !== order?.id) : [];
  const title = table?.label ?? (order ? orderName(order) : t('New takeaway'));

  const ticket = (
    <div className="flex flex-col min-h-0 h-full">
      <div className="px-5 py-4 border-b border-zinc-200 flex items-center justify-between gap-3">
        <div>
          <h2 className="font-mono text-lg font-bold">{title}</h2>
          <p className="text-xs text-zinc-500">{order ? order.doc_no : t('No items yet')}</p>
        </div>
        {waiting > 0 && <Spinner className="w-5 h-5 text-brand-700" />}
        <button type="button" className={`${iconButton} lg:!hidden`} onClick={() => setTicketOpen(false)} title={t('Back to menu')} aria-label={t('Back to menu')}>
          <ChevronDown className="w-4 h-4" />
        </button>
      </div>
      <div className="flex-1 min-h-0 overflow-y-auto px-5 py-3 space-y-4">
        {order?.guest_note && <p className="text-sm font-semibold">{order.guest_note}</p>}
        {order && !isEditable(order) && (
          <Notice>{t(isPaid(order) ? 'This bill is already paid.' : 'The bill is split. Undo the split before changing items.')}</Notice>
        )}
        {order ? (
          <ul className="divide-y divide-zinc-100">
            {order.lines.map((l) => (
              <TicketLine
                key={l.id}
                line={l}
                currency={currency}
                editable={isEditable(order)}
                onChange={(by) => change(l, by)}
                onRemove={() => (l.state === 'unsent' ? remove(l, 'Removed before sending') : setRemoving(l))}
              />
            ))}
          </ul>
        ) : (
          <p className="py-8 text-center text-sm text-zinc-500">{t('Tap an item on the menu to add it.')}</p>
        )}
        {otherOrders.map((o) => (
          <div key={o.id} className="rounded-xl border border-zinc-200 bg-zinc-50 p-3 text-sm space-y-1">
            <div className="flex justify-between gap-2">
              <span className="font-mono text-xs text-zinc-500">{o.doc_no}</span>
              {o.check && <span className="font-mono font-semibold tabular-nums">{money(o.check.balance, o.check.currency)}</span>}
            </div>
            <p className="text-xs text-zinc-600">{o.lines.map((l) => `${quantityText(l.quantity)}× ${pick(l.label_en, l.label_km)}`).join(', ')}</p>
            {canPay && (o.check?.balance ?? 0) > 0 && (
              <Button tone="outline" className="w-full mt-2" onClick={() => pay(o.id)}>
                <Receipt className="w-4 h-4" /> {t('Pay')}
              </Button>
            )}
          </div>
        ))}
      </div>
      {order && (
        <div className="px-5 pt-4 pb-[max(1rem,env(safe-area-inset-bottom))] border-t border-zinc-200 space-y-3">
          {order.check && order.check.discount > 0 && (
            <div className="flex justify-between text-sm text-zinc-600">
              <span>{t('Discount')}</span>
              <span className="font-mono tabular-nums">{money(-order.check.discount, currency)}</span>
            </div>
          )}
          {order.check && (
            <div className="flex items-baseline justify-between">
              <span className="text-sm text-zinc-600">{t(isPaid(order) ? 'Paid' : order.check.paid > 0 ? 'Still to pay' : 'Total')}</span>
              <span className="font-mono text-2xl font-bold tabular-nums">{money(isPaid(order) ? order.check.total : order.check.balance, currency)}</span>
            </div>
          )}
          {mustPayFirst(order) && !canPay && has(order, 'unsent') && (
            <Notice>{t('The cashier takes the payment first. Then the order goes to the kitchen.')}</Notice>
          )}
          <div className="flex gap-2">
            {canSend(order) && (
              <Button
                big
                className="flex-1"
                busy={is('send')}
                disabled={waiting > 0}
                onClick={() => void run('send', 'send', () => act(() => sendOrder(order.id), t('{order} sent to the kitchen', { order: title })))}
              >
                <Send className="w-4 h-4" /> {t('Send to kitchen')}
              </Button>
            )}
            {canPay && (order.check?.balance ?? 0) > 0 && (
              <Button big tone={canSend(order) ? 'outline' : 'primary'} className={canSend(order) ? '' : 'flex-1'} disabled={waiting > 0} onClick={() => pay(order.id)}>
                <Receipt className="w-4 h-4" /> {t(mustPayFirst(order) && has(order, 'unsent') ? 'Pay and send' : 'Pay')}
              </Button>
            )}
          </div>
        </div>
      )}
    </div>
  );

  return (
    <main className="max-w-[1600px] mx-auto px-3 sm:px-6 py-4 sm:py-5 grid lg:grid-cols-12 gap-5 items-start pb-20 lg:pb-5">
      <section className="lg:col-span-8 min-w-0 space-y-4">
        <div className="bg-white border border-zinc-200 rounded-2xl p-3.5 shadow-2xs space-y-3">
          <div className="flex flex-wrap items-center gap-2">
            {can('FLR') && (
              <Choice
                label={t('Kind of order')}
                value={channel === 'dine_in' ? 'dine_in' : 'takeaway'}
                onChange={(v) => {
                  if (v === 'takeaway') openOrder({ kind: 'takeaway' });
                  else if (seated.length) openOrder({ kind: 'table', tableId: seated[0].id });
                }}
                options={[
                  { value: 'dine_in', label: t('Dine in'), disabled: !seated.length },
                  { value: 'takeaway', label: t('Takeaway') },
                ]}
              />
            )}
            {table && (
              <DropdownMenu>
                <DropdownMenuTrigger title={t('Table')} className={`${iconButton} font-mono font-bold text-sm`}>
                  {table.label} <ChevronDown className="w-4 h-4 text-zinc-400" />
                </DropdownMenuTrigger>
                <DropdownMenuContent>
                  {seated.map((tb) => (
                    <DropdownMenuItem key={tb.id} selected={tb.id === table.id} onClick={() => openOrder({ kind: 'table', tableId: tb.id })}>
                      <span className="font-mono">{tb.label}</span> · {t('{count} guests', { count: tb.session!.guests })}
                    </DropdownMenuItem>
                  ))}
                </DropdownMenuContent>
              </DropdownMenu>
            )}
            {target.kind === 'order' && order && (
              <Button tone="soft" onClick={() => openOrder({ kind: 'takeaway' })}>
                <ShoppingBag className="w-4 h-4" /> {t('New takeaway')}
              </Button>
            )}
            <label className="relative flex-1 min-w-[180px]">
              <Search className="w-4 h-4 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
              <input
                type="search"
                aria-label={t('Search the menu')}
                placeholder={t('Search the menu')}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                className={`${inputClass} pl-9`}
              />
            </label>
          </div>
          {target.kind === 'takeaway' && (
            <input
              aria-label={t('Guest name or phone')}
              placeholder={t('Guest name or phone (optional)')}
              maxLength={120}
              value={guestNote}
              onChange={(e) => setGuestNote(e.target.value)}
              className={inputClass}
            />
          )}
          {seatNumbers.length > 0 && (
            <div className="flex items-center gap-1.5 flex-wrap">
              <span className="text-xs font-medium text-zinc-500 mr-1">{t('Seat')}</span>
              {[0, ...seatNumbers].map((n) => (
                <button
                  key={n}
                  type="button"
                  aria-pressed={seat === n}
                  onClick={() => setSeat(n)}
                  className={`min-w-[40px] min-h-[38px] px-2.5 rounded-lg text-xs font-semibold tabular-nums ${
                    seat === n ? 'bg-brand-900 text-white' : 'bg-zinc-100 text-zinc-700 hover:bg-zinc-200'
                  }`}
                >
                  {n || t('Shared')}
                </button>
              ))}
            </div>
          )}
        </div>

        {target.kind === 'table' && !table?.session ? (
          <Empty icon={<UtensilsCrossed className="w-6 h-6" />} title={t('Nobody sits at this table')} text={t('Seat the guests on the tables screen first.')} />
        ) : finished ? (
          <div className="space-y-3">
            <Empty icon={<ShoppingBag className="w-6 h-6" />} title={t('This order is finished')} />
            <Button className="w-full" onClick={() => openOrder({ kind: 'takeaway' })}>
              {t('New takeaway')}
            </Button>
          </div>
        ) : (
          <>
            {!words && (
              <div className="flex gap-1.5 overflow-x-auto no-scrollbar -mx-3 px-3 sm:mx-0 sm:px-0 sm:flex-wrap" role="group" aria-label={t('Categories')}>
                {['all', ...categories].map((c) => (
                  <button
                    key={c}
                    type="button"
                    aria-pressed={c === category}
                    onClick={() => setCategory(c)}
                    className={`min-h-[42px] px-3.5 rounded-xl border text-sm font-medium whitespace-nowrap inline-flex items-center gap-2 ${
                      c === category ? 'bg-brand-900 text-white border-brand-900' : 'bg-white text-zinc-700 border-zinc-200 hover:border-zinc-400'
                    }`}
                  >
                    {t(c === 'all' ? 'All' : c)}
                    <span className={`text-[11px] tabular-nums ${c === category ? 'text-white/80' : 'text-zinc-500'}`}>
                      {c === 'all' ? items?.length : items?.filter((i) => i.category === c).length}
                    </span>
                  </button>
                ))}
              </div>
            )}
            {!items ? (
              <div className="py-16 flex justify-center">
                <Spinner className="w-6 h-6 text-brand-700" />
              </div>
            ) : shown.length ? (
              <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
                {shown.map((item) => (
                  <MenuCard
                    key={item.id}
                    item={item}
                    currency={currency}
                    disabled={blocked}
                    count={order ? itemCount(order.lines.filter((l) => l.state === 'unsent' && item.variants.some((v) => v.id === l.variant_id))) : 0}
                    onTap={() => tap(item)}
                    onCustomize={() => setCustomizing(item)}
                  />
                ))}
              </div>
            ) : (
              <Empty icon={<Search className="w-6 h-6" />} title={t('Nothing found')} />
            )}
          </>
        )}
      </section>

      <aside
        aria-label={t('Order')}
        className="hidden lg:block lg:col-span-4 bg-white border border-zinc-200 rounded-2xl shadow-xs sticky top-20 max-h-[calc(100dvh-6.5rem)] overflow-hidden"
      >
        <div className="flex flex-col max-h-[calc(100dvh-6.5rem)]">{ticket}</div>
      </aside>

      {/* Phones: a bar with the total that opens the order */}
      {order && !ticketOpen && (
        <button
          type="button"
          onClick={() => setTicketOpen(true)}
          className="lg:hidden fixed inset-x-3 bottom-[calc(66px+env(safe-area-inset-bottom))] md:bottom-4 z-30 min-h-[54px] px-4 rounded-2xl bg-brand-900 text-white font-semibold shadow-lg flex items-center justify-between"
        >
          <span className="inline-flex items-center gap-2">
            <ChevronUp className="w-4 h-4" /> {title} · {t('{count} items', { count: quantityText(itemCount(order.lines)) })}
          </span>
          <span className="inline-flex items-center gap-2 font-mono tabular-nums">
            {waiting > 0 && <Spinner />}
            {order.check && money(order.check.balance, currency)}
          </span>
        </button>
      )}
      {ticketOpen && (
        <div className="lg:hidden fixed inset-0 z-40 flex items-end bg-zinc-950/40" onClick={(e) => e.target === e.currentTarget && setTicketOpen(false)}>
          <div role="dialog" aria-label={title} className="pos-sheet w-full max-h-[88dvh] bg-white rounded-t-2xl overflow-hidden flex flex-col">
            {ticket}
          </div>
        </div>
      )}

      {customizing && (
        <OptionsModal
          item={customizing}
          currency={currency}
          onClose={() => setCustomizing(null)}
          onAdd={(line) => {
            setCustomizing(null);
            add(line);
          }}
        />
      )}
      {removing && (
        <RemoveModal
          line={removing}
          onClose={() => setRemoving(null)}
          onRemove={(reason) => {
            remove(removing, reason);
            setRemoving(null);
          }}
        />
      )}
    </main>
  );
}

function MenuCard({
  item,
  currency,
  disabled,
  count,
  onTap,
  onCustomize,
}: {
  item: MenuItem;
  currency: string;
  disabled: boolean;
  count: number;
  onTap: () => void;
  onCustomize: () => void;
}) {
  const { t, pick, lang } = useI18n();
  const prices = item.variants.map((v) => v.effective_price);
  const soldOut = !item.variants.some((v) => v.available);
  const off = disabled || soldOut;
  return (
    <article className={`relative bg-white border border-zinc-200 rounded-2xl shadow-2xs flex flex-col ${off ? 'opacity-60' : 'hover:border-zinc-400'}`}>
      <button type="button" disabled={off} onClick={onTap} className="flex-1 text-left p-3.5 pb-2 flex flex-col gap-1 rounded-2xl disabled:cursor-not-allowed">
        <span className="flex items-center justify-between gap-2 text-[11px] text-zinc-500">
          <span>{t(item.category)}</span>
          {count > 0 && (
            <span className="min-w-[22px] h-[22px] px-1.5 rounded-full bg-brand-900 text-white font-bold inline-flex items-center justify-center tabular-nums">{quantityText(count)}</span>
          )}
        </span>
        <span className="text-sm sm:text-base font-semibold text-zinc-950 leading-snug">{pick(item.label_en, item.label_km)}</span>
        <span className="text-xs text-zinc-500 line-clamp-1" lang={lang === 'km' ? 'en' : 'km'}>
          {lang === 'km' ? item.label_en : item.label_km}
        </span>
      </button>
      <div className="px-3.5 pb-3 flex items-end justify-between gap-2">
        <span>
          <span className="block font-mono font-bold text-sm tabular-nums">
            {Math.min(...prices) !== Math.max(...prices) && <span className="font-sans text-xs font-medium text-zinc-500">{t('from')} </span>}
            {money(Math.min(...prices), currency)}
          </span>
          <span className="block text-[11px] text-zinc-500">
            {soldOut ? <span className="font-semibold text-red-700">{t('Sold out')}</span> : item.variants.length > 1 ? t('{count} sizes', { count: item.variants.length }) : ' '}
          </span>
        </span>
        <button type="button" disabled={off} onClick={onCustomize} title={t('Options and note')} aria-label={`${t('Options and note')}: ${pick(item.label_en, item.label_km)}`} className={iconButton}>
          <SlidersHorizontal className="w-4 h-4" />
        </button>
      </div>
    </article>
  );
}

function TicketLine({ line, currency, editable, onChange, onRemove }: { line: BoardLine; currency: string; editable: boolean; onChange: (by: number) => void; onRemove: () => void }) {
  const { t, pick } = useI18n();
  const { can } = useSession();
  const unsent = line.state === 'unsent';
  const name = pick(line.label_en, line.label_km);
  const mayEdit = editable && can('ORD', 'execute');
  const small = 'w-10 h-10 rounded-lg border border-zinc-200 bg-white hover:bg-zinc-100 inline-flex items-center justify-center text-zinc-800 disabled:opacity-40';
  return (
    <li className="py-3 space-y-2">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-semibold">
            {!unsent && <span className="font-mono text-xs text-zinc-500 mr-1.5">{quantityText(line.quantity)}×</span>}
            {name} <span className="font-normal text-zinc-500 text-xs">{line.size_code}</span>
          </p>
          {line.options.length > 0 && <p className="text-xs text-zinc-600">{line.options.map((o) => pick(o.label_en, o.label_km)).join(', ')}</p>}
          {(line.note || line.dietary_flagged) && (
            <p className={`text-xs ${line.dietary_flagged ? 'font-semibold text-red-700' : 'text-amber-800'}`}>
              {line.dietary_flagged ? `${t('Allergy')}${line.note ? ': ' : ''}` : ''}
              {line.note}
            </p>
          )}
          {line.seats.length > 0 && (
            <p className="text-[11px] text-zinc-500">
              {t('Seat')} {line.seats.map((s) => s.seat_no).join(', ')}
            </p>
          )}
        </div>
        <div className="text-right shrink-0">
          {line.amount !== undefined && <p className="font-mono text-sm font-semibold tabular-nums">{line.is_comp ? t('Free of charge') : money(line.amount, currency)}</p>}
          {!unsent && <p className="text-[11px] text-zinc-500">{t(LINE_NAMES[line.state])}</p>}
        </div>
      </div>
      {mayEdit && unsent && (
        <div className="flex items-center justify-between">
          <div className="inline-flex items-center gap-1.5">
            <button type="button" className={small} disabled={line.quantity <= 1} aria-label={`${t('Less')}: ${name}`} onClick={() => onChange(-1)}>
              <Minus className="w-4 h-4" />
            </button>
            <span className="w-8 text-center font-mono font-semibold tabular-nums">{quantityText(line.quantity)}</span>
            <button type="button" className={small} aria-label={`${t('More')}: ${name}`} onClick={() => onChange(1)}>
              <Plus className="w-4 h-4" />
            </button>
          </div>
          <button type="button" className={`${small} text-red-700`} title={t('Remove')} aria-label={`${t('Remove')}: ${name}`} onClick={onRemove}>
            <Trash2 className="w-4 h-4" />
          </button>
        </div>
      )}
      {mayEdit && !unsent && line.state !== 'served' && (
        <button type="button" onClick={onRemove} className="min-h-[36px] text-xs font-semibold text-red-700 inline-flex items-center gap-1.5">
          <Trash2 className="w-3.5 h-3.5" /> {t('Remove')}
        </button>
      )}
    </li>
  );
}

const REASONS = ['Guest changed their mind', 'Entered by mistake', 'Waited too long', 'Item not right'];

function RemoveModal({ line, onClose, onRemove }: { line: BoardLine; onClose: () => void; onRemove: (reason: string) => void }) {
  const { t, pick } = useI18n();
  const [reason, setReason] = useState('');
  const started = line.state === 'preparing' || line.state === 'ready';
  return (
    <Modal
      title={t('Remove {item}?', { item: pick(line.label_en, line.label_km) })}
      onClose={onClose}
      footer={
        <Button big tone="danger" className="w-full" disabled={!reason.trim()} onClick={() => onRemove(reason.trim())}>
          <Trash2 className="w-4 h-4" /> {t('Remove')}
        </Button>
      }
    >
      <div className="space-y-4">
        {started && <Notice>{t('The kitchen has already started it. It will be recorded as waste.')}</Notice>}
        <div className="grid grid-cols-2 gap-2">
          {REASONS.map((r) => (
            <Button key={r} tone={reason === r ? 'primary' : 'outline'} aria-pressed={reason === r} onClick={() => setReason(r)}>
              {t(r)}
            </Button>
          ))}
        </div>
        <input
          aria-label={t('Another reason')}
          placeholder={t('Another reason')}
          maxLength={200}
          className={inputClass}
          value={REASONS.includes(reason) ? '' : reason}
          onChange={(e) => setReason(e.target.value)}
        />
      </div>
    </Modal>
  );
}
