"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { Database, Eye, History, Play, Plus, RefreshCw } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import {
  Badge,
  Button,
  FieldLabel,
  Input,
  Modal,
  PageHeader,
  PaginationBar,
  Section,
  Select,
  TableEmpty,
  Th,
  statusToTone,
} from "@/components/ui";
import { apiFetch, formatUSD } from "@/lib/api";

export interface FieldSpec {
  key: string;
  label: string;
  type?: "text" | "number" | "select" | "json";
  required?: boolean;
  defaultValue?: string;
  options?: { value: string; label: string }[];
  lookupEndpoint?: string;
  lookupLabelKey?: string;
}

export interface ActionSpec {
  label: string;
  method?: "POST";
  pathSuffix: string;
  collectionAction?: boolean;
  tone?: "primary" | "secondary" | "danger" | "success" | "outline";
  defaultBody?: Record<string, unknown>;
  requiresReason?: boolean;
}

export interface ResourceConfig {
  srsScreenId: string;
  moduleCode: string;
  title: string;
  subtitle: string;
  endpoint: string;
  createEndpoint?: string;
  columns: { key: string; label: string; isMoney?: boolean; isStatus?: boolean }[];
  createFields?: FieldSpec[];
  rowActions?: ActionSpec[];
}

export const SRS_RESOURCE_REGISTRY: Record<string, ResourceConfig> = {
  // M01 IAM
  "iam/outlets": {
    srsScreenId: "UI-IAM-01",
    moduleCode: "IAM",
    title: "Outlets",
    subtitle: "Assign each outlet its own trading-day cutoff, time zone, and historical receipt identity (FR-001 / FR-002)",
    endpoint: "/outlets",
    columns: [
      { key: "code", label: "Code" },
      { key: "name", label: "Outlet Name" },
      { key: "name_km", label: "Khmer Name" },
      { key: "zone", label: "Time Zone" },
      { key: "trading_cutoff", label: "Cutoff" },
      { key: "base_currency", label: "Currency" },
      { key: "active", label: "Status", isStatus: true },
    ],
    createFields: [
      { key: "code", label: "Outlet Code", required: true, defaultValue: "BB01" },
      { key: "name", label: "Outlet Name (EN)", required: true, defaultValue: "Battambang Heritage Café" },
      { key: "name_km", label: "Outlet Name (KM)", required: true, defaultValue: "សាខាបាត់ដំបង" },
      { key: "trading_cutoff", label: "Trading Cutoff (HH:MM)", required: true, defaultValue: "04:00" },
      { key: "base_currency", label: "Base Currency", defaultValue: "USD" },
    ],
    rowActions: [{ label: "Activate", pathSuffix: "activate", tone: "secondary" }],
  },
  "iam/terminals": {
    srsScreenId: "UI-IAM-02",
    moduleCode: "IAM",
    title: "Terminals",
    subtitle: "Pair registers and service tablets to one approved outlet and revoke retired hardware (FR-003 / FR-004)",
    endpoint: "/terminals",
    columns: [
      { key: "terminal_code", label: "Terminal Code" },
      { key: "name", label: "Device Name" },
      { key: "printer_profile", label: "Printer Profile" },
      { key: "enabled", label: "Status", isStatus: true },
    ],
    createFields: [
      { key: "outlet_id", label: "Outlet", required: true, lookupEndpoint: "/outlets", lookupLabelKey: "code" },
      { key: "terminal_code", label: "Terminal Code", required: true, defaultValue: "PP01-REG-02" },
      { key: "name", label: "Display Name", required: true, defaultValue: "PP01 Express Counter" },
      { key: "printer_profile", label: "Printer Profile", defaultValue: "ESC_POS_80MM_BILINGUAL" },
    ],
    rowActions: [
      { label: "Pair", pathSuffix: "pair", tone: "secondary" },
      { label: "Revoke", pathSuffix: "revoke", tone: "danger", requiresReason: true },
    ],
  },
  "iam/users": {
    srsScreenId: "UI-IAM-03",
    moduleCode: "IAM",
    title: "Staff Users",
    subtitle: "Enrolled individual staff accounts, discount ceilings, MFA enforcement, and immediate suspension (FR-005 / FR-006)",
    endpoint: "/users",
    columns: [
      { key: "login_name", label: "Login Name" },
      { key: "full_name", label: "Full Name" },
      { key: "email", label: "Email" },
      { key: "discount_ceiling", label: "Disc. Ceiling", isMoney: true },
      { key: "mfa_enabled", label: "2FA", isStatus: true },
      { key: "enabled", label: "Status", isStatus: true },
    ],
    createFields: [
      { key: "login_name", label: "Login Name", required: true },
      { key: "full_name", label: "Full Name (EN)", required: true },
      { key: "full_name_km", label: "Full Name (KM)" },
      { key: "password", label: "Initial Password", required: true, defaultValue: "Staff@2026!" },
      { key: "discount_ceiling", label: "Discount Ceiling ($)", type: "number", defaultValue: "1.00" },
    ],
    rowActions: [{ label: "Suspend", pathSuffix: "disable", tone: "danger", requiresReason: true }],
  },
  "iam/grants": {
    srsScreenId: "UI-IAM-04",
    moduleCode: "IAM",
    title: "Outlet Role Grants",
    subtitle: "Restrict staff duties by active outlet, role, and half-open temporary cover window (FR-007 / FR-008)",
    endpoint: "/grants",
    columns: [
      { key: "role_code", label: "Role Code" },
      { key: "user_id", label: "User ID" },
      { key: "outlet_id", label: "Outlet ID" },
      { key: "valid_from", label: "Valid From" },
      { key: "valid_until", label: "Valid Until" },
      { key: "active", label: "Status", isStatus: true },
    ],
    createFields: [
      { key: "user_id", label: "Staff User", required: true, lookupEndpoint: "/users", lookupLabelKey: "login_name" },
      { key: "outlet_id", label: "Outlet", required: true, lookupEndpoint: "/outlets", lookupLabelKey: "code" },
      {
        key: "role_code",
        label: "Role",
        type: "select",
        defaultValue: "CASH",
        options: [
          { value: "ADM", label: "ADM — Administrator" },
          { value: "MENU", label: "MENU — Menu Manager" },
          { value: "WAIT", label: "WAIT — Server" },
          { value: "CASH", label: "CASH — Cashier" },
          { value: "COOK", label: "COOK — Station Operator" },
          { value: "FIN", label: "FIN — Finance Officer" },
          { value: "CHEF", label: "CHEF — Recipe Manager" },
          { value: "STOCK", label: "STOCK — Stock Controller" },
          { value: "BUY", label: "BUY — Purchasing Officer" },
          { value: "LEAD", label: "LEAD — Outlet Supervisor" },
          { value: "AUD", label: "AUD — Business Auditor" },
        ],
      },
    ],
    rowActions: [
      { label: "Assign", pathSuffix: "assign", tone: "secondary" },
      { label: "Revoke", pathSuffix: "revoke", tone: "danger", requiresReason: true },
    ],
  },

  // M02 MNU
  "mnu/menu-items": {
    srsScreenId: "UI-MNU-01",
    moduleCode: "MNU",
    title: "Menu Items",
    subtitle: "Publish bilingual EN/KM menu items, preparation destinations, channel schedules, and combos (FR-009 / FR-010 / FR-017 / FR-018)",
    endpoint: "/menu-items",
    columns: [
      { key: "sku", label: "SKU" },
      { key: "category", label: "Category" },
      { key: "label_en", label: "English Name" },
      { key: "label_km", label: "Khmer Name" },
      { key: "active", label: "Status", isStatus: true },
    ],
    createFields: [
      { key: "sku", label: "SKU", required: true, defaultValue: "MNU-MOCHA" },
      { key: "category", label: "Category", required: true, defaultValue: "Coffee" },
      { key: "label_en", label: "English Name", required: true, defaultValue: "Iced Caffè Mocha" },
      { key: "label_km", label: "Khmer Name", required: true, defaultValue: "កាហ្វេម៉ូកាទឹកកក" },
      { key: "station_id", label: "Preparation Station", required: true, lookupEndpoint: "/stations", lookupLabelKey: "name" },
    ],
    rowActions: [
      { label: "Publish", pathSuffix: "publish", tone: "success" },
      { label: "Retire", pathSuffix: "retire", tone: "danger" },
    ],
  },
  "mnu/variants": {
    srsScreenId: "UI-MNU-02",
    moduleCode: "MNU",
    title: "Size Variants & Barcodes",
    subtitle: "Resolve size-specific pricing, barcodes, availability, and linked recipes (FR-011 / FR-012)",
    endpoint: "/variants",
    columns: [
      { key: "size_code", label: "Size" },
      { key: "label_en", label: "Label (EN)" },
      { key: "label_km", label: "Label (KM)" },
      { key: "price", label: "Base Price", isMoney: true },
      { key: "barcode", label: "Barcode" },
      { key: "available", label: "Available", isStatus: true },
    ],
    createFields: [
      { key: "item_id", label: "Menu Item", required: true, lookupEndpoint: "/menu-items", lookupLabelKey: "label_en" },
      { key: "size_code", label: "Size Code", required: true, defaultValue: "LRG" },
      { key: "label_en", label: "Size Label (EN)", defaultValue: "Large (16oz)" },
      { key: "label_km", label: "Size Label (KM)", defaultValue: "កែវធំ" },
      { key: "price", label: "Price (USD)", type: "number", required: true, defaultValue: "3.25" },
      { key: "barcode", label: "EAN/UPC Barcode", defaultValue: "8859001999" },
    ],
    rowActions: [{ label: "Activate", pathSuffix: "activate", tone: "secondary" }],
  },
  "mnu/modifier-groups": {
    srsScreenId: "UI-MNU-03",
    moduleCode: "MNU",
    title: "Modifier Groups",
    subtitle: "Enforce minimum/maximum option counts and fast counter display order (FR-013 / FR-014)",
    endpoint: "/modifier-groups",
    columns: [
      { key: "group_name", label: "Group Name" },
      { key: "group_name_km", label: "Khmer Name" },
      { key: "min_choices", label: "Min" },
      { key: "max_choices", label: "Max" },
      { key: "sort_order", label: "Sort" },
      { key: "published", label: "Published", isStatus: true },
    ],
    createFields: [
      { key: "item_id", label: "Menu Item", required: true, lookupEndpoint: "/menu-items", lookupLabelKey: "label_en" },
      { key: "group_name", label: "Group Name (EN)", required: true, defaultValue: "Sweetness Level" },
      { key: "group_name_km", label: "Group Name (KM)", defaultValue: "កម្រិតផ្អែម" },
      { key: "min_choices", label: "Min Choices", type: "number", defaultValue: "0" },
      { key: "max_choices", label: "Max Choices", type: "number", defaultValue: "1" },
    ],
    rowActions: [{ label: "Publish", pathSuffix: "publish", tone: "success" }],
  },
  "mnu/options": {
    srsScreenId: "UI-MNU-04",
    moduleCode: "MNU",
    title: "Modifier Options",
    subtitle: "Carry price deltas and ingredient additions/substitutions into station preparation (FR-015 / FR-016)",
    endpoint: "/options",
    columns: [
      { key: "option_code", label: "Option Code" },
      { key: "label_en", label: "Label (EN)" },
      { key: "label_km", label: "Label (KM)" },
      { key: "price_delta", label: "Price Delta", isMoney: true },
      { key: "active", label: "Active", isStatus: true },
    ],
    createFields: [
      { key: "group_id", label: "Modifier Group", required: true, lookupEndpoint: "/modifier-groups", lookupLabelKey: "group_name" },
      { key: "option_code", label: "Option Code", required: true, defaultValue: "LESS_SWEET_50" },
      { key: "label_en", label: "Label (EN)", required: true, defaultValue: "50% Sweetness" },
      { key: "label_km", label: "Label (KM)", defaultValue: "ផ្អែម 50%" },
      { key: "price_delta", label: "Price Delta ($)", type: "number", defaultValue: "0.00" },
    ],
    rowActions: [{ label: "Activate", pathSuffix: "activate", tone: "secondary" }],
  },

  // M03 PRC
  "prc/price-books": {
    srsScreenId: "UI-PRC-01",
    moduleCode: "PRC",
    title: "Price Books",
    subtitle: "Resolve single effective price book by channel, outlet, and time without overlapping priorities (FR-019 / FR-020)",
    endpoint: "/price-books",
    columns: [
      { key: "name", label: "Price Book" },
      { key: "channel", label: "Channel" },
      { key: "currency", label: "Currency" },
      { key: "priority", label: "Priority" },
      { key: "valid_from", label: "Valid From" },
      { key: "published", label: "Published", isStatus: true },
    ],
    createFields: [
      { key: "name", label: "Book Name", required: true, defaultValue: "Delivery Partner USD Book" },
      {
        key: "channel",
        label: "Channel",
        type: "select",
        defaultValue: "delivery",
        options: [
          { value: "takeaway", label: "Takeaway" },
          { value: "dine_in", label: "Dine-In" },
          { value: "delivery", label: "Delivery" },
        ],
      },
      { key: "priority", label: "Priority", type: "number", defaultValue: "20" },
    ],
    rowActions: [{ label: "Publish", pathSuffix: "publish", tone: "success" }],
  },
  "prc/offers": {
    srsScreenId: "UI-PRC-02",
    moduleCode: "PRC",
    title: "Promotional Offers",
    subtitle: "Apply eligible promotions within half-open windows [starts_at, ends_at) and declared stacking policies (FR-021 / FR-022)",
    endpoint: "/offers",
    columns: [
      { key: "code", label: "Offer Code" },
      { key: "name", label: "Promotion" },
      { key: "amount", label: "Discount", isMoney: true },
      { key: "stacking_code", label: "Stacking" },
      { key: "ends_at", label: "Ends At" },
      { key: "active", label: "Active", isStatus: true },
    ],
    createFields: [
      { key: "code", label: "Offer Code", required: true, defaultValue: "HAPPY-HOUR-1" },
      { key: "name", label: "Offer Name", required: true, defaultValue: "Afternoon Happy Hour $1 Off" },
      { key: "amount", label: "Discount Amount ($)", type: "number", defaultValue: "1.00" },
      { key: "stacking_code", label: "Stacking Policy", defaultValue: "EXCLUSIVE" },
    ],
    rowActions: [
      { label: "Activate", pathSuffix: "activate", tone: "success" },
      { label: "Pause", pathSuffix: "pause", tone: "outline" },
    ],
  },
  "prc/charges": {
    srsScreenId: "UI-PRC-03",
    moduleCode: "PRC",
    title: "Service Charges & Taxes",
    subtitle: "Configure service charges on discounted base and separate inclusive vs exclusive tax (FR-023 / FR-024)",
    endpoint: "/charges",
    columns: [
      { key: "name", label: "Charge Name" },
      { key: "charge_type", label: "Type" },
      { key: "basis", label: "Basis" },
      { key: "rate", label: "Rate" },
      { key: "tax_mode", label: "Tax Mode" },
      { key: "published", label: "Published", isStatus: true },
    ],
    createFields: [
      { key: "name", label: "Charge Name", required: true, defaultValue: "VAT 10%" },
      {
        key: "charge_type",
        label: "Charge Type",
        type: "select",
        defaultValue: "tax",
        options: [
          { value: "service", label: "Service Charge" },
          { value: "tax", label: "Tax / VAT" },
        ],
      },
      {
        key: "tax_mode",
        label: "Tax Mode",
        type: "select",
        defaultValue: "exclusive",
        options: [
          { value: "exclusive", label: "Exclusive (Added)" },
          { value: "inclusive", label: "Inclusive (Extracted)" },
        ],
      },
      { key: "rate", label: "Decimal Rate (e.g. 0.10 = 10%)", type: "number", defaultValue: "0.10" },
    ],
    rowActions: [{ label: "Publish", pathSuffix: "publish", tone: "success" }],
  },
  "prc/overrides": {
    srsScreenId: "UI-PRC-04",
    moduleCode: "PRC",
    title: "Price Overrides & Comps",
    subtitle: "Independent supervisor approval above cashier ceiling preserving exact before/after amounts (FR-025 / FR-026 / FR-063)",
    endpoint: "/overrides",
    columns: [
      { key: "override_type", label: "Type" },
      { key: "before_amount", label: "Before", isMoney: true },
      { key: "amount", label: "Adjustment", isMoney: true },
      { key: "after_amount", label: "After", isMoney: true },
      { key: "reason", label: "Reason" },
      { key: "status", label: "Status", isStatus: true },
    ],
    createFields: [
      { key: "line_id", label: "Order Line", required: true, lookupEndpoint: "/order-lines", lookupLabelKey: "id" },
      {
        key: "override_type",
        label: "Type",
        type: "select",
        defaultValue: "discount",
        options: [
          { value: "discount", label: "Line Discount" },
          { value: "comp", label: "Complimentary Waiver (100%)" },
        ],
      },
      { key: "amount", label: "Discount Amount ($)", type: "number", defaultValue: "2.00" },
      { key: "reason", label: "Reason", required: true, defaultValue: "Guest hospitality courtesy" },
    ],
    rowActions: [
      { label: "Approve", pathSuffix: "approve", tone: "success" },
      { label: "Reject", pathSuffix: "reject", tone: "danger", requiresReason: true },
    ],
  },

  // M04 FLR
  "flr/areas": {
    srsScreenId: "UI-FLR-01",
    moduleCode: "FLR",
    title: "Dining Service Areas",
    subtitle: "Group dining tables by outlet area and retire empty areas without losing history (FR-027 / FR-028)",
    endpoint: "/areas",
    columns: [
      { key: "name", label: "Area Name (EN)" },
      { key: "name_km", label: "Area Name (KM)" },
      { key: "display_order", label: "Sort" },
      { key: "active", label: "Active", isStatus: true },
    ],
    createFields: [
      { key: "name", label: "Area Name (EN)", required: true, defaultValue: "VIP Mezzanine" },
      { key: "name_km", label: "Area Name (KM)", defaultValue: "ជាន់ឡៅតឿ VIP" },
      { key: "display_order", label: "Display Order", type: "number", defaultValue: "3" },
    ],
    rowActions: [{ label: "Activate", pathSuffix: "activate", tone: "secondary" }],
  },
  "flr/dining-tables": {
    srsScreenId: "UI-FLR-02",
    moduleCode: "FLR",
    title: "Dining Tables & Floor Seating",
    subtitle: "Serialize opening table sessions across devices and warn on over-capacity parties (FR-029 / FR-030)",
    endpoint: "/dining-tables",
    columns: [
      { key: "label", label: "Table" },
      { key: "seats", label: "Capacity" },
      { key: "active", label: "Active", isStatus: true },
    ],
    createFields: [
      { key: "area_id", label: "Dining Area", required: true, lookupEndpoint: "/areas", lookupLabelKey: "name" },
      { key: "label", label: "Table Code", required: true, defaultValue: "T09" },
      { key: "seats", label: "Seat Capacity", type: "number", defaultValue: "4" },
    ],
    rowActions: [
      { label: "Seat Party (2)", pathSuffix: "seat", tone: "primary", defaultBody: { guests: 2 } },
      { label: "Release Table", pathSuffix: "release", tone: "outline" },
    ],
  },
  "flr/table-sessions": {
    srsScreenId: "UI-FLR-03",
    moduleCode: "FLR",
    title: "Table Sessions",
    subtitle: "Transfer open parties or merge compatible unpaid sessions while preserving origin references (FR-031 / FR-032)",
    endpoint: "/table-sessions",
    columns: [
      { key: "doc_no", label: "Session No" },
      { key: "guests", label: "Guests" },
      { key: "opened_at", label: "Opened At" },
      { key: "status", label: "Status", isStatus: true },
    ],
  },
  "flr/seat-allocations": {
    srsScreenId: "UI-FLR-04",
    moduleCode: "FLR",
    title: "Guest Seat Allocations",
    subtitle: "Assign ordered items to individual guest seats and guard shared unallocated items (FR-033 / FR-034)",
    endpoint: "/seat-allocations",
    columns: [
      { key: "seat_no", label: "Seat #" },
      { key: "quantity", label: "Quantity" },
      { key: "session_id", label: "Session ID" },
      { key: "line_id", label: "Line ID" },
    ],
    createFields: [
      { key: "session_id", label: "Table Session", required: true, lookupEndpoint: "/table-sessions", lookupLabelKey: "doc_no" },
      { key: "line_id", label: "Order Line", required: true, lookupEndpoint: "/order-lines", lookupLabelKey: "id" },
      { key: "seat_no", label: "Guest Seat #", type: "number", required: true, defaultValue: "1" },
      { key: "quantity", label: "Quantity", type: "number", required: true, defaultValue: "1" },
    ],
  },

  // M05 ORD
  "ord/orders": {
    srsScreenId: "UI-ORD-01",
    moduleCode: "ORD",
    title: "Orders",
    subtitle: "Dine-in, takeaway, and delivery orders with trading-day snapshots and incremental round firing (FR-035 / FR-036)",
    endpoint: "/orders",
    createEndpoint: "/orders/open",
    columns: [
      { key: "doc_no", label: "Order No" },
      { key: "pickup_no", label: "Pickup Code" },
      { key: "channel", label: "Channel" },
      { key: "business_date", label: "Trading Date" },
      { key: "send_revision", label: "Send Rev" },
      { key: "status", label: "Status", isStatus: true },
    ],
    rowActions: [
      { label: "Fire Stations", pathSuffix: "submit", tone: "primary" },
      { label: "Cancel", pathSuffix: "cancel", tone: "danger", requiresReason: true },
    ],
  },
  "ord/order-lines": {
    srsScreenId: "UI-ORD-02",
    moduleCode: "ORD",
    title: "Order Lines",
    subtitle: "Frozen price, route, and recipe snapshots with linked revision amendments (FR-037 / FR-038 / FR-044)",
    endpoint: "/order-lines",
    columns: [
      { key: "order_id", label: "Order ID" },
      { key: "quantity", label: "Qty" },
      { key: "unit_price", label: "Unit Price", isMoney: true },
      { key: "note", label: "Prep Note" },
      { key: "revision", label: "Rev" },
      { key: "line_state", label: "State", isStatus: true },
    ],
    rowActions: [{ label: "Void Line", pathSuffix: "void", tone: "danger", requiresReason: true }],
  },
  "ord/line-options": {
    srsScreenId: "UI-ORD-03",
    moduleCode: "ORD",
    title: "Order Line Options",
    subtitle: "Structured modifier choices persisted separately from free-text preparation notes (FR-039 / FR-040)",
    endpoint: "/line-options",
    columns: [
      { key: "preparation_text", label: "Option Label" },
      { key: "quantity", label: "Qty" },
      { key: "price_delta", label: "Price Delta", isMoney: true },
      { key: "line_id", label: "Line ID" },
    ],
  },
  "ord/handoffs": {
    srsScreenId: "UI-ORD-04",
    moduleCode: "ORD",
    title: "Guest & Expediter Handoffs",
    subtitle: "Verify completed vs outstanding station items and record responsible actor at release (FR-041 / FR-042)",
    endpoint: "/handoffs",
    columns: [
      { key: "handoff_type", label: "Type" },
      { key: "recipient_ref", label: "Recipient / Code" },
      { key: "confirmed_at", label: "Timestamp" },
      { key: "completed", label: "Completed", isStatus: true },
    ],
    createFields: [
      { key: "order_id", label: "Order", required: true, lookupEndpoint: "/orders", lookupLabelKey: "doc_no" },
      { key: "recipient_ref", label: "Pickup / Recipient Ref", defaultValue: "Counter 1" },
    ],
    rowActions: [{ label: "Complete Handoff", pathSuffix: "complete", tone: "success" }],
  },

  // M06 KDS
  "kds/stations": {
    srsScreenId: "UI-KDS-01",
    moduleCode: "KDS",
    title: "Preparation Stations",
    subtitle: "Distinct Bar and Hot Kitchen destinations with fallback printer routing (FR-045 / FR-046)",
    endpoint: "/stations",
    columns: [
      { key: "code", label: "Code" },
      { key: "name", label: "Station Name" },
      { key: "device_profile", label: "Device Profile" },
      { key: "fallback_printer", label: "Fallback Printer" },
      { key: "display_online", label: "Display Online", isStatus: true },
    ],
    createFields: [
      { key: "code", label: "Station Code", required: true, defaultValue: "PASTRY" },
      { key: "name", label: "Station Name", required: true, defaultValue: "Pastry & Cold Bar" },
      { key: "fallback_printer", label: "Fallback Printer", defaultValue: "PRN-PP01-PAS" },
    ],
    rowActions: [{ label: "Activate", pathSuffix: "activate", tone: "secondary" }],
  },
  "kds/tickets": {
    srsScreenId: "UI-KDS-02",
    moduleCode: "KDS",
    title: "Station Tickets",
    subtitle: "Deduplicated station dispatches with queue age vs active preparation timers (FR-047 / FR-048 / FR-053)",
    endpoint: "/tickets",
    columns: [
      { key: "doc_no", label: "Ticket No" },
      { key: "station_code", label: "Station" },
      { key: "pickup_no", label: "Pickup" },
      { key: "send_revision", label: "Send Rev" },
      { key: "total_elapsed_seconds", label: "Elapsed (s)" },
      { key: "status", label: "Status", isStatus: true },
    ],
    rowActions: [
      { label: "Acknowledge", pathSuffix: "acknowledge", tone: "outline" },
      { label: "Mark Ready", pathSuffix: "ready", tone: "success" },
    ],
  },
  "kds/ticket-items": {
    srsScreenId: "UI-KDS-03",
    moduleCode: "KDS",
    title: "Station Ticket Items",
    subtitle: "Single preparation start and recipe issue per item revision; pre-start cancel vs post-start disposal (FR-049 / FR-050)",
    endpoint: "/ticket-items",
    columns: [
      { key: "attempt_key", label: "Attempt Key" },
      { key: "quantity", label: "Qty" },
      { key: "line_revision", label: "Line Rev" },
      { key: "is_remake", label: "Remake", isStatus: true },
      { key: "state_code", label: "State", isStatus: true },
    ],
    rowActions: [
      { label: "Start Prep", pathSuffix: "start", tone: "primary" },
      { label: "Finish Ready", pathSuffix: "finish", tone: "success" },
      { label: "Cancel / Dispose", pathSuffix: "cancel", tone: "danger", requiresReason: true },
    ],
  },
  "kds/remakes": {
    srsScreenId: "UI-KDS-04",
    moduleCode: "KDS",
    title: "Authorized Remakes",
    subtitle: "Link replacement items to original preparation attempt and charge inventory without guest surcharge (FR-051 / FR-052)",
    endpoint: "/remakes",
    columns: [
      { key: "reason", label: "Reason" },
      { key: "ticket_item_id", label: "Original Item" },
      { key: "replacement_id", label: "Replacement Item" },
      { key: "status", label: "Status", isStatus: true },
    ],
    createFields: [
      { key: "ticket_item_id", label: "Ticket Item", required: true, lookupEndpoint: "/ticket-items", lookupLabelKey: "attempt_key" },
      { key: "reason", label: "Remake Reason", required: true, defaultValue: "Spilled at bar counter" },
    ],
    rowActions: [{ label: "Authorize Remake", pathSuffix: "authorize", tone: "primary" }],
  },

  // M07 BIL
  "bil/checks": {
    srsScreenId: "UI-BIL-01",
    moduleCode: "BIL",
    title: "Guest Checks",
    subtitle: "Server-side pricing recalculations and unpaid balance closure guards (FR-055 / FR-056 / FR-064)",
    endpoint: "/checks",
    columns: [
      { key: "doc_no", label: "Check No" },
      { key: "currency", label: "Currency" },
      { key: "subtotal", label: "Subtotal", isMoney: true },
      { key: "discount", label: "Discount", isMoney: true },
      { key: "total", label: "Total", isMoney: true },
      { key: "balance_due", label: "Balance Due", isMoney: true },
      { key: "status", label: "Status", isStatus: true },
    ],
    rowActions: [
      { label: "Recalculate", pathSuffix: "calculate", tone: "secondary" },
      { label: "Close Check", pathSuffix: "close", tone: "outline" },
    ],
  },
  "bil/check-lines": {
    srsScreenId: "UI-BIL-02",
    moduleCode: "BIL",
    title: "Check Line Allocations",
    subtitle: "Single allocation conservation and minor-unit discount distribution (FR-057 / FR-058)",
    endpoint: "/check-lines",
    columns: [
      { key: "check_id", label: "Check ID" },
      { key: "quantity", label: "Qty" },
      { key: "gross", label: "Gross", isMoney: true },
      { key: "allocated_discount", label: "Discount", isMoney: true },
      { key: "net", label: "Net", isMoney: true },
    ],
  },
  "bil/splits": {
    srsScreenId: "UI-BIL-03",
    moduleCode: "BIL",
    title: "Bill Splits",
    subtitle: "Split open checks by guest, item, or amount and protect settled child checks (FR-059 / FR-060)",
    endpoint: "/splits",
    columns: [
      { key: "split_method", label: "Method" },
      { key: "amount", label: "Child Share", isMoney: true },
      { key: "source_id", label: "Parent Check" },
      { key: "target_id", label: "Child Check" },
      { key: "committed", label: "Committed", isStatus: true },
    ],
    rowActions: [{ label: "Reverse Unpaid Split", pathSuffix: "reverse", tone: "danger", requiresReason: true }],
  },
  "bil/receipts": {
    srsScreenId: "UI-BIL-04",
    moduleCode: "BIL",
    title: "Final Numbered Receipts",
    subtitle: "One numbered final receipt per settled check and zero-tender duplicate reprints (FR-061 / FR-062)",
    endpoint: "/receipts",
    columns: [
      { key: "receipt_no", label: "Receipt No" },
      { key: "locale", label: "Locale" },
      { key: "reprint_count", label: "Reprints" },
      { key: "issued_at", label: "Issued At" },
      { key: "is_final", label: "Final", isStatus: true },
    ],
    rowActions: [{ label: "Reprint Receipt", pathSuffix: "reprint", tone: "secondary" }],
  },

  // M08 PAY
  "pay/tenders": {
    srsScreenId: "UI-PAY-01",
    moduleCode: "PAY",
    title: "Payment Tenders",
    subtitle: "Multi-tender check settlement separating cash received from cash applied + change (FR-065 / FR-066)",
    endpoint: "/tenders",
    columns: [
      { key: "doc_no", label: "Tender No" },
      { key: "method", label: "Method" },
      { key: "currency", label: "Currency" },
      { key: "received", label: "Received", isMoney: true },
      { key: "applied", label: "Applied ($)", isMoney: true },
      { key: "change_amount", label: "Change", isMoney: true },
      { key: "status", label: "Status", isStatus: true },
    ],
    rowActions: [
      { label: "Authorize", pathSuffix: "authorize", tone: "secondary" },
      { label: "Post", pathSuffix: "post", tone: "success", defaultBody: { verified: true } },
    ],
  },
  "pay/payment-events": {
    srsScreenId: "UI-PAY-02",
    moduleCode: "PAY",
    title: "Provider Payment Callbacks",
    subtitle: "Authenticated idempotent KHQR/PSP webhook ledger matching merchant, amount, and currency (FR-067 / FR-068)",
    endpoint: "/payment-events",
    columns: [
      { key: "provider_ref", label: "Provider Ref" },
      { key: "event_key", label: "Event Key" },
      { key: "amount", label: "Amount", isMoney: true },
      { key: "currency", label: "Currency" },
      { key: "outcome", label: "Outcome", isStatus: true },
      { key: "resolution_code", label: "Resolution" },
    ],
    rowActions: [{ label: "Reconcile", pathSuffix: "reconcile", tone: "secondary" }],
  },
  "pay/refunds": {
    srsScreenId: "UI-PAY-03",
    moduleCode: "PAY",
    title: "Payment Refunds",
    subtitle: "Independent refund approval capped by captured remainder without automatic stock return (FR-069 / FR-070)",
    endpoint: "/refunds",
    columns: [
      { key: "doc_no", label: "Refund No" },
      { key: "amount", label: "Amount", isMoney: true },
      { key: "reason", label: "Reason" },
      { key: "provider_ref", label: "Provider Ref" },
      { key: "status", label: "Status", isStatus: true },
    ],
    createFields: [
      { key: "tender_id", label: "Captured Tender", required: true, lookupEndpoint: "/tenders", lookupLabelKey: "doc_no" },
      { key: "amount", label: "Refund Amount ($)", type: "number", required: true, defaultValue: "1.00" },
      { key: "reason", label: "Refund Reason", required: true, defaultValue: "Customer overcharge adjustment" },
    ],
    rowActions: [
      { label: "Approve", pathSuffix: "approve", tone: "secondary" },
      { label: "Submit & Confirm", pathSuffix: "submit", tone: "success" },
    ],
  },
  "pay/fx-rates": {
    srsScreenId: "UI-PAY-04",
    moduleCode: "PAY",
    title: "Foreign Exchange Rates",
    subtitle: "Snapshot authorized USD/KHR conversion rate on foreign tenders and preserve historical receipts (FR-071 / FR-072)",
    endpoint: "/fx-rates",
    columns: [
      { key: "from_currency", label: "From" },
      { key: "to_currency", label: "To" },
      { key: "rate", label: "Exchange Rate" },
      { key: "effective_at", label: "Effective At" },
      { key: "published", label: "Published", isStatus: true },
    ],
    createFields: [
      { key: "from_currency", label: "From Currency", required: true, defaultValue: "USD" },
      { key: "to_currency", label: "To Currency", required: true, defaultValue: "KHR" },
      { key: "rate", label: "Conversion Rate", type: "number", required: true, defaultValue: "4050" },
    ],
    rowActions: [{ label: "Publish", pathSuffix: "publish", tone: "success" }],
  },

  // M09 REC
  "rec/recipes": {
    srsScreenId: "UI-REC-01",
    moduleCode: "REC",
    title: "Versioned Recipes",
    subtitle: "Version recipes before changing ingredient requirements and block overlapping live versions (FR-073 / FR-074)",
    endpoint: "/recipes",
    columns: [
      { key: "name", label: "Recipe Name" },
      { key: "revision", label: "Revision" },
      { key: "servings", label: "Yield Servings" },
      { key: "yield_unit", label: "Yield Unit" },
      { key: "status", label: "Status", isStatus: true },
    ],
    createFields: [
      { key: "variant_id", label: "Menu Variant", lookupEndpoint: "/variants", lookupLabelKey: "label_en" },
      { key: "name", label: "Recipe Name", required: true, defaultValue: "Large Iced Latte v2" },
      { key: "servings", label: "Servings", type: "number", defaultValue: "1" },
      { key: "yield_unit", label: "Yield Unit", defaultValue: "drink" },
    ],
    rowActions: [
      { label: "Publish (Retire Prior)", pathSuffix: "publish", tone: "success", defaultBody: { auto_retire_prior: true } },
      { label: "Retire", pathSuffix: "retire", tone: "danger" },
    ],
  },
  "rec/components": {
    srsScreenId: "UI-REC-02",
    moduleCode: "REC",
    title: "Recipe Components",
    subtitle: "Convert component units to ingredient base units and reject incompatible units (FR-075 / FR-076)",
    endpoint: "/components",
    columns: [
      { key: "recipe_id", label: "Recipe ID" },
      { key: "ingredient_id", label: "Ingredient ID" },
      { key: "quantity", label: "Quantity" },
      { key: "unit_code", label: "Unit" },
      { key: "loss_factor", label: "Loss Factor" },
    ],
    createFields: [
      { key: "recipe_id", label: "Recipe", required: true, lookupEndpoint: "/recipes", lookupLabelKey: "name" },
      { key: "ingredient_id", label: "Ingredient", required: true, lookupEndpoint: "/ingredients", lookupLabelKey: "name" },
      { key: "quantity", label: "Quantity", type: "number", required: true, defaultValue: "18" },
      { key: "unit_code", label: "Unit (g, kg, ml, L, pcs)", required: true, defaultValue: "g" },
    ],
    rowActions: [{ label: "Validate Conversion", pathSuffix: "validate", tone: "secondary" }],
  },
  "rec/prep-batches": {
    srsScreenId: "UI-REC-03",
    moduleCode: "REC",
    title: "Batch Preparations",
    subtitle: "Consume input lots and create prepared yield lot valued by actual yield unit cost (FR-077 / FR-078)",
    endpoint: "/prep-batches",
    columns: [
      { key: "doc_no", label: "Batch No" },
      { key: "planned_yield", label: "Planned Yield" },
      { key: "actual_yield", label: "Actual Yield" },
      { key: "total_cost", label: "Total Cost", isMoney: true },
      { key: "unit_cost", label: "Unit Cost ($)" },
      { key: "status", label: "Status", isStatus: true },
    ],
    createFields: [
      { key: "recipe_id", label: "Batch Recipe", required: true, lookupEndpoint: "/recipes", lookupLabelKey: "name" },
      { key: "planned_yield", label: "Planned Yield", type: "number", defaultValue: "900" },
      { key: "actual_yield", label: "Actual Yield", type: "number", required: true, defaultValue: "900" },
      { key: "total_cost", label: "Input Total Cost ($)", type: "number", defaultValue: "4.50" },
    ],
    rowActions: [
      { label: "Post Batch", pathSuffix: "post", tone: "success" },
      { label: "Reverse", pathSuffix: "reverse", tone: "danger", requiresReason: true },
    ],
  },
  "rec/usage-events": {
    srsScreenId: "UI-REC-04",
    moduleCode: "REC",
    title: "Recipe Usage Ledger",
    subtitle: "Immutable ingredient consumption ledger at preparation start and linked reversals (FR-079 / FR-080)",
    endpoint: "/usage-events",
    columns: [
      { key: "event_key", label: "Event Key" },
      { key: "quantity", label: "Issued Qty" },
      { key: "unit_cost", label: "Frozen Lot Cost" },
      { key: "lot_id", label: "Lot ID" },
      { key: "created_at", label: "Timestamp" },
    ],
    rowActions: [{ label: "Reverse Duplicate Issue", pathSuffix: "reverse", tone: "danger", requiresReason: true }],
  },

  // M10 INV
  "inv/ingredients": {
    srsScreenId: "UI-INV-01",
    moduleCode: "INV",
    title: "Ingredients Master",
    subtitle: "Designated base units, purchase pack multipliers, and live reorder flags (FR-081 / FR-082)",
    endpoint: "/ingredients",
    columns: [
      { key: "sku", label: "SKU" },
      { key: "name", label: "Name (EN)" },
      { key: "name_km", label: "Name (KM)" },
      { key: "base_unit", label: "Base Unit" },
      { key: "purchase_pack", label: "Pack Size" },
      { key: "available_qty", label: "Available" },
      { key: "reorder_level", label: "Reorder Level" },
    ],
    createFields: [
      { key: "sku", label: "Ingredient SKU", required: true, defaultValue: "ING-MATCHA" },
      { key: "name", label: "Name (EN)", required: true, defaultValue: "Uji Matcha Powder" },
      { key: "name_km", label: "Name (KM)", defaultValue: "ម្សៅម៉ាត់ឆាជប៉ុន" },
      { key: "base_unit", label: "Base Unit (g, ml, pcs)", required: true, defaultValue: "g" },
      { key: "purchase_pack", label: "Base Units per Pack", type: "number", defaultValue: "500" },
      { key: "reorder_level", label: "Reorder Level", type: "number", defaultValue: "400" },
    ],
    rowActions: [{ label: "Activate", pathSuffix: "activate", tone: "secondary" }],
  },
  "inv/lots": {
    srsScreenId: "UI-INV-02",
    moduleCode: "INV",
    title: "Ingredient Lots (FEFO)",
    subtitle: "Earliest-expiry lot allocation excluding quarantined and expired lots (FR-083 / FR-084)",
    endpoint: "/lots",
    columns: [
      { key: "lot_code", label: "Lot Code" },
      { key: "current_qty", label: "Current Balance" },
      { key: "unit_cost", label: "Unit Cost" },
      { key: "expiry", label: "Expiry Date" },
      { key: "state_code", label: "State", isStatus: true },
    ],
    createFields: [
      { key: "ingredient_id", label: "Ingredient", required: true, lookupEndpoint: "/ingredients", lookupLabelKey: "name" },
      { key: "location_id", label: "Location", required: true, lookupEndpoint: "/locations", lookupLabelKey: "location_code" },
      { key: "lot_code", label: "Lot Code", required: true, defaultValue: "LOT-MANUAL-01" },
      { key: "current_qty", label: "Initial Base Quantity", type: "number", defaultValue: "1000" },
      { key: "unit_cost", label: "Cost per Base Unit ($)", type: "number", defaultValue: "0.012" },
    ],
    rowActions: [{ label: "Quarantine Lot", pathSuffix: "quarantine", tone: "danger", requiresReason: true }],
  },
  "inv/movements": {
    srsScreenId: "UI-INV-03",
    moduleCode: "INV",
    title: "Signed Stock Movements",
    subtitle: "Append-only stock ledger preserving original entries on linked error reversals (FR-085 / FR-086)",
    endpoint: "/movements",
    columns: [
      { key: "event_type", label: "Event Type", isStatus: true },
      { key: "signed_qty", label: "Signed Qty" },
      { key: "source_ref", label: "Source Ref" },
      { key: "lot_id", label: "Lot ID" },
      { key: "occurred_at", label: "Occurred At" },
    ],
    rowActions: [{ label: "Compensating Reversal", pathSuffix: "reverse", tone: "danger", requiresReason: true }],
  },
  "inv/locations": {
    srsScreenId: "UI-INV-04",
    moduleCode: "INV",
    title: "Stock Locations",
    subtitle: "Separate store, prep, quarantine, and transit bins; block retirement while stock remains (FR-087 / FR-088)",
    endpoint: "/locations",
    columns: [
      { key: "location_code", label: "Location Code" },
      { key: "name", label: "Location Name" },
      { key: "location_type", label: "Bin Type", isStatus: true },
      { key: "active", label: "Active", isStatus: true },
    ],
    createFields: [
      { key: "location_code", label: "Location Code", required: true, defaultValue: "PP01-COLD-ROOM" },
      { key: "name", label: "Location Name", required: true, defaultValue: "PP01 Walk-In Chiller" },
      {
        key: "location_type",
        label: "Location Type",
        type: "select",
        defaultValue: "store",
        options: [
          { value: "store", label: "Store / Stockroom" },
          { value: "prep", label: "Station Prep Bin" },
          { value: "quarantine", label: "Quarantine Hold" },
          { value: "transit", label: "In-Transit" },
        ],
      },
    ],
    rowActions: [{ label: "Activate", pathSuffix: "activate", tone: "secondary" }],
  },

  // M11 PUR
  "pur/suppliers": {
    srsScreenId: "UI-PUR-01",
    moduleCode: "PUR",
    title: "Suppliers",
    subtitle: "Approve vendors for new purchase commitments and preserve historic references on suspension (FR-089 / FR-090)",
    endpoint: "/suppliers",
    columns: [
      { key: "supplier_code", label: "Code" },
      { key: "name", label: "Supplier Name" },
      { key: "contact_phone", label: "Phone" },
      { key: "currency", label: "Currency" },
      { key: "approved", label: "Approved", isStatus: true },
    ],
    createFields: [
      { key: "supplier_code", label: "Supplier Code", required: true, defaultValue: "SUP-BAK-03" },
      { key: "name", label: "Supplier Name", required: true, defaultValue: "Phnom Penh Artisan Flour Mill" },
      { key: "contact_phone", label: "Contact Phone", defaultValue: "+855 12 222 999" },
      { key: "currency", label: "Currency", defaultValue: "USD" },
    ],
    rowActions: [
      { label: "Approve", pathSuffix: "approve", tone: "success" },
      { label: "Suspend", pathSuffix: "suspend", tone: "danger" },
    ],
  },
  "pur/purchase-orders": {
    srsScreenId: "UI-PUR-02",
    moduleCode: "PUR",
    title: "Purchase Orders",
    subtitle: "Authorize order quantities and prices before receiving and track partial backorders (FR-091 / FR-092)",
    endpoint: "/purchase-orders",
    columns: [
      { key: "doc_no", label: "PO Number" },
      { key: "currency", label: "Currency" },
      { key: "total_amount", label: "Total", isMoney: true },
      { key: "expected_at", label: "Expected At" },
      { key: "status", label: "Status", isStatus: true },
    ],
    rowActions: [
      { label: "Submit", pathSuffix: "submit", tone: "secondary" },
      { label: "Approve", pathSuffix: "approve", tone: "success" },
      { label: "Close", pathSuffix: "close", tone: "outline" },
    ],
  },
  "pur/goods-receipts": {
    srsScreenId: "UI-PUR-03",
    moduleCode: "PUR",
    title: "Goods Receipts (GRN)",
    subtitle: "Post accepted packs into base units and deduplicate supplier delivery references (FR-093 / FR-094)",
    endpoint: "/goods-receipts",
    columns: [
      { key: "doc_no", label: "GRN Number" },
      { key: "supplier_ref", label: "Delivery Note" },
      { key: "supplier_name", label: "Supplier" },
      { key: "total", label: "Total", isMoney: true },
      { key: "status", label: "Status", isStatus: true },
    ],
    rowActions: [
      { label: "Post GRN", pathSuffix: "post", tone: "success" },
      { label: "Reverse", pathSuffix: "reverse", tone: "danger", requiresReason: true },
    ],
  },
  "pur/transfers": {
    srsScreenId: "UI-PUR-04",
    moduleCode: "PUR",
    title: "Branch & Bin Stock Transfers",
    subtitle: "Track stock in transit and keep unresolved destination discrepancies visible (FR-095 / FR-096)",
    endpoint: "/transfers",
    columns: [
      { key: "doc_no", label: "Transfer No" },
      { key: "from_id", label: "Origin Bin" },
      { key: "to_id", label: "Destination Bin" },
      { key: "status", label: "Status", isStatus: true },
    ],
    rowActions: [
      { label: "Dispatch", pathSuffix: "dispatch", tone: "primary" },
      { label: "Receive Full", pathSuffix: "receive", tone: "success" },
      { label: "Dispute", pathSuffix: "dispute", tone: "danger", requiresReason: true },
    ],
  },

  // M12 CNT
  "cnt/waste": {
    srsScreenId: "UI-CNT-01",
    moduleCode: "CNT",
    title: "Waste & Spoilage Log",
    subtitle: "Distinguish unissued stock spoilage from already-issued prepared discards with mandatory reason & unit (FR-097 / FR-098)",
    endpoint: "/waste",
    createEndpoint: "/waste/record",
    columns: [
      { key: "reason_code", label: "Reason" },
      { key: "quantity", label: "Quantity" },
      { key: "unit_code", label: "Unit" },
      { key: "already_issued", label: "Already Issued", isStatus: true },
      { key: "cost_amount", label: "Cost", isMoney: true },
    ],
    createFields: [
      { key: "lot_id", label: "Source Lot", required: true, lookupEndpoint: "/lots", lookupLabelKey: "lot_code" },
      { key: "quantity", label: "Spoilage Quantity", type: "number", required: true, defaultValue: "50" },
      { key: "unit_code", label: "Unit (g, ml, pcs)", required: true, defaultValue: "ml" },
      { key: "reason_code", label: "Spoilage Reason", required: true, defaultValue: "STEAMER_SPILL" },
    ],
    rowActions: [{ label: "Approve", pathSuffix: "approve", tone: "success" }],
  },
  "cnt/counts": {
    srsScreenId: "UI-CNT-02",
    moduleCode: "CNT",
    title: "Blind Stock Counts",
    subtitle: "Freeze cutoff snapshot isolating later movements and hide expected balances from blind counters (FR-099 / FR-100)",
    endpoint: "/counts",
    columns: [
      { key: "doc_no", label: "Count No" },
      { key: "scope_code", label: "Scope" },
      { key: "blind_mode", label: "Blind Mode", isStatus: true },
      { key: "cutoff_at", label: "Cutoff At" },
      { key: "status", label: "Status", isStatus: true },
    ],
    createFields: [
      { key: "location_id", label: "Count Location", required: true, lookupEndpoint: "/locations", lookupLabelKey: "location_code" },
      { key: "scope_code", label: "Scope", defaultValue: "END_OF_DAY_BAR" },
    ],
    rowActions: [
      { label: "Freeze Snapshot", pathSuffix: "freeze", tone: "secondary" },
      { label: "Close Count", pathSuffix: "close", tone: "outline" },
    ],
  },
  "cnt/count-lines": {
    srsScreenId: "UI-CNT-03",
    moduleCode: "CNT",
    title: "Stock Count Observations",
    subtitle: "Calculate variance = observed - expected in base units and preserve separate recount passes (FR-101 / FR-102)",
    endpoint: "/count-lines",
    createEndpoint: "/count-lines/record",
    columns: [
      { key: "count_id", label: "Count ID" },
      { key: "ingredient_id", label: "Ingredient ID" },
      { key: "counted_qty", label: "Observed" },
      { key: "expected_qty", label: "Expected" },
      { key: "variance_qty", label: "Variance" },
      { key: "pass_no", label: "Pass #" },
    ],
    createFields: [
      { key: "count_id", label: "Frozen Count", required: true, lookupEndpoint: "/counts", lookupLabelKey: "doc_no" },
      { key: "ingredient_id", label: "Ingredient", required: true, lookupEndpoint: "/ingredients", lookupLabelKey: "name" },
      { key: "counted_qty", label: "Observed Quantity", type: "number", required: true, defaultValue: "1945" },
    ],
  },
  "cnt/adjustments": {
    srsScreenId: "UI-CNT-04",
    moduleCode: "CNT",
    title: "Stock Variance Adjustments",
    subtitle: "Enforce independent supervisor authorization and single adjustment posting per variance (FR-103 / FR-104)",
    endpoint: "/adjustments",
    columns: [
      { key: "doc_no", label: "Adjustment No" },
      { key: "delta", label: "Signed Delta" },
      { key: "reason_code", label: "Reason" },
      { key: "movement_ref", label: "Movement Ref" },
      { key: "status", label: "Status", isStatus: true },
    ],
    createFields: [
      { key: "line_id", label: "Count Line", required: true, lookupEndpoint: "/count-lines", lookupLabelKey: "id" },
      { key: "reason_code", label: "Reason Code", required: true, defaultValue: "COUNT_VARIANCE" },
    ],
    rowActions: [
      { label: "Approve", pathSuffix: "approve", tone: "secondary" },
      { label: "Post Adjustment", pathSuffix: "post", tone: "success" },
    ],
  },

  // M13 CRM
  "crm/customers": {
    srsScreenId: "UI-CRM-01",
    moduleCode: "CRM",
    title: "Customers & Loyalty Profiles",
    subtitle: "Optional guest enrollment and duplicate phone review before manual profile merge (FR-105 / FR-106)",
    endpoint: "/customers",
    createEndpoint: "/customers/register",
    columns: [
      { key: "customer_no", label: "Customer No" },
      { key: "name", label: "Member Name" },
      { key: "phone", label: "Phone" },
      { key: "locale", label: "Locale" },
      { key: "points_balance", label: "Points" },
      { key: "duplicate_review_required", label: "Dup Review", isStatus: true },
    ],
    createFields: [
      { key: "name", label: "Customer Name", required: true },
      { key: "phone", label: "Mobile Phone", defaultValue: "+855 12 900 100" },
      { key: "locale", label: "Preferred Locale (en/km)", defaultValue: "km" },
    ],
  },
  "crm/loyalty-rules": {
    srsScreenId: "UI-CRM-02",
    moduleCode: "CRM",
    title: "Loyalty Program Rules",
    subtitle: "Versioned net-spend point earning excluding service charges and taxes (FR-107 / FR-108)",
    endpoint: "/loyalty-rules",
    columns: [
      { key: "name", label: "Program Rule" },
      { key: "version", label: "Version" },
      { key: "points_per_unit", label: "Pts / USD" },
      { key: "minimum_spend", label: "Min Spend", isMoney: true },
      { key: "exclude_service_and_tax", label: "Excl Tax/Svc", isStatus: true },
      { key: "published", label: "Published", isStatus: true },
    ],
    createFields: [
      { key: "name", label: "Rule Name", required: true, defaultValue: "Double Points Weekend" },
      { key: "points_per_unit", label: "Points per Whole USD", type: "number", defaultValue: "2" },
      { key: "minimum_spend", label: "Minimum Spend ($)", type: "number", defaultValue: "5.00" },
    ],
    rowActions: [{ label: "Publish", pathSuffix: "publish", tone: "success" }],
  },
  "crm/point-events": {
    srsScreenId: "UI-CRM-03",
    moduleCode: "CRM",
    title: "Loyalty Point Ledger",
    subtitle: "Idempotent point awards, redemptions, and proportional refund reversals (FR-109 / FR-110)",
    endpoint: "/point-events",
    columns: [
      { key: "event_type", label: "Type", isStatus: true },
      { key: "points", label: "Signed Points" },
      { key: "event_key", label: "Event Key" },
      { key: "customer_id", label: "Customer ID" },
      { key: "created_at", label: "Timestamp" },
    ],
  },
  "crm/consents": {
    srsScreenId: "UI-CRM-04",
    moduleCode: "CRM",
    title: "Customer Messaging Consents",
    subtitle: "Separate operational pickup notices from promotional opt-ins and verify at dispatch (FR-111 / FR-112)",
    endpoint: "/consents",
    columns: [
      { key: "purpose", label: "Purpose" },
      { key: "channel", label: "Channel" },
      { key: "allowed", label: "Allowed", isStatus: true },
      { key: "changed_at", label: "Changed At" },
    ],
    createFields: [
      { key: "customer_id", label: "Customer", required: true, lookupEndpoint: "/customers", lookupLabelKey: "name" },
      {
        key: "purpose",
        label: "Consent Purpose",
        type: "select",
        defaultValue: "promotional",
        options: [
          { value: "pickup_notice", label: "Operational Pickup Notice" },
          { value: "promotional", label: "Promotional Marketing" },
        ],
      },
      { key: "channel", label: "Channel (sms / telegram)", defaultValue: "sms" },
    ],
    rowActions: [{ label: "Withdraw Opt-In", pathSuffix: "withdraw", tone: "danger" }],
  },

  // M14 DLV
  "dlv/channel-orders": {
    srsScreenId: "UI-DLV-01",
    moduleCode: "DLV",
    title: "Delivery Partner Orders",
    subtitle: "Deduplicate external partner references and hold unmapped menu codes for review (FR-113 / FR-114)",
    endpoint: "/channel-orders",
    columns: [
      { key: "partner_code", label: "Partner" },
      { key: "external_ref", label: "External Ref" },
      { key: "promised_at", label: "Promised At" },
      { key: "status", label: "Status", isStatus: true },
    ],
    createFields: [
      { key: "partner_code", label: "Partner Name", required: true, defaultValue: "GrabFood" },
      { key: "external_ref", label: "External Reference", required: true, defaultValue: "EXT-2026-88" },
    ],
    rowActions: [
      { label: "Accept & Fire", pathSuffix: "accept", tone: "success" },
      { label: "Reject", pathSuffix: "reject", tone: "danger" },
    ],
  },
  "dlv/pickup-queue": {
    srsScreenId: "UI-DLV-02",
    moduleCode: "DLV",
    title: "Pickup Queue",
    subtitle: "Sanitized pickup announcements and immediate removal upon collection (FR-115 / FR-116)",
    endpoint: "/pickup-queue",
    columns: [
      { key: "public_code", label: "Public Code" },
      { key: "counter_label", label: "Counter" },
      { key: "ready_at", label: "Ready At" },
      { key: "collected_at", label: "Collected At" },
      { key: "state", label: "State", isStatus: true },
    ],
    rowActions: [
      { label: "Announce Ready", pathSuffix: "announce", tone: "primary" },
      { label: "Confirm Collected", pathSuffix: "collect", tone: "success" },
    ],
  },
  "dlv/dispatches": {
    srsScreenId: "UI-DLV-03",
    moduleCode: "DLV",
    title: "Courier Dispatches",
    subtitle: "Record courier handoff separately from delivery proof and mask PII from unauthorized roles (FR-117 / FR-118)",
    endpoint: "/dispatches",
    columns: [
      { key: "doc_no", label: "Dispatch No" },
      { key: "courier_ref", label: "Courier" },
      { key: "delivery_address", label: "Delivery Address" },
      { key: "proof_ref", label: "Proof Ref" },
      { key: "status", label: "Status", isStatus: true },
    ],
    rowActions: [
      { label: "Release to Courier", pathSuffix: "release", tone: "primary" },
      { label: "Confirm Delivered", pathSuffix: "complete", tone: "success" },
    ],
  },
  "dlv/partner-settlements": {
    srsScreenId: "UI-DLV-04",
    moduleCode: "DLV",
    title: "Partner Remittance Settlements",
    subtitle: "Separate platform fees from gross food sales and flag short provider settlements (FR-119 / FR-120)",
    endpoint: "/partner-settlements",
    columns: [
      { key: "gross", label: "Gross Sales", isMoney: true },
      { key: "fee", label: "Platform Fee", isMoney: true },
      { key: "net", label: "Expected Net", isMoney: true },
      { key: "received", label: "Received", isMoney: true },
      { key: "shortage", label: "Shortage", isMoney: true },
      { key: "status", label: "Status", isStatus: true },
    ],
    createFields: [
      { key: "channel_order_id", label: "Channel Order", required: true, lookupEndpoint: "/channel-orders", lookupLabelKey: "external_ref" },
      { key: "gross", label: "Gross Sales ($)", type: "number", required: true, defaultValue: "20.00" },
      { key: "fee", label: "Platform Fee ($)", type: "number", required: true, defaultValue: "3.00" },
      { key: "received", label: "Remitted Amount ($)", type: "number", defaultValue: "17.00" },
    ],
    rowActions: [{ label: "Reconcile", pathSuffix: "reconcile", tone: "secondary" }],
  },

  // M15 FIN
  "fin/shifts": {
    srsScreenId: "UI-FIN-01",
    moduleCode: "FIN",
    title: "Register Shifts",
    subtitle: "One open drawer session per terminal and currency preserving midnight trading date (FR-121 / FR-122)",
    endpoint: "/shifts",
    createEndpoint: "/shifts/start",
    columns: [
      { key: "doc_no", label: "Shift No" },
      { key: "business_date", label: "Trading Date" },
      { key: "currency", label: "Currency" },
      { key: "float_amount", label: "Opening Float", isMoney: true },
      { key: "status", label: "Status", isStatus: true },
    ],
  },
  "fin/cash-entries": {
    srsScreenId: "UI-FIN-02",
    moduleCode: "FIN",
    title: "Physical Cash Drawer Entries",
    subtitle: "Signed cash sales, refunds, payouts, and drops excluding non-cash QR tenders (FR-123 / FR-124)",
    endpoint: "/cash-entries",
    columns: [
      { key: "reason_code", label: "Reason", isStatus: true },
      { key: "signed_amount", label: "Signed Amount", isMoney: true },
      { key: "event_ref", label: "Event Ref" },
      { key: "created_at", label: "Timestamp" },
    ],
    rowActions: [{ label: "Reverse Entry", pathSuffix: "reverse", tone: "danger", requiresReason: true }],
  },
  "fin/closings": {
    srsScreenId: "UI-FIN-03",
    moduleCode: "FIN",
    title: "Drawer Closings & Variance Review",
    subtitle: "Expected vs counted cash reconciliation requiring independent review on shortages (FR-125 / FR-126)",
    endpoint: "/closings",
    columns: [
      { key: "expected", label: "Expected", isMoney: true },
      { key: "counted", label: "Counted", isMoney: true },
      { key: "difference", label: "Difference", isMoney: true },
      { key: "disposition_note", label: "Disposition" },
      { key: "reviewed_by", label: "Reviewer" },
    ],
    rowActions: [{ label: "Approve Variance Review", pathSuffix: "review", tone: "success" }],
  },
  "fin/journals": {
    srsScreenId: "UI-FIN-04",
    moduleCode: "FIN",
    title: "Accounting Export Journals",
    subtitle: "Single-currency balanced double-entry ledger preserving stable journal IDs on replay (FR-127 / FR-128)",
    endpoint: "/journals",
    columns: [
      { key: "posting_date", label: "Posting Date" },
      { key: "event_ref", label: "Event Ref" },
      { key: "account_code", label: "Account" },
      { key: "account_name", label: "Account Name" },
      { key: "debit", label: "Debit", isMoney: true },
      { key: "credit", label: "Credit", isMoney: true },
      { key: "exported", label: "Exported", isStatus: true },
    ],
    rowActions: [{ label: "Export Event", pathSuffix: "export", tone: "secondary" }],
  },

  // M16 RPT
  "rpt/report-runs": {
    srsScreenId: "UI-RPT-01",
    moduleCode: "RPT",
    title: "Saved Report Runs",
    subtitle: "Reproducible report snapshots preserving outlet scope, cost policy, and cutoff evidence (FR-129 / FR-130)",
    endpoint: "/report-runs",
    createEndpoint: "/report-runs/run",
    columns: [
      { key: "report_code", label: "Report Code" },
      { key: "row_count", label: "Rows" },
      { key: "cutoff_at", label: "Cutoff Timestamp" },
    ],
    createFields: [
      { key: "report_code", label: "Report Code (RPT-01..RPT-18)", required: true, defaultValue: "RPT-01" },
    ],
  },
  "rpt/audit-events": {
    srsScreenId: "UI-RPT-02",
    moduleCode: "RPT",
    title: "Governance Audit Events",
    subtitle: "Immutable log of price, recipe, comp, void, refund, and approval decisions with secret redaction (FR-131 / FR-132)",
    endpoint: "/audit-events",
    columns: [
      { key: "occurred_at", label: "Occurred At" },
      { key: "actor_ref", label: "Actor" },
      { key: "action_code", label: "Action", isStatus: true },
      { key: "source_ref", label: "Source Ref" },
      { key: "reviewed_by", label: "Reviewed By" },
    ],
    rowActions: [{ label: "Mark Reviewed", pathSuffix: "review", tone: "secondary" }],
  },
  "rpt/imports": {
    srsScreenId: "UI-RPT-03",
    moduleCode: "RPT",
    title: "Staged Data Imports",
    subtitle: "Stage and validate menu, recipe, and opening inventory batches with idempotent key replay (FR-133 / FR-134)",
    endpoint: "/imports",
    columns: [
      { key: "doc_no", label: "Batch No" },
      { key: "batch_type", label: "Batch Type" },
      { key: "row_count", label: "Rows" },
      { key: "errors", label: "Errors" },
      { key: "status", label: "Status", isStatus: true },
    ],
    createFields: [
      {
        key: "batch_type",
        label: "Batch Type",
        type: "select",
        defaultValue: "menu",
        options: [
          { value: "menu", label: "Menu Items" },
          { value: "recipes", label: "Recipes" },
          { value: "inventory", label: "Opening Inventory" },
        ],
      },
      {
        key: "rows",
        label: "JSON Rows Payload",
        type: "json",
        defaultValue: '[{"sku":"MNU-TEA-01","category":"Beverage","label_en":"Jasmine Green Tea","label_km":"តែបៃតងផ្កាម្លិះ","price":2.25}]',
      },
    ],
    rowActions: [
      { label: "Validate", pathSuffix: "validate", tone: "secondary" },
      { label: "Commit Live", pathSuffix: "commit", tone: "success" },
    ],
  },
  "rpt/device-jobs": {
    srsScreenId: "UI-RPT-04",
    moduleCode: "RPT",
    title: "Durable Output & Printer Jobs",
    subtitle: "Transactional station/receipt outbox supporting safe retries without repeating business events (FR-054 / FR-135 / FR-136)",
    endpoint: "/device-jobs",
    columns: [
      { key: "job_type", label: "Job Type" },
      { key: "operation_key", label: "Operation Key" },
      { key: "attempt_count", label: "Attempts" },
      { key: "outcome", label: "Outcome", isStatus: true },
      { key: "acknowledged_at", label: "Acknowledged At" },
    ],
    rowActions: [
      { label: "Dispatch", pathSuffix: "dispatch", tone: "secondary" },
      { label: "Safe Retry", pathSuffix: "retry", tone: "primary" },
    ],
  },
};

export function ModuleResourceExplorer({
  moduleSlug,
  resourceSlug,
  initialRecordId,
}: {
  moduleSlug: string;
  resourceSlug: string;
  initialRecordId?: string;
}) {
  const router = useRouter();
  const { activeOutlet, can, tr, trStatus } = useAuth();
  const key = `${moduleSlug}/${resourceSlug}`;
  const config = SRS_RESOURCE_REGISTRY[key];

  const [rows, setRows] = useState<any[]>([]);
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(25);
  const [search, setSearch] = useState("");
  const [sortCol, setSortCol] = useState<string | null>(null);
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");
  const [busy, setBusy] = useState(false);
  const [banner, setBanner] = useState<{ tone: "success" | "danger" | "info"; text: string } | null>(null);

  // Create Modal
  const [createOpen, setCreateOpen] = useState(initialRecordId === "new");
  const [formValues, setFormValues] = useState<Record<string, string>>({});
  const [lookups, setLookups] = useState<Record<string, { value: string; label: string }[]>>({});

  // Inspect & Audit History Modal
  const [inspected, setInspected] = useState<any | null>(null);
  const [historyEvents, setHistoryEvents] = useState<any[]>([]);

  const loadList = useCallback(async () => {
    if (!config) return;
    setBusy(true);
    try {
      const qs = new URLSearchParams({
        page: String(page),
        page_size: String(pageSize),
      });
      if (search.trim()) qs.set("q", search.trim());
      const res = await apiFetch(`${config.endpoint}?${qs.toString()}`);
      setRows(res?.items || res?.data || []);
      setTotal(Number(res?.total ?? (res?.items?.length || 0)));
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Failed to load records" });
    } finally {
      setBusy(false);
    }
  }, [config, page, pageSize, search]);

  useEffect(() => {
    loadList();
  }, [loadList, activeOutlet?.id]);

  const openCreateModal = async () => {
    if (!config?.createFields) return;
    const defaults: Record<string, string> = {};
    const fetchedLookups: Record<string, { value: string; label: string }[]> = {};
    for (const f of config.createFields) {
      defaults[f.key] = f.defaultValue ?? "";
      if (f.lookupEndpoint) {
        try {
          const lRes = await apiFetch(`${f.lookupEndpoint}?page_size=50`);
          const items = lRes?.items || lRes?.data || [];
          const opts = items.map((it: any) => ({
            value: String(it.id),
            label: String(it[f.lookupLabelKey || "name"] || it.doc_no || it.code || it.id),
          }));
          fetchedLookups[f.key] = opts;
          if (!defaults[f.key] && opts[0]) defaults[f.key] = opts[0].value;
        } catch {
          fetchedLookups[f.key] = [];
        }
      }
    }
    setLookups(fetchedLookups);
    setFormValues(defaults);
    setCreateOpen(true);
  };

  useEffect(() => {
    if (initialRecordId === "new" && config?.createFields) {
      openCreateModal();
    } else if (initialRecordId && initialRecordId !== "new" && config) {
      inspectRecord(initialRecordId);
    }
  }, [initialRecordId]);

  const inspectRecord = async (id: string) => {
    if (!config) return;
    try {
      const [recRes, histRes] = await Promise.all([
        apiFetch(`${config.endpoint}/${id}`),
        apiFetch(`${config.endpoint}/${id}/history`).catch(() => ({ data: [] })),
      ]);
      setInspected(recRes?.data || null);
      setHistoryEvents(histRes?.data || []);
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Could not load record detail" });
    }
  };

  const handleCreateSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!config) return;
    setBanner(null);
    const body: Record<string, unknown> = {};
    for (const f of config.createFields || []) {
      const raw = formValues[f.key];
      if (f.type === "number") body[f.key] = Number(raw);
      else if (f.type === "json") {
        try {
          body[f.key] = JSON.parse(raw || "[]");
        } catch {
          setBanner({ tone: "danger", text: `Invalid JSON in ${f.label}` });
          return;
        }
      } else if (raw !== undefined && raw !== "") {
        body[f.key] = raw;
      }
    }
    try {
      await apiFetch(config.createEndpoint || config.endpoint, {
        method: "POST",
        body: JSON.stringify(body),
      });
      setCreateOpen(false);
      setBanner({ tone: "success", text: "Record created successfully." });
      await loadList();
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Create failed" });
    }
  };

  const executeRowAction = async (rowId: string, act: ActionSpec) => {
    if (!config) return;
    setBanner(null);
    const body: Record<string, unknown> = { ...(act.defaultBody || {}) };
    if (act.requiresReason) {
      body.reason = "Authorized operational action";
    }
    try {
      const url = act.collectionAction
        ? `${config.endpoint}/${act.pathSuffix}`
        : `${config.endpoint}/${rowId}/${act.pathSuffix}`;
      await apiFetch(url, {
        method: "POST",
        body: JSON.stringify(body),
      });
      setBanner({ tone: "success", text: `${act.label} completed.` });
      await loadList();
      if (inspected?.id === rowId) {
        await inspectRecord(rowId);
      }
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || `${act.label} blocked` });
    }
  };

  const sortedRows = useMemo(() => {
    if (!sortCol) return rows;
    return [...rows].sort((a, b) => {
      const av = a[sortCol];
      const bv = b[sortCol];
      const cmp = String(av ?? "").localeCompare(String(bv ?? ""), undefined, { numeric: true });
      return sortDir === "asc" ? cmp : -cmp;
    });
  }, [rows, sortCol, sortDir]);

  if (!config) {
    return (
      <Section title="Unknown SRS Resource">
        <p className="khmer-safe text-sm text-muted-foreground">
          {tr("Route is not registered in the 16-module SRS screen map.")}
        </p>
      </Section>
    );
  }

  const canCreate = Boolean(config.createFields?.length) && (can(config.moduleCode, "create") || can(config.moduleCode, "execute"));

  return (
    <div className="space-y-6">
      <PageHeader
        icon={Database}
        title={config.title}
        subtitle={config.subtitle}
        badge={<Badge tone="primary">{config.srsScreenId}</Badge>}
        action={
          <>
            <Button variant="outline" size="sm" onClick={loadList} disabled={busy}>
              <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} />
              {tr("Refresh")}
            </Button>
            {canCreate ? (
              <Button size="sm" onClick={openCreateModal}>
                <Plus className="h-4 w-4" />
                {tr("Create")}
              </Button>
            ) : null}
          </>
        }
      />

      {banner ? (
        <div
          className={`khmer-safe rounded-2xl border px-4 py-3 text-sm font-medium ${
            banner.tone === "success"
              ? "border-success/25 bg-success-soft text-success"
              : "border-danger/25 bg-danger-soft text-danger"
          }`}
        >
          {banner.text}
        </div>
      ) : null}

      <Section
        title={config.title}
        flush
        actions={
          <div className="w-64">
            <Input
              value={search}
              onChange={(e) => {
                setPage(1);
                setSearch(e.target.value);
              }}
              placeholder="Filter records..."
            />
          </div>
        }
      >
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead>
              <tr>
                {config.columns.map((col) => (
                  <Th
                    key={col.key}
                    align={col.isMoney ? "right" : "left"}
                    sortable
                    sortDir={sortCol === col.key ? sortDir : null}
                    onSort={() => {
                      if (sortCol === col.key) setSortDir((d) => (d === "asc" ? "desc" : "asc"));
                      else {
                        setSortCol(col.key);
                        setSortDir("asc");
                      }
                    }}
                  >
                    {col.label}
                  </Th>
                ))}
                <Th align="right">Actions</Th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border">
              {sortedRows.length === 0 ? (
                <TableEmpty colSpan={config.columns.length + 1} message="No records found for this outlet scope" />
              ) : (
                sortedRows.map((row) => (
                  <tr key={row.id} className="hover:bg-muted/40">
                    {config.columns.map((col) => {
                      const raw = row[col.key];
                      if (col.isStatus) {
                        const statusText =
                          typeof raw === "boolean" ? (raw ? "Active" : "Inactive") : String(raw ?? "—");
                        return (
                          <td key={col.key} className="px-4 py-3">
                            <Badge tone={statusToTone(statusText)} dot>
                              {trStatus(statusText)}
                            </Badge>
                          </td>
                        );
                      }
                      if (col.isMoney) {
                        return (
                          <td key={col.key} className="tabular-nums px-4 py-3 text-right font-semibold">
                            {raw === null || raw === undefined ? "—" : formatUSD(raw)}
                          </td>
                        );
                      }
                      const str =
                        raw === null || raw === undefined
                          ? "—"
                          : typeof raw === "object"
                          ? JSON.stringify(raw)
                          : String(raw);
                      return (
                        <td key={col.key} className="khmer-safe max-w-[220px] truncate px-4 py-3 text-xs font-medium">
                          {str}
                        </td>
                      );
                    })}
                    <td className="px-4 py-2.5 text-right">
                      <div className="inline-flex flex-wrap items-center justify-end gap-1.5">
                        <Button variant="ghost" size="xs" onClick={() => inspectRecord(row.id)}>
                          <Eye className="h-3.5 w-3.5" />
                          {tr("Inspect")}
                        </Button>
                        {(config.rowActions || []).map((act) => (
                          <Button
                            key={act.pathSuffix}
                            variant={act.tone || "outline"}
                            size="xs"
                            onClick={() => executeRowAction(row.id, act)}
                          >
                            <Play className="h-3 w-3" />
                            {tr(act.label)}
                          </Button>
                        ))}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>

        <PaginationBar
          page={page}
          pageSize={pageSize}
          total={total}
          onPageChange={setPage}
          onPageSizeChange={(ps) => {
            setPage(1);
            setPageSize(ps);
          }}
        />
      </Section>

      {/* Create Record Modal */}
      <Modal
        open={createOpen}
        onClose={() => {
          setCreateOpen(false);
          if (initialRecordId === "new") router.replace(`/${moduleSlug}/${resourceSlug}`);
        }}
        title={`Create ${config.title}`}
        subtitle={`${config.srsScreenId} · ${config.endpoint}`}
      >
        <form onSubmit={handleCreateSubmit} className="space-y-4">
          {(config.createFields || []).map((f) => (
            <div key={f.key}>
              <FieldLabel required={f.required}>{f.label}</FieldLabel>
              {f.type === "select" ? (
                <Select
                  value={formValues[f.key] || ""}
                  onChange={(v) => setFormValues({ ...formValues, [f.key]: v })}
                  options={f.options || []}
                />
              ) : f.lookupEndpoint ? (
                <Select
                  value={formValues[f.key] || ""}
                  onChange={(v) => setFormValues({ ...formValues, [f.key]: v })}
                  options={lookups[f.key] || []}
                />
              ) : (
                <Input
                  type={f.type === "number" ? "number" : "text"}
                  step={f.type === "number" ? "any" : undefined}
                  value={formValues[f.key] || ""}
                  onChange={(e) => setFormValues({ ...formValues, [f.key]: e.target.value })}
                  required={f.required}
                />
              )}
            </div>
          ))}
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="outline" onClick={() => setCreateOpen(false)}>
              {tr("Cancel")}
            </Button>
            <Button type="submit">{tr("Save")}</Button>
          </div>
        </form>
      </Modal>

      {/* Record Detail & Audit History Modal */}
      <Modal
        open={Boolean(inspected)}
        onClose={() => setInspected(null)}
        title={`Record Detail & Audit History (${config.srsScreenId})`}
        maxWidth="max-w-2xl"
      >
        {inspected ? (
          <div className="space-y-4">
            <pre className="max-h-64 overflow-auto rounded-xl border border-border bg-muted/40 p-3.5 font-mono text-xs text-foreground">
              {JSON.stringify(inspected, null, 2)}
            </pre>

            <div>
              <h4 className="khmer-safe mb-2 flex items-center gap-1.5 text-xs font-bold uppercase text-muted-foreground">
                <History className="h-3.5 w-3.5" />
                {tr("Immutable Audit Events")} ({historyEvents.length})
              </h4>
              {historyEvents.length === 0 ? (
                <p className="khmer-safe text-xs text-muted-foreground">
                  {tr("No state-change audit events recorded for this entity ID yet.")}
                </p>
              ) : (
                <div className="max-h-48 space-y-1.5 overflow-y-auto">
                  {historyEvents.map((ev) => (
                    <div key={ev.id} className="rounded-xl border border-border p-2.5 text-xs">
                      <div className="flex items-center justify-between">
                        <Badge tone="primary">{ev.action_code}</Badge>
                        <span className="tabular-nums text-muted-foreground">
                          {new Date(ev.occurred_at).toLocaleString()}
                        </span>
                      </div>
                      <p className="mt-1 font-mono text-[11px] text-muted-foreground">
                        Actor: {ev.actor_ref} · {JSON.stringify(ev.before_after)}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
