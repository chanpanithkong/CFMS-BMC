import { newKey, post } from './api';
import { has, mustPayFirst } from './orders';
import type { BoardOrder } from './types';

/** Sends what is new on the order to the kitchen and bar. */
export const sendOrder = (orderId: string) => post(`/orders/${orderId}/submit`, {}, newKey());

/** The food reached the guest: at the table, over the counter, or to the driver. */
export async function handOver(order: BoardOrder) {
  const type = { dine_in: 'table_service', takeaway: 'counter_pickup', delivery: 'delivery_dispatch' }[order.channel];
  const handoff = await post('/handoffs', { order_id: order.id, handoff_type: type });
  await post(`/handoffs/${handoff.id}/complete`, {}, newKey());
}

export const canSend = (o: BoardOrder) => has(o, 'unsent') && !mustPayFirst(o);
