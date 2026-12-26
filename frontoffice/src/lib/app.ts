'use client';

import { createContext, useContext } from 'react';
import type { GuestPayment } from './guestScreen';
import type { Board, MenuItem } from './types';

/** Which order the order screen works on. */
export type Target = { kind: 'table'; tableId: string } | { kind: 'order'; orderId: string } | { kind: 'takeaway' };

export interface AppContextValue {
  board: Board;
  /** The time now on the server's clock, moving on by itself. */
  now: number;
  /** The newest board, also before the screen has drawn it. */
  latest: () => Board;
  /** Reads the board again and gives back the new one. */
  refresh: () => Promise<Board>;
  menu: Record<string, MenuItem[]>;
  loadMenu: (channel: string) => Promise<void>;
  openOrder: (target: Target) => void;
  pay: (orderId: string) => void;
  openSoldOut: () => void;
  /** Tells the customer screen what the guest pays now; null when the payment window closes. */
  showPayment: (payment: GuestPayment | null) => void;
  /** Runs an action, shows its error to the person, and reads the board again. True when it worked. */
  act: (fn: () => Promise<unknown>, done?: string) => Promise<boolean>;
}

export const AppContext = createContext<AppContextValue>(null as unknown as AppContextValue);
export const useApp = () => useContext(AppContext);
