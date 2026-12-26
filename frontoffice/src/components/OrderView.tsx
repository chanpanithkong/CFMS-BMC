'use client';

import { Ban, ChevronDown, ChevronUp, Minus, Plus, Receipt, Search, Send, ShoppingBag, SlidersHorizontal, Trash2, UtensilsCrossed } from 'lucide-react';
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { canSend, sendOrder } from '../lib/actions';
import { newKey, patch, photoUrl, post } from '../lib/api';
import { useApp, type Target } from '../lib/app';
import { categoryColor, type CategoryColor } from '../lib/colors';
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
export function currentOrder(board: Board, target: Target): BoardOrder | undefined {
  if (target.kind === 'order') return board.orders.find((o) => o.id === target.orderId);
  if (target.kind === 'takeaway') return undefined;
  const table = board.tables.find((tb) => tb.id === target.tableId);
  return table && tableOrders(table, board.orders).filter(isEditable).at(-1);
}

export function OrderView({ target }: { target: Target }) {
  const { board, latest, menu, loadMenu, openOrder, act, pay, openSoldOut } = useApp();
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

  // Without any picture the tiles stay low, so more of the menu fits
  const photos = (items ?? []).some((i) => i.photo);

  const otherOrders = table ? tableOrders(table, board.orders).filter((o) => o.id !== order?.id) : [];
  const title = table?.label ?? (order ? orderName(order) : t('New takeaway'));

  const prepay = (order ? order.service_policy : channel === 'dine_in' ? board.outlet.table_service_policy : board.outlet.counter_service_policy) === 'prepay';
  const balance = order?.check?.balance ?? 0;
  const action = '!min-h-[60px] !text-lg flex-1 !px-3';

  const ticket = (
    <div className="flex-1 flex flex-col min-h-0">
      <div className="px-4 py-3 border-b border-zinc-200 flex items-center justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-xl font-bold truncate">{title}</h2>
          <p className="text-xs text-zinc-500 truncate">{order ? [order.doc_no, order.guest_note].filter(Boolean).join(' · ') : t('No items yet')}</p>
        </div>
        {waiting > 0 && <Spinner className="w-5 h-5 text-brand-700" />}
        <button type="button" className={`${iconButton} md:!hidden`} onClick={() => setTicketOpen(false)} title={t('Back to menu')} aria-label={t('Back to menu')}>
          <ChevronDown className="w-4 h-4" />
        </button>
      </div>
      <TicketBody lines={order?.lines.length ?? 0}>
        {order && !isEditable(order) && (
          <Notice>{t(isPaid(order) ? 'This bill is already paid.' : 'The bill is split. Undo the split before changing items.')}</Notice>
        )}
        {order ? (
          <ul className="divide-y divide-zinc-200">
            {order.lines.map((l) => (
              <TicketLine
                key={l.id}
                line={l}
                soldOut={board.sold_out.includes(l.variant_id)}
                currency={currency}
                editable={isEditable(order)}
                onChange={(by) => change(l, by)}
                onRemove={() => (l.state === 'unsent' ? remove(l, 'Removed before sending') : setRemoving(l))}
              />
            ))}
          </ul>
        ) : (
          <p className="py-16 text-center text-sm text-zinc-500">{t('Tap an item on the menu to add it.')}</p>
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
      </TicketBody>
      <div className="px-4 pt-3 pb-[max(1rem,env(safe-area-inset-bottom))] border-t-2 border-zinc-200 bg-zinc-50 space-y-3">
        <div>
          {order?.check && order.check.discount > 0 && (
            <div className="flex justify-between text-sm text-zinc-600">
              <span>{t('Discount')}</span>
              <span className="font-mono tabular-nums">{money(-order.check.discount, currency)}</span>
            </div>
          )}
          <div className="flex items-baseline justify-between">
            <span className="text-base font-semibold text-zinc-700">{t(order && isPaid(order) ? 'Paid' : (order?.check?.paid ?? 0) > 0 ? 'Still to pay' : 'Total')}</span>
            <span className="font-mono text-3xl font-bold tabular-nums">{money(order && isPaid(order) ? order.check!.total : balance, currency)}</span>
          </div>
        </div>
        {order && mustPayFirst(order) && !canPay && has(order, 'unsent') && <Notice>{t('The cashier takes the payment first. Then the order goes to the kitchen.')}</Notice>}
        <div className="flex gap-2">
          {(!prepay || (order && canSend(order))) && (
            <Button
              big
              className={action}
              busy={is('send')}
              disabled={waiting > 0 || !order || !canSend(order)}
              onClick={() => order && void run('send', 'send', () => act(() => sendOrder(order.id), t('{order} sent to the kitchen', { order: title })))}
            >
              <Send className="w-5 h-5" /> {t('Send')}
            </Button>
          )}
          {canPay && (
            <Button
              big
              className={`${action} !bg-emerald-700 hover:!bg-emerald-800 disabled:!bg-zinc-300`}
              disabled={waiting > 0 || balance <= 0}
              onClick={() => order && pay(order.id)}
            >
              <Receipt className="w-5 h-5" /> {t(prepay ? 'Pay and send' : 'Pay')}
            </Button>
          )}
        </div>
      </div>
    </div>
  );

  return (
    <main className="md:h-full md:flex">
      <section className="flex-1 min-w-0 md:overflow-y-auto px-3 sm:px-4 pb-24 md:pb-6">
        <div className="[@media(min-height:600px)]:sticky top-[61px] md:top-0 z-20 -mx-3 sm:-mx-4 px-3 sm:px-4 pt-3 pb-3 bg-[var(--pos-bg)] space-y-2.5">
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
                <DropdownMenuTrigger title={t('Table')} className={`${iconButton} !min-h-[46px] font-bold text-base`}>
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
              <Button tone="outline" className="min-h-[46px]" onClick={() => openOrder({ kind: 'takeaway' })}>
                <Plus className="w-4 h-4" /> {t('New takeaway')}
              </Button>
            )}
            {target.kind === 'takeaway' && (
              <input
                aria-label={t('Guest name or phone')}
                placeholder={t('Guest name or phone (optional)')}
                maxLength={120}
                value={guestNote}
                onChange={(e) => setGuestNote(e.target.value)}
                className={`${inputClass} !w-auto flex-1 min-w-[180px]`}
              />
            )}
            <label className="relative flex-1 min-w-[150px]">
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
            <button type="button" onClick={openSoldOut} title={t('Mark sold out items')} aria-label={t('Mark sold out items')} className={`${iconButton} !min-h-[46px] font-semibold text-sm`}>
              <Ban className="w-4 h-4 text-red-700" />
              <span className="hidden sm:inline">{t('Sold out')}</span>
            </button>
          </div>
          {seatNumbers.length > 0 && (
            <div className="flex items-center gap-1.5 overflow-x-auto no-scrollbar">
              <span className="text-sm font-medium text-zinc-600 mr-1">{t('Seat')}</span>
              {[0, ...seatNumbers].map((n) => (
                <button
                  key={n}
                  type="button"
                  aria-pressed={seat === n}
                  onClick={() => setSeat(n)}
                  className={`min-w-[44px] min-h-[42px] px-3 rounded-lg text-sm font-semibold tabular-nums shrink-0 ${
                    seat === n ? 'bg-zinc-900 text-white' : 'bg-white border border-zinc-200 text-zinc-700'
                  }`}
                >
                  {n || t('Shared')}
                </button>
              ))}
            </div>
          )}
          {!words && !blocked && (
            <div className="flex gap-2 overflow-x-auto no-scrollbar sm:grid sm:grid-cols-[repeat(auto-fit,minmax(104px,1fr))]" role="group" aria-label={t('Categories')}>
              {['all', ...categories].map((c) => {
                const color = c === 'all' ? { solid: 'bg-zinc-900 text-white', soft: 'bg-zinc-200 text-zinc-900' } : categoryColor(c, categories);
                return (
                  <button
                    key={c}
                    type="button"
                    aria-pressed={c === category}
                    onClick={() => setCategory(c)}
                    className={`min-h-[52px] min-w-[84px] shrink-0 px-3 rounded-xl text-base font-bold whitespace-nowrap transition-colors ${c === category ? color.solid : color.soft}`}
                  >
                    {t(c === 'all' ? 'All' : c)}
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {target.kind === 'table' && !table?.session ? (
          <Empty icon={<UtensilsCrossed className="w-6 h-6" />} title={t('Nobody sits at this table')} text={t('Seat the guests on the tables screen first.')} />
        ) : finished ? (
          <div className="space-y-3">
            <Empty icon={<ShoppingBag className="w-6 h-6" />} title={t('This order is finished')} />
            <Button big className="w-full" onClick={() => openOrder({ kind: 'takeaway' })}>
              {t('New takeaway')}
            </Button>
          </div>
        ) : !items ? (
          <div className="py-16 flex justify-center">
            <Spinner className="w-6 h-6 text-brand-700" />
          </div>
        ) : shown.length ? (
          <div className="grid grid-cols-[repeat(auto-fill,minmax(148px,1fr))] gap-2.5">
            {shown.map((item) => (
              <MenuCard
                key={item.id}
                item={item}
                photos={photos}
                currency={currency}
                color={categoryColor(item.category, categories)}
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
      </section>

      <aside aria-label={t('Order')} className="hidden md:flex w-[320px] lg:w-[380px] shrink-0 bg-white border-l border-zinc-200">
        {ticket}
      </aside>

      {/* Phones: a bar with the total that opens the order */}
      {order && !ticketOpen && (
        <button
          type="button"
          onClick={() => setTicketOpen(true)}
          className="md:hidden fixed inset-x-3 bottom-[calc(66px+env(safe-area-inset-bottom))] z-30 min-h-[60px] px-4 rounded-2xl bg-brand-900 text-white text-base font-bold shadow-lg flex items-center justify-between"
        >
          <span className="inline-flex items-center gap-2">
            <ChevronUp className="w-5 h-5" /> {title} · {t('{count} items', { count: quantityText(itemCount(order.lines)) })}
          </span>
          <span className="inline-flex items-center gap-2 font-mono text-lg tabular-nums">
            {waiting > 0 && <Spinner />}
            {order.check && money(order.check.balance, currency)}
          </span>
        </button>
      )}
      {ticketOpen && (
        <div className="md:hidden fixed inset-0 z-40 flex items-end bg-zinc-950/40" onClick={(e) => e.target === e.currentTarget && setTicketOpen(false)}>
          <div role="dialog" aria-label={title} className="pos-sheet w-full h-[92dvh] bg-white rounded-t-2xl overflow-hidden flex">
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

/** The list of the ticket. A new item at the end is scrolled into view. */
function TicketBody({ lines, children }: { lines: number; children: ReactNode }) {
  const box = useRef<HTMLDivElement>(null);
  const before = useRef(lines);
  useEffect(() => {
    if (lines > before.current) box.current?.scrollTo({ top: box.current.scrollHeight });
    before.current = lines;
  }, [lines]);
  return (
    <div ref={box} className="flex-1 min-h-0 overflow-y-auto px-4 py-1 space-y-3">
      {children}
    </div>
  );
}

function MenuCard({
  item,
  photos,
  currency,
  color,
  disabled,
  count,
  onTap,
  onCustomize,
}: {
  item: MenuItem;
  photos: boolean;
  currency: string;
  color: CategoryColor;
  disabled: boolean;
  count: number;
  onTap: () => void;
  onCustomize: () => void;
}) {
  const { t, pick, lang } = useI18n();
  const prices = item.variants.map((v) => v.effective_price);
  const soldOut = !item.variants.some((v) => v.available);
  const off = disabled || soldOut;
  const [broken, setBroken] = useState<string | null>(null);
  const name = pick(item.label_en, item.label_km);
  return (
    <article className={`relative rounded-xl overflow-hidden flex ${color.soft} ${off ? 'opacity-50 grayscale' : 'active:brightness-95'}`}>
      <span aria-hidden="true" className={`w-2 shrink-0 ${color.solid}`} />
      <button type="button" disabled={off} onClick={onTap} className="flex-1 min-w-0 min-h-[112px] text-left flex flex-col disabled:cursor-not-allowed">
        {photos &&
          (item.photo && item.photo !== broken ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={photoUrl(item.photo)} alt="" loading="lazy" draggable={false} onError={() => setBroken(item.photo)} className="w-full aspect-[16/10] object-cover" />
          ) : (
            <span className="w-full aspect-[16/10] flex items-center justify-center bg-white/40">
              <UtensilsCrossed className="w-7 h-7 opacity-40" />
            </span>
          ))}
        <span className="flex-1 w-full p-3 flex flex-col justify-between gap-2">
        <span>
          <span className={`block text-base font-bold leading-tight line-clamp-2 ${count > 0 && !photos ? 'pr-7' : ''}`}>{name}</span>
          <span className="block mt-0.5 text-xs opacity-70 line-clamp-1" lang={lang === 'km' ? 'en' : 'km'}>
            {lang === 'km' ? item.label_en : item.label_km}
          </span>
        </span>
        <span className="text-base font-bold tabular-nums">
          {soldOut ? (
            t('Sold out')
          ) : (
            <>
              {Math.min(...prices) !== Math.max(...prices) && <span className="text-xs font-medium">{t('from')} </span>}
              {money(Math.min(...prices), currency)}
            </>
          )}
        </span>
        </span>
      </button>
      {count > 0 && (
        <span className={`absolute top-2 right-2 min-w-[28px] h-7 px-1.5 rounded-full text-sm font-bold inline-flex items-center justify-center tabular-nums pointer-events-none ${color.solid}`}>
          {quantityText(count)}
        </span>
      )}
      <button
        type="button"
        disabled={off}
        onClick={onCustomize}
        title={t('Options and note')}
        aria-label={`${t('Options and note')}: ${name}`}
        className="absolute bottom-0 right-0 w-12 h-12 inline-flex items-center justify-center opacity-70 hover:opacity-100"
      >
        <SlidersHorizontal className="w-5 h-5" />
      </button>
    </article>
  );
}

function TicketLine({ line, soldOut, currency, editable, onChange, onRemove }: { line: BoardLine; soldOut: boolean; currency: string; editable: boolean; onChange: (by: number) => void; onRemove: () => void }) {
  const { t, pick } = useI18n();
  const { can } = useSession();
  const unsent = line.state === 'unsent';
  const name = pick(line.label_en, line.label_km);
  const mayEdit = editable && can('ORD', 'execute');
  const small = 'w-11 h-11 rounded-lg border border-zinc-200 bg-white hover:bg-zinc-100 inline-flex items-center justify-center text-zinc-800 disabled:opacity-40';
  return (
    <li className="py-3 space-y-2">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-base font-semibold leading-snug">
            {!unsent && <span className="font-mono text-xs text-zinc-500 mr-1.5">{quantityText(line.quantity)}×</span>}
            {name} <span className="font-normal text-zinc-500 text-xs">{line.size_code}</span>
          </p>
          {unsent && soldOut && <p className="text-xs font-semibold text-red-700">{t('Sold out. Ask the kitchen before you send it.')}</p>}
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
          {line.amount !== undefined && <p className="font-mono text-base font-semibold tabular-nums">{line.is_comp ? t('Free of charge') : money(line.amount, currency)}</p>}
          {!unsent && <p className="text-xs text-zinc-500">{t(LINE_NAMES[line.state])}</p>}
        </div>
        {mayEdit && !unsent && line.state !== 'served' && (
          <button type="button" className={`${small} text-red-700 shrink-0`} title={t('Remove')} aria-label={`${t('Remove')}: ${name}`} onClick={onRemove}>
            <Trash2 className="w-4 h-4" />
          </button>
        )}
      </div>
      {mayEdit && unsent && (
        <div className="flex items-center justify-between">
          <div className="inline-flex items-center gap-1.5">
            <button type="button" className={small} disabled={line.quantity <= 1} aria-label={`${t('Less')}: ${name}`} onClick={() => onChange(-1)}>
              <Minus className="w-4 h-4" />
            </button>
            <span className="w-9 text-center font-mono text-lg font-bold tabular-nums">{quantityText(line.quantity)}</span>
            <button type="button" className={small} aria-label={`${t('More')}: ${name}`} onClick={() => onChange(1)}>
              <Plus className="w-4 h-4" />
            </button>
          </div>
          <button type="button" className={`${small} text-red-700`} title={t('Remove')} aria-label={`${t('Remove')}: ${name}`} onClick={onRemove}>
            <Trash2 className="w-4 h-4" />
          </button>
        </div>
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
