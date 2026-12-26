'use client';

import {
  ArrowRight,
  Bell,
  CheckCircle2,
  ChefHat,
  Clock,
  LayoutGrid,
  Map as MapIcon,
  Move,
  PencilLine,
  Plus,
  Receipt,
  Send,
  ShoppingBag,
  Truck,
  Users,
  UtensilsCrossed,
  Wrench,
  X,
  type LucideIcon,
} from 'lucide-react';
import { useState, type CSSProperties, type ReactNode } from 'react';
import { canSend, handOver, sendOrder } from '../lib/actions';
import { ApiError, post, readStore, writeStore } from '../lib/api';
import { useApp } from '../lib/app';
import { money } from '../lib/currency';
import { useI18n } from '../lib/i18n';
import {
  inKitchen,
  isPaid,
  itemCount,
  LINE_NAMES,
  orderName,
  orderStage,
  quantityText,
  readyToServe,
  since,
  tableOrders,
  tableStage,
  type Stage,
} from '../lib/orders';
import { useSession } from '../lib/session';
import type { BoardOrder, BoardTable } from '../lib/types';
import { useBusy } from '../lib/useBusy';
import { ArrangeModal, FloorMap } from './FloorMap';
import { Button, Choice, Empty, iconButton, Modal, Stepper } from './ui/kit';

const STAGES: Record<Stage, { label: string; badge: string; stripe: string; card: string; Icon: LucideIcon }> = {
  off: { label: 'Not in use', badge: 'bg-zinc-200 text-zinc-700', stripe: 'bg-zinc-400', card: 'border-zinc-300 border-dashed bg-zinc-100', Icon: Wrench },
  free: { label: 'Free', badge: 'bg-zinc-100 text-zinc-600', stripe: 'bg-zinc-300', card: 'border-zinc-200 bg-white', Icon: CheckCircle2 },
  seated: { label: 'Seated', badge: 'bg-sky-100 text-sky-900', stripe: 'bg-sky-600', card: 'border-sky-300 bg-sky-50', Icon: Users },
  unsent: { label: 'Not sent', badge: 'bg-violet-100 text-violet-900', stripe: 'bg-violet-500', card: 'border-violet-300 bg-violet-50', Icon: PencilLine },
  queued: { label: 'Queued', badge: 'bg-orange-100 text-orange-900', stripe: 'bg-orange-500', card: 'border-orange-300 bg-orange-50', Icon: Clock },
  preparing: { label: 'Preparing', badge: 'bg-amber-100 text-amber-900', stripe: 'pos-stripe-preparing', card: 'border-amber-300 bg-amber-50', Icon: ChefHat },
  ready: { label: 'Ready', badge: 'bg-emerald-100 text-emerald-900', stripe: 'bg-emerald-600', card: 'border-emerald-400 bg-emerald-50 pos-card-ready', Icon: Bell },
  unpaid: { label: 'To pay', badge: 'bg-rose-100 text-rose-900', stripe: 'bg-rose-500', card: 'border-rose-300 bg-rose-50', Icon: Receipt },
  served: { label: 'Done', badge: 'bg-teal-100 text-teal-900', stripe: 'bg-teal-600', card: 'border-teal-300 bg-teal-50', Icon: UtensilsCrossed },
};

function StageBadge({ stage }: { stage: Stage }) {
  const { t } = useI18n();
  const { Icon, badge, label } = STAGES[stage];
  return (
    <span className={`inline-flex items-center gap-1.5 px-2 py-1 rounded-lg text-[11px] font-semibold whitespace-nowrap ${badge}`}>
      <Icon className="w-3.5 h-3.5" /> {t(label)}
    </span>
  );
}

const CHANNELS = {
  dine_in: { label: 'Dine in', Icon: UtensilsCrossed },
  takeaway: { label: 'Takeaway', Icon: ShoppingBag },
  delivery: { label: 'Delivery', Icon: Truck },
};

const VIEW_KEY = 'fo.floor_view';
type FloorLook = 'map' | 'list';

const owed = (orders: BoardOrder[]) => orders.reduce((sum, o) => sum + (o.check?.balance ?? 0), 0);

export function FloorView() {
  const { board, now, openOrder } = useApp();
  const { t, pick } = useI18n();
  const { can } = useSession();
  const [area, setArea] = useState('all');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [arranging, setArranging] = useState<string | null>(null);
  // A phone starts with the list, where every table fits the width
  const [look, setLook] = useState<FloorLook>(() => (readStore(VIEW_KEY) as FloorLook | null) ?? (window.innerWidth >= 768 ? 'map' : 'list'));

  const canOrder = can('ORD', 'execute') && can('MNU');
  const seesTables = can('FLR');
  const canArrange = can('FLR', 'update');
  const areas = [...new Map(board.tables.map((tb) => [tb.area.id, tb.area])).values()];
  const visible = board.tables.filter((tb) => area === 'all' || tb.area.id === area);
  const selected = board.tables.find((tb) => tb.id === selectedId) ?? null;
  const sessions = new Set(board.tables.map((tb) => tb.session?.id));
  // Takeaway and delivery, and guests who paid and left their table before everything was served
  const others = board.orders.filter((o) => !seesTables || !o.session_id || !sessions.has(o.session_id));

  const tiles = [
    ...(seesTables
      ? [
          { label: 'Guests', value: board.tables.reduce((sum, tb) => sum + (tb.session?.guests ?? 0), 0), Icon: Users },
          { label: 'Free tables', value: board.tables.filter((tb) => tb.active && !tb.session).length, Icon: CheckCircle2 },
        ]
      : [{ label: 'Orders in progress', value: board.orders.length, Icon: ShoppingBag }]),
    { label: 'Ready to serve', value: board.orders.filter((o) => orderStage(o) === 'ready').length, Icon: Bell },
    ...(can('BIL') ? [{ label: 'To be paid', value: money(owed(board.orders), 'USD'), Icon: Receipt }] : []),
  ];

  const takeawayButton = canOrder && (
    <Button onClick={() => openOrder({ kind: 'takeaway' })}>
      <ShoppingBag className="w-4 h-4" /> {t('New takeaway')}
    </Button>
  );

  return (
    <main className="px-3 sm:px-4 py-3 space-y-3">
      <section aria-label={t('Summary')} className="flex items-center gap-x-5 gap-y-1 overflow-x-auto no-scrollbar text-sm whitespace-nowrap">
        {tiles.map(({ label, value, Icon }) => (
          <span key={label} className="inline-flex items-center gap-1.5 text-zinc-600">
            <Icon className="w-4 h-4 text-brand-700" /> {t(label)} <strong className="text-base text-zinc-950 tabular-nums">{value}</strong>
          </span>
        ))}
      </section>

      <div className={seesTables ? 'lg:flex gap-4 items-start' : ''}>
        <div className={`space-y-6 min-w-0 ${seesTables ? 'flex-1' : ''}`}>
          {seesTables && (
            <section aria-label={t('Tables')} className="space-y-3">
              <div className="flex items-center justify-between gap-3 flex-wrap">
                {areas.length > 1 ? (
                  <Choice
                    label={t('Area')}
                    value={area}
                    onChange={setArea}
                    options={[{ value: 'all', label: t('All areas') }, ...areas.map((a) => ({ value: a.id, label: pick(a.name, a.name_km) }))]}
                  />
                ) : (
                  <h2 className="text-base font-bold">{t('Tables')}</h2>
                )}
                <div className="flex items-center gap-2 flex-wrap">
                  <Choice<FloorLook>
                    label={t('Show tables as')}
                    value={look}
                    onChange={(v) => {
                      setLook(v);
                      writeStore(VIEW_KEY, v);
                    }}
                    options={[
                      { value: 'map', label: <Labelled Icon={MapIcon} text={t('Map')} /> },
                      { value: 'list', label: <Labelled Icon={LayoutGrid} text={t('List')} /> },
                    ]}
                  />
                  {takeawayButton}
                </div>
              </div>
              {visible.length && look === 'map' ? (
                <>
                  {areas
                    .filter((a) => area === 'all' || a.id === area)
                    .map((a) => {
                      const inArea = visible.filter((tb) => tb.area.id === a.id);
                      return (
                        <div key={a.id} className="space-y-2">
                          <div className="min-h-[42px] flex items-center justify-between gap-3">
                            <div>
                              <h2 className="text-sm font-bold">{pick(a.name, a.name_km)}</h2>
                              {canArrange && !inArea.some((tb) => tb.place) && (
                                <p className="text-xs text-zinc-600">{t('The tables stand in rows until you arrange them like the real room.')}</p>
                              )}
                            </div>
                            {canArrange && (
                              <Button tone="outline" className="shrink-0" aria-label={t('Arrange tables · {area}', { area: pick(a.name, a.name_km) })} onClick={() => setArranging(a.id)}>
                                <Move className="w-4 h-4" /> {t('Arrange')}
                              </Button>
                            )}
                          </div>
                          <FloorMap tables={inArea}>
                            {(tb, style) => (
                              <MapTable
                                key={tb.id}
                                table={tb}
                                orders={tableOrders(tb, board.orders)}
                                selected={tb.id === selectedId}
                                now={now}
                                style={style}
                                onSelect={() => setSelectedId(tb.id)}
                              />
                            )}
                          </FloorMap>
                        </div>
                      );
                    })}
                  <div aria-hidden="true" className="flex gap-1.5 flex-wrap">
                    {(Object.keys(STAGES) as Stage[])
                      .filter((s) => visible.some((tb) => tableStage(tb, tableOrders(tb, board.orders)) === s))
                      .map((s) => (
                        <StageBadge key={s} stage={s} />
                      ))}
                  </div>
                </>
              ) : visible.length ? (
                <div className="grid grid-cols-[repeat(auto-fill,minmax(155px,1fr))] gap-3">
                  {visible.map((tb) => (
                    <TableCard
                      key={tb.id}
                      table={tb}
                      orders={tableOrders(tb, board.orders)}
                      selected={tb.id === selectedId}
                      now={now}
                      onSelect={() => setSelectedId(tb.id)}
                    />
                  ))}
                </div>
              ) : (
                <Empty icon={<UtensilsCrossed className="w-6 h-6" />} title={t('No tables at this outlet')} text={t('Tables are added in the back office.')} />
              )}
            </section>
          )}

          <section aria-labelledby="fo-others" className="space-y-3">
            <div className="flex items-center justify-between gap-3">
              <h2 id="fo-others" className="text-base font-bold">
                {t(seesTables ? 'Takeaway and delivery' : 'Orders in progress')}
              </h2>
              {!seesTables && takeawayButton}
            </div>
            {others.length ? (
              <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-3">
                {others.map((o) => (
                  <OrderCard key={o.id} order={o} />
                ))}
              </div>
            ) : (
              <Empty icon={<ShoppingBag className="w-6 h-6" />} title={t('No orders waiting')} />
            )}
          </section>
        </div>

        {seesTables && (
          <aside aria-label={t('Selected table')} className="hidden lg:block w-[360px] shrink-0 sticky top-[74px]">
            {selected ? (
              <div className="bg-white border border-zinc-200 rounded-2xl shadow-xs p-5 max-h-[calc(100dvh-86px)] overflow-y-auto">
                <TablePanel key={selected.id} table={selected} onMoved={setSelectedId} />
              </div>
            ) : (
              <Empty icon={<UtensilsCrossed className="w-6 h-6" />} title={t('Tap a table')} text={t('Seat guests, add items, serve and take payment here.')} />
            )}
          </aside>
        )}
      </div>

      {arranging && board.tables.some((tb) => tb.area.id === arranging) && (
        <ArrangeModal tables={board.tables.filter((tb) => tb.area.id === arranging)} onClose={() => setArranging(null)} />
      )}

      {selected && (
        <div className="lg:hidden fixed inset-0 z-40 flex items-end bg-zinc-950/40" onClick={(e) => e.target === e.currentTarget && setSelectedId(null)}>
          <div
            role="dialog"
            aria-label={selected.label}
            className="pos-sheet w-full max-h-[85dvh] overflow-y-auto bg-white rounded-t-2xl p-5 pb-[max(1.25rem,env(safe-area-inset-bottom))]"
          >
            <TablePanel key={selected.id} table={selected} onMoved={setSelectedId} onClose={() => setSelectedId(null)} />
          </div>
        </div>
      )}
    </main>
  );
}

function Labelled({ Icon, text }: { Icon: LucideIcon; text: string }) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <Icon className="w-4 h-4" /> {text}
    </span>
  );
}

interface TableProps {
  table: BoardTable;
  orders: BoardOrder[];
  selected: boolean;
  now: number;
  onSelect: () => void;
}

/** A table on the map: small, so the stage is a colour and an icon. */
function MapTable({ table, orders, selected, now, style, onSelect }: TableProps & { style: CSSProperties }) {
  const { t } = useI18n();
  const stage = tableStage(table, orders);
  const { Icon, badge, card, label } = STAGES[stage];
  const balance = owed(orders);
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      title={t(label)}
      style={style}
      className={`absolute border-2 rounded-2xl p-1 flex flex-col items-center justify-center gap-0.5 text-center shadow-2xs hover:shadow-xs transition-shadow ${card} ${
        selected ? 'ring-3 ring-brand-800' : ''
      }`}
    >
      <span className="flex items-center gap-1.5">
        <span className="text-xl font-bold leading-none">{table.label}</span>
        <span className={`w-5 h-5 rounded-full flex items-center justify-center ${badge}`}>
          <Icon className="w-3 h-3" />
          <span className="sr-only">{t(label)}</span>
        </span>
      </span>
      <span className="text-[11px] leading-tight text-zinc-700 tabular-nums whitespace-nowrap">
        {table.session ? `${table.session.guests}/${table.seats} · ${since(table.session.opened_at, now)}` : t('{count} seats', { count: table.seats })}
      </span>
      {balance > 0 && (
        <span className="font-mono text-sm leading-tight font-bold text-zinc-950 tabular-nums">
          <span className="sr-only">{t('Unpaid')} </span>
          {money(balance, orders[0].check!.currency)}
        </span>
      )}
    </button>
  );
}

function TableCard({ table, orders, selected, now, onSelect }: TableProps) {
  const { t } = useI18n();
  const stage = tableStage(table, orders);
  const balance = owed(orders);
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      className={`relative overflow-hidden text-left border rounded-2xl p-3.5 pt-5 min-h-[136px] flex flex-col justify-between gap-2 shadow-2xs transition-shadow hover:shadow-xs ${STAGES[stage].card} ${
        selected ? 'ring-2 ring-brand-800' : ''
      }`}
    >
      <span aria-hidden="true" className={`absolute inset-x-0 top-0 h-2.5 ${STAGES[stage].stripe}`} />
      <span className="w-full flex items-start justify-between gap-1.5 flex-wrap">
        <span className="text-3xl font-bold leading-none">{table.label}</span>
        <StageBadge stage={stage} />
      </span>
      <span className="w-full flex items-end justify-between gap-2 text-sm text-zinc-700">
        <span className="inline-flex items-center gap-1 tabular-nums whitespace-nowrap">
          <Users className="w-3.5 h-3.5" />
          {table.session ? `${table.session.guests}/${table.seats} · ${since(table.session.opened_at, now)}` : table.seats}
        </span>
        {balance > 0 && (
          <span className="text-right">
            <span className="block text-[11px] font-semibold text-rose-700">{t('Unpaid')}</span>
            <span className="block font-mono text-lg leading-tight font-bold text-zinc-950 tabular-nums">{money(balance, orders[0].check!.currency)}</span>
          </span>
        )}
      </span>
    </button>
  );
}

function TablePanel({ table, onMoved, onClose }: { table: BoardTable; onMoved: (tableId: string) => void; onClose?: () => void }) {
  const { board, now, act, openOrder, refresh } = useApp();
  const { t, pick } = useI18n();
  const { can } = useSession();
  const { run, is } = useBusy();
  const [guests, setGuests] = useState(Math.min(2, table.seats));
  const [overfull, setOverfull] = useState(false);
  const [moving, setMoving] = useState(false);

  const orders = tableOrders(table, board.orders);
  const canSeat = can('FLR', 'execute');
  const canOrder = can('ORD', 'execute') && can('MNU');
  const session = table.session;
  const freeTables = board.tables.filter((x) => x.active && !x.session);

  const seat = async () => {
    try {
      await post(`/dining-tables/${table.id}/seat`, { guests, capacity_warning_ack: overfull });
    } catch (err) {
      if (err instanceof ApiError && err.code === 'CAPACITY_WARNING_ACK_REQUIRED') setOverfull(true);
      else await act(() => Promise.reject(err));
      return;
    }
    setOverfull(false);
    await refresh();
    if (canOrder) openOrder({ kind: 'table', tableId: table.id });
  };

  return (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="text-3xl font-bold">{table.label}</h2>
          <p className="text-xs text-zinc-500">
            {pick(table.area.name, table.area.name_km)} · {t('{count} seats', { count: table.seats })}
          </p>
        </div>
        <span className="flex items-center gap-2">
          <StageBadge stage={tableStage(table, orders)} />
          {onClose && (
            <button type="button" className={iconButton} onClick={onClose} title={t('Close')} aria-label={t('Close')}>
              <X className="w-4 h-4" />
            </button>
          )}
        </span>
      </div>

      {!table.active && <p className="text-sm text-zinc-600">{t('This table is not in use.')}</p>}

      {!session && table.active && canSeat && (
        <div className="space-y-3">
          <div className="flex items-center justify-between gap-3">
            <span className="text-sm font-medium">{t('Guests')}</span>
            <Stepper
              label={t('Guests')}
              value={guests}
              onChange={(v) => {
                setGuests(v);
                setOverfull(false);
              }}
            />
          </div>
          {overfull && (
            <p role="alert" className="text-sm rounded-xl border border-amber-200 bg-amber-50 text-amber-900 p-3">
              {t('This table has {seats} seats. Seat {guests} guests anyway?', { seats: table.seats, guests })}
            </p>
          )}
          <Button big className="w-full" busy={is('seat')} onClick={() => void run('seat', 'seat', seat)}>
            <Users className="w-4 h-4" /> {t(overfull ? 'Seat anyway' : 'Seat guests')}
          </Button>
        </div>
      )}

      {session && (
        <>
          <dl className="grid grid-cols-3 gap-2 text-sm">
            <Fact label={t('Guests')} value={session.guests} />
            <Fact label={t('Time')} value={since(session.opened_at, now)} />
            <Fact label={t('Server')} value={session.server_name ?? '—'} />
          </dl>
          {orders.map((o) => (
            <OrderSummary key={o.id} order={o} title={orders.length > 1 ? o.doc_no : undefined} />
          ))}
          {!orders.length && <p className="text-sm text-zinc-600">{t('No items ordered yet.')}</p>}
          <div className="space-y-2 pt-1">
            {canOrder && (
              <Button tone={orders.length ? 'outline' : 'primary'} className="w-full" onClick={() => openOrder({ kind: 'table', tableId: table.id })}>
                <Plus className="w-4 h-4" /> {t('Add items')}
              </Button>
            )}
            {canSeat && (
              <div className="grid grid-cols-2 gap-2">
                <Button tone="soft" onClick={() => setMoving(true)}>
                  <Move className="w-4 h-4" /> {t('Move')}
                </Button>
                <Button
                  tone="soft"
                  busy={is('free')}
                  disabled={owed(orders) > 0 || orders.some(inKitchen)}
                  title={owed(orders) > 0 ? t('This table still has an unpaid bill.') : undefined}
                  onClick={() => void run('free', 'free', () => act(() => post(`/dining-tables/${table.id}/release`), t('{table} is free', { table: table.label })))}
                >
                  <CheckCircle2 className="w-4 h-4" /> {t('Free table')}
                </Button>
              </div>
            )}
          </div>
        </>
      )}

      {moving && session && (
        <Modal title={t('Move {table} to', { table: table.label })} onClose={() => setMoving(false)}>
          <div className="grid grid-cols-3 gap-2">
            {freeTables.map((x) => (
              <Button
                key={x.id}
                tone="outline"
                className="font-mono"
                busy={is('move', x.id)}
                disabled={is('move')}
                onClick={() =>
                  void run('move', x.id, async () => {
                    const done = t('{from} moved to {to}', { from: table.label, to: x.label });
                    if (await act(() => post(`/table-sessions/${session.id}/move`, { target_table_id: x.id }), done)) onMoved(x.id);
                  })
                }
              >
                {x.label}
              </Button>
            ))}
          </div>
          {!freeTables.length && <p className="text-sm text-zinc-600">{t('No free table.')}</p>}
        </Modal>
      )}
    </div>
  );
}

function Fact({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="rounded-xl bg-zinc-50 border border-zinc-100 px-3 py-2 min-w-0">
      <dt className="text-[11px] text-zinc-500">{label}</dt>
      <dd className="font-semibold tabular-nums truncate">{value}</dd>
    </div>
  );
}

const DOTS: Record<string, string> = {
  unsent: 'bg-violet-500',
  queued: 'bg-orange-500',
  preparing: 'bg-amber-500',
  ready: 'bg-emerald-600',
  served: 'bg-zinc-300',
  cancelled: 'bg-zinc-300',
};

/** The items of an order and what it still needs. */
function OrderSummary({ order, title }: { order: BoardOrder; title?: string }) {
  const { t, pick } = useI18n();
  return (
    <div className="border border-zinc-200 rounded-xl p-3.5 space-y-3">
      {title && <p className="font-mono text-xs text-zinc-500">{title}</p>}
      <ul className="space-y-1.5">
        {order.lines.map((l) => (
          <li key={l.id} className="flex items-center gap-2 text-sm">
            <span aria-hidden="true" className={`w-2 h-2 rounded-full shrink-0 ${DOTS[l.state]}`} />
            <span className="font-mono text-xs text-zinc-500 tabular-nums">{quantityText(l.quantity)}×</span>
            <span className="flex-1 min-w-0">{pick(l.label_en, l.label_km)}</span>
            <span className="text-xs text-zinc-500 whitespace-nowrap">{t(LINE_NAMES[l.state])}</span>
          </li>
        ))}
      </ul>
      {order.check && (
        <div className="flex items-center justify-between border-t border-zinc-100 pt-2.5 text-sm">
          <span className="text-zinc-600">{t(isPaid(order) ? 'Paid' : order.check.paid > 0 ? 'Still to pay' : 'Total')}</span>
          <span className="font-mono font-bold tabular-nums">{money(isPaid(order) ? order.check.total : order.check.balance, order.check.currency)}</span>
        </div>
      )}
      <OrderActions order={order} />
    </div>
  );
}

/** The one or two buttons that move an order on. */
function OrderActions({ order }: { order: BoardOrder }) {
  const { act, pay } = useApp();
  const { t } = useI18n();
  const { can } = useSession();
  const { run, is } = useBusy();
  const name = orderName(order);
  const mayPay = Boolean(order.check && order.check.balance > 0 && can('BIL') && (can('PAY', 'create') || can('PAY', 'approve')));
  const mayServe = can('ORD', 'execute') && can('ORD', 'create') && order.status === 'submitted' && readyToServe(order);
  const maySend = can('ORD', 'execute') && canSend(order);
  if (!mayPay && !mayServe && !maySend) return null;
  return (
    <div className="flex gap-2 flex-wrap">
      {maySend && (
        <Button big className="flex-1" busy={is('send')} onClick={() => void run('send', 'send', () => act(() => sendOrder(order.id), t('{order} sent to the kitchen', { order: name })))}>
          <Send className="w-4 h-4" /> {t('Send')}
        </Button>
      )}
      {mayServe && (
        <Button big className="flex-1" busy={is('serve')} onClick={() => void run('serve', 'serve', () => act(() => handOver(order), t('{order} handed over', { order: name })))}>
          <Bell className="w-4 h-4" /> {t(order.channel === 'dine_in' ? 'Served' : 'Hand over')}
        </Button>
      )}
      {mayPay && (
        <Button tone={mayServe || maySend ? 'outline' : 'primary'} big className="flex-1" onClick={() => pay(order.id)}>
          <Receipt className="w-4 h-4" /> {t('Pay')}
        </Button>
      )}
    </div>
  );
}

function OrderCard({ order }: { order: BoardOrder }) {
  const { now, openOrder } = useApp();
  const { t, pick } = useI18n();
  const { can } = useSession();
  const stage = orderStage(order);
  const { Icon, label } = CHANNELS[order.channel];
  const ready = order.lines.filter((l) => l.state === 'ready' || l.state === 'served').length;
  return (
    <article className={`relative overflow-hidden border rounded-2xl p-4 pt-5 shadow-2xs flex flex-col justify-between gap-3 ${STAGES[stage].card}`}>
      <span aria-hidden="true" className={`absolute inset-x-0 top-0 h-1.5 ${STAGES[stage].stripe}`} />
      <div className="space-y-2">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <h3 className="text-xl font-bold">{orderName(order)}</h3>
            <p className="text-xs text-zinc-600 flex items-center gap-1">
              <Icon className="w-3.5 h-3.5" /> {t(label)} · {since(order.created_at, now)}
            </p>
          </div>
          <StageBadge stage={stage} />
        </div>
        {order.guest_note && <p className="text-xs font-semibold text-zinc-800">{order.guest_note}</p>}
        <p className="text-xs text-zinc-600 line-clamp-2">{order.lines.map((l) => `${quantityText(l.quantity)}× ${pick(l.label_en, l.label_km)}`).join(', ')}</p>
        <div className="flex items-center justify-between gap-2 text-xs text-zinc-600">
          <span>
            {order.status === 'submitted'
              ? t('{ready} of {all} ready', { ready, all: order.lines.length })
              : t('{count} items', { count: quantityText(itemCount(order.lines)) })}
          </span>
          {order.check && (
            <span className="font-mono font-bold text-sm text-zinc-950 tabular-nums">
              <span className={`mr-1.5 font-sans text-[11px] ${isPaid(order) ? 'text-emerald-700' : 'text-rose-700'}`}>{t(isPaid(order) ? 'Paid' : 'Unpaid')}</span>
              {money(order.check.total, order.check.currency)}
            </span>
          )}
        </div>
      </div>
      <div className="space-y-2">
        <OrderActions order={order} />
        {can('ORD', 'execute') && can('MNU') && !isPaid(order) && (
          <Button tone="soft" className="w-full" onClick={() => openOrder({ kind: 'order', orderId: order.id })}>
            {t('Open order')} <ArrowRight className="w-4 h-4" />
          </Button>
        )}
      </div>
    </article>
  );
}
