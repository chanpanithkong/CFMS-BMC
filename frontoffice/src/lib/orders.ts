import type { BoardLine, BoardOrder, BoardTable, LineState } from './types';

/** Items can only be added while the bill is neither split nor paid. */
export const isEditable = (o: BoardOrder) => !o.check || o.check.status === 'open' || o.check.status === 'partially_paid';
export const isPaid = (o: BoardOrder) => Boolean(o.check && o.check.balance <= 0 && ['settled', 'closed', 'split'].includes(o.check.status));
export const has = (o: BoardOrder, state: LineState) => o.lines.some((l) => l.state === state);
export const readyToServe = (o: BoardOrder) => has(o, 'ready') && !has(o, 'preparing') && !has(o, 'queued') && !has(o, 'unsent');
export const inKitchen = (o: BoardOrder) => has(o, 'queued') || has(o, 'preparing') || has(o, 'ready');
export const mustPayFirst = (o: BoardOrder) => o.service_policy === 'prepay' && !isPaid(o);

export type Stage = 'off' | 'free' | 'seated' | 'unsent' | 'queued' | 'preparing' | 'ready' | 'unpaid' | 'served';

export function orderStage(o: BoardOrder): Stage {
  if (has(o, 'ready')) return 'ready';
  if (has(o, 'preparing')) return 'preparing';
  if (has(o, 'queued')) return 'queued';
  if (has(o, 'unsent')) return 'unsent';
  return isPaid(o) ? 'served' : 'unpaid';
}

const URGENCY: Stage[] = ['ready', 'preparing', 'queued', 'unsent', 'unpaid', 'served'];

export function tableStage(table: BoardTable, orders: BoardOrder[]): Stage {
  if (!table.active) return 'off';
  if (!table.session) return 'free';
  if (!orders.length) return 'seated';
  const stages = orders.map(orderStage);
  return URGENCY.find((s) => stages.includes(s)) ?? 'seated';
}

/** The orders of the guests sitting at the table now. An earlier party's order keeps its table label but not the session. */
export const tableOrders = (table: BoardTable, orders: BoardOrder[]) =>
  table.session ? orders.filter((o) => o.session_id === table.session!.id) : [];

export const LINE_NAMES: Record<LineState, string> = {
  unsent: 'Not sent',
  queued: 'Queued',
  preparing: 'Preparing',
  ready: 'Ready',
  served: 'Served',
  cancelled: 'Cancelled',
};

export const quantityText = (n: number) => String(Number(n.toFixed(3)));
export const itemCount = (lines: BoardLine[]) => lines.reduce((sum, l) => sum + l.quantity, 0);

export const orderName = (o: { pickup_no?: string | null; table_label?: string | null; doc_no?: string | null }) =>
  o.table_label ?? o.pickup_no ?? o.doc_no ?? '';

/** "8 min" or "1 h 05" since a moment on the server's clock. */
export function since(iso: string, now: number): string {
  const min = Math.max(0, Math.floor((now - new Date(iso).getTime()) / 60_000));
  return min < 60 ? `${min}m` : `${Math.floor(min / 60)}h ${String(min % 60).padStart(2, '0')}`;
}
