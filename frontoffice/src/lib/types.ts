export type LineState = 'unsent' | 'queued' | 'preparing' | 'ready' | 'served' | 'cancelled';
export type Channel = 'dine_in' | 'takeaway' | 'delivery';

export interface Labelled {
  label_en: string;
  label_km: string;
}

export interface BoardLine extends Labelled {
  id: string;
  variant_id: string;
  size_code: string;
  quantity: number;
  options: Labelled[];
  note: string | null;
  dietary_flagged: boolean;
  is_comp: boolean;
  seats: { id: string; seat_no: number; quantity: number }[];
  state: LineState;
  /** Missing for roles that may not see money. */
  amount?: number;
}

export interface BoardCheck {
  id: string;
  status: string;
  currency: string;
  discount: number;
  total: number;
  paid: number;
  balance: number;
  awaiting_confirmation: boolean;
}

export interface BoardOrder {
  id: string;
  doc_no: string;
  status: string;
  send_revision: number;
  channel: Channel;
  service_policy: 'prepay' | 'postpay';
  pickup_no: string | null;
  guest_note: string | null;
  created_at: string;
  session_id: string | null;
  table_id: string | null;
  table_label: string | null;
  check: BoardCheck | null;
  lines: BoardLine[];
}

/** Where a table stands: its top left corner and size, in a room 1000 wide. */
export interface Place {
  x: number;
  y: number;
  w: number;
  h: number;
  shape: 'rect' | 'round';
}

export interface BoardTable {
  id: string;
  label: string;
  seats: number;
  active: boolean;
  /** Null until somebody arranges the table on the map. */
  place: Place | null;
  area: { id: string; name: string; name_km: string };
  session: { id: string; guests: number; opened_at: string; server_name: string | null } | null;
}

export interface BoardShift {
  id: string;
  doc_no: string;
  status: 'open' | 'counted';
  currency: 'USD' | 'KHR';
  float_amount: number;
  opened_at: string;
  terminal_id: string;
  terminal_code: string;
  cashier_id: string;
  cashier_name: string;
}

export interface Station {
  id: string;
  code: string;
  name: string;
  name_km: string;
}

export interface Board {
  /** Sizes that cannot be sold at this outlet now, meal deals included. */
  sold_out: string[];
  outlet: {
    id: string;
    code: string;
    name: string;
    name_km: string;
    address: string;
    phone: string;
    counter_service_policy: string;
    table_service_policy: string;
    /** Name of the picture with the outlet's KHQR code. */
    khqr_picture: string | null;
  };
  business_date: string;
  server_time: string;
  khr_rate: number | null;
  tables: BoardTable[];
  orders: BoardOrder[];
  stations: Station[];
  shifts: BoardShift[];
}

export interface MenuOption extends Labelled {
  id: string;
  price_delta: number;
}

export interface MenuGroup {
  id: string;
  group_name: string;
  group_name_km: string;
  min_choices: number;
  max_choices: number;
  options: MenuOption[];
}

export interface MenuVariant extends Labelled {
  id: string;
  size_code: string;
  effective_price: number;
  available: boolean;
  /** Off only because the staff of this outlet marked it when the menu was read. */
  sold_out_here: boolean;
}

export interface MenuItem extends Labelled {
  id: string;
  sku: string;
  /** Name of the picture, if there is one. */
  photo: string | null;
  category: string;
  station_code: string;
  variants: MenuVariant[];
  modifier_groups: MenuGroup[];
}

/** One item on the sold-out screen. */
export interface SoldOutItem extends Labelled {
  id: string;
  category: string;
  variants: (Labelled & { id: string; size_code: string; sold_out: { only_today: boolean; by: string; at: string } | null })[];
}

export interface TicketItem {
  id: string;
  quantity: number;
  state_code: 'queued' | 'preparing' | 'ready' | 'cancelled' | 'disposed';
  is_remake: boolean;
  item_display: {
    label_en?: string;
    label_km?: string;
    size_code?: string;
    options?: Labelled[];
    note?: string | null;
    dietary_flagged?: boolean;
    amended?: boolean;
  };
}

export interface Ticket {
  id: string;
  doc_no: string;
  status: 'queued' | 'acknowledged' | 'preparing' | 'ready' | 'handed_over' | 'cancelled';
  order_id: string;
  order_no: string | null;
  station_id: string;
  station_code: string;
  station_name: string;
  pickup_no: string | null;
  channel: Channel | null;
  sent_at: string;
  ready_at: string | null;
  acknowledged_at: string | null;
  requires_note_ack: boolean;
  ack_overdue: boolean;
  prep_late: boolean;
  total_elapsed_seconds: number;
  target_seconds: number;
  items: TicketItem[];
}

export interface Tender {
  id: string;
  doc_no: string;
  status: string;
  method: string;
  currency: string;
  received: number;
  change_amount: number;
  provider_ref: string | null;
  created_by: string;
}

export interface CheckDetail {
  id: string;
  doc_no: string;
  status: string;
  order_id: string;
  currency: string;
  subtotal: number;
  discount: number;
  service: number;
  tax: number;
  total: number;
  paid_total: number;
  balance_due: number;
  seat_no: number | null;
  tenders: Tender[];
  children: CheckDetail[];
  receipt: { id: string; receipt_no: string; created_at: string; reprint_count: number; snapshot: ReceiptSnapshot } | null;
}

export interface SlipLine extends Labelled {
  size_code: string;
  quantity: string | number;
  options: string[];
  net: string | number;
}

export interface ReceiptSnapshot {
  order_no: string;
  pickup_no: string | null;
  subtotal: string;
  discount: string;
  service: string;
  tax: string;
  total: string;
  currency: string;
  share_of?: string;
  lines?: SlipLine[];
  tenders: { method: string; currency: string; received: string; change: string }[];
}

/** A name on the sign-in screen of a shared tablet. */
export interface PinPerson {
  id: string;
  full_name: string;
  full_name_km: string;
  blocked: boolean;
}

export interface Me {
  user: { id: string; login_name: string; full_name: string; full_name_km: string };
  roles: string[];
  permissions: Record<string, Record<string, boolean>>;
  pin: { set: boolean; allowed: boolean };
  active_outlet_id: string | null;
  outlets: { id: string; code: string; name: string; name_km: string }[];
  terminals: { id: string; outlet_id: string; terminal_code: string; name: string }[];
  tenant: { name: string; name_km: string; idle_lock_minutes: number; receipt_footer_en: string; receipt_footer_km: string } | null;
}
