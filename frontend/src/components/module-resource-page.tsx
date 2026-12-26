"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { Database, Eye, History, Plus, RefreshCw } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { MenuPhoto } from "@/components/menu-photo";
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
import { CHANNEL_NAMES } from "@/lib/i18n";
import { apiFetch, formatUSD } from "@/lib/api";

export interface FieldSpec {
  key: string;
  label: string;
  type?: "text" | "number" | "select" | "json" | "password";
  required?: boolean;
  defaultValue?: string;
  options?: { value: string; label: string }[];
  lookupEndpoint?: string;
  lookupLabelKey?: string;
  /** Shown before the lookup label, for records whose name alone is not unique. */
  lookupPrefixKey?: string;
}

/** The value that tells where a record is in its life, whatever the resource calls it. */
const recordState = (row: any): string =>
  String([row.status, row.state_code, row.state, row.outcome].find((v) => typeof v === "string") ?? "");

export interface ActionSpec {
  label: string;
  method?: "POST";
  pathSuffix: string;
  collectionAction?: boolean;
  tone?: "primary" | "secondary" | "danger" | "success" | "outline";
  defaultBody?: Record<string, unknown>;
  requiresReason?: boolean;
  /** Asks for a yes first and says what will happen. */
  note?: string;
  /** Details the person has to enter before the action runs. */
  prompts?: FieldSpec[];
  /** Record states in which the action is offered; omit to offer it always. */
  states?: string[];
  /** Offered only while this flag on the record is false. */
  unlessSet?: string;
  /** The access the action needs; the default is execute. */
  needs?: "approve" | "execute";
}

export interface ResourceConfig {
  srsScreenId: string;
  moduleCode: string;
  title: string;
  subtitle: string;
  endpoint: string;
  createEndpoint?: string;
  columns: { key: string; label: string; isMoney?: boolean; isStatus?: boolean; isPhoto?: boolean }[];
  createFields?: FieldSpec[];
  /** Turns the form values into the request body when they do not map one to one. */
  toBody?: (values: Record<string, unknown>) => Record<string, unknown>;
  rowActions?: ActionSpec[];
}

export const SRS_RESOURCE_REGISTRY: Record<string, ResourceConfig> = {
  // Outlets & Staff
  "iam/outlets": {
    srsScreenId: "UI-IAM-01",
    moduleCode: "IAM",
    title: "Outlets",
    subtitle: "Manage branch locations, time zones, base currencies, and daily trading cutoffs",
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
    title: "POS Terminals",
    subtitle: "Pair registers and service tablets to approved outlets and manage receipt printer profiles",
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
    title: "Staff Accounts",
    subtitle: "Manage individual staff profiles, discount limits, two-factor authentication, and account status",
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
      { key: "password", label: "Initial Password", required: true, type: "password" },
      { key: "discount_ceiling", label: "Discount Ceiling ($)", type: "number", defaultValue: "1.00" },
    ],
    rowActions: [
      {
        label: "New Password",
        pathSuffix: "reset-password",
        tone: "secondary",
        note: "This person is signed out everywhere and gets a temporary password. At the next sign-in they choose their own.",
      },
      { label: "Suspend", pathSuffix: "disable", tone: "danger", requiresReason: true },
    ],
  },
  "iam/grants": {
    srsScreenId: "UI-IAM-04",
    moduleCode: "IAM",
    title: "Role Assignments",
    subtitle: "Assign staff roles per outlet with optional effective dates for temporary shift coverage",
    endpoint: "/grants",
    columns: [
      { key: "role_code", label: "Role" },
      { key: "user_id", label: "Staff Member" },
      { key: "outlet_id", label: "Outlet" },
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
          { value: "ADM", label: "Administrator" },
          { value: "MENU", label: "Menu Manager" },
          { value: "WAIT", label: "Server" },
          { value: "CASH", label: "Cashier" },
          { value: "COOK", label: "Barista / Line Cook" },
          { value: "FIN", label: "Finance Officer" },
          { value: "CHEF", label: "Kitchen & Recipe Manager" },
          { value: "STOCK", label: "Inventory Controller" },
          { value: "BUY", label: "Purchasing Officer" },
          { value: "LEAD", label: "Shift Supervisor" },
          { value: "AUD", label: "Business Auditor" },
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
    subtitle: "Manage bilingual English and Khmer menu offerings, categories, preparation stations, and availability",
    endpoint: "/menu-items",
    columns: [
      { key: "photo", label: "Photo", isPhoto: true },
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
      { label: "Publish", pathSuffix: "publish", tone: "success", unlessSet: "active" },
      { label: "Retire", pathSuffix: "retire", tone: "danger" },
    ],
  },
  "mnu/variants": {
    srsScreenId: "UI-MNU-02",
    moduleCode: "MNU",
    title: "Sizes & Barcodes",
    subtitle: "Configure portion sizes, base prices, retail barcodes, and stock availability",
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
    subtitle: "Define customization groups such as milk choices, sweetness levels, and required selections",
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
    subtitle: "Configure add-ons, substitutions, price adjustments, and recipe ingredient changes",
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
    subtitle: "Manage channel-specific pricing schedules across dine-in, takeaway, and delivery",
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
    title: "Promotions",
    subtitle: "Schedule happy hours, bundle deals, and promotional discounts with clear validity dates",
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
    title: "Taxes & Service Charges",
    subtitle: "Configure service charges and inclusive or exclusive VAT rates",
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
    title: "Discounts & Comps",
    subtitle: "Review manual line discounts, complimentary items, and supervisor approvals",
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
      { label: "Approve", pathSuffix: "approve", tone: "success", needs: "approve", states: ["pending"] },
      { label: "Reject", pathSuffix: "reject", tone: "danger", requiresReason: true, needs: "approve", states: ["pending"] },
    ],
  },

  // M04 FLR
  "flr/areas": {
    srsScreenId: "UI-FLR-01",
    moduleCode: "FLR",
    title: "Dining Areas",
    subtitle: "Organize indoor rooms, terraces, and mezzanine zones within each outlet",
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
    title: "Dining Tables",
    subtitle: "Manage floor tables, seating capacities, and active guest occupancy",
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
    subtitle: "Track active seated parties, table transfers, and merged dining sessions",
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
    title: "Seat Assignments",
    subtitle: "Assign ordered dishes and drinks to individual seats at the table",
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
    subtitle: "Browse dine-in, takeaway, and delivery orders across the current outlet",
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
      { label: "Fire Stations", pathSuffix: "submit", tone: "primary", states: ["open", "submitted"] },
      { label: "Cancel", pathSuffix: "cancel", tone: "danger", requiresReason: true, states: ["open", "submitted"] },
    ],
  },
  "ord/order-lines": {
    srsScreenId: "UI-ORD-02",
    moduleCode: "ORD",
    title: "Order Items",
    subtitle: "Review ordered items, quantities, unit prices, and kitchen notes",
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
    title: "Item Modifiers",
    subtitle: "View customizations and add-ons selected on guest order items",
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
    title: "Order Handoffs",
    subtitle: "Track counter pickups and server delivery handoffs to guests",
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
    title: "Prep Stations",
    subtitle: "Configure espresso bar, hot kitchen, and pastry stations with backup ticket printers",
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
    subtitle: "Monitor dispatched preparation tickets and turnaround times by station",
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
      { label: "Acknowledge", pathSuffix: "acknowledge", tone: "outline", states: ["queued"] },
      { label: "Mark Ready", pathSuffix: "ready", tone: "success", states: ["acknowledged", "preparing"] },
    ],
  },
  "kds/ticket-items": {
    srsScreenId: "UI-KDS-03",
    moduleCode: "KDS",
    title: "Ticket Items",
    subtitle: "Track individual drink and dish preparation status across active station tickets",
    endpoint: "/ticket-items",
    columns: [
      { key: "attempt_key", label: "Attempt Key" },
      { key: "quantity", label: "Qty" },
      { key: "line_revision", label: "Line Rev" },
      { key: "is_remake", label: "Remake", isStatus: true },
      { key: "state_code", label: "State", isStatus: true },
    ],
    rowActions: [
      { label: "Start Prep", pathSuffix: "start", tone: "primary", states: ["queued"] },
      { label: "Finish Ready", pathSuffix: "finish", tone: "success", states: ["preparing"] },
      { label: "Cancel / Dispose", pathSuffix: "cancel", tone: "danger", requiresReason: true, states: ["queued", "preparing", "ready"] },
    ],
  },
  "kds/remakes": {
    srsScreenId: "UI-KDS-04",
    moduleCode: "KDS",
    title: "Remake Log",
    subtitle: "Review authorized item remakes, quality reasons, and replacement tickets",
    endpoint: "/remakes",
    columns: [
      { key: "reason", label: "Reason" },
      { key: "ticket_item_id", label: "Original Item" },
      { key: "replacement_id", label: "Replacement Item" },
      { key: "status", label: "Status", isStatus: true },
    ],
    createFields: [
      { key: "ticket_item_id", label: "Ticket Item", required: true, lookupEndpoint: "/ticket-items", lookupLabelKey: "attempt_key" },
      { key: "reason", label: "Remake Reason", required: true },
    ],
    rowActions: [{ label: "Authorize Remake", pathSuffix: "authorize", tone: "primary" }],
  },

  // M07 BIL
  "bil/checks": {
    srsScreenId: "UI-BIL-01",
    moduleCode: "BIL",
    title: "Guest Checks",
    subtitle: "View open, split, and settled guest bills with subtotals, discounts, and balances",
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
      { label: "Recalculate", pathSuffix: "calculate", tone: "secondary", states: ["open"] },
      { label: "Close Check", pathSuffix: "close", tone: "outline", states: ["open", "split"] },
    ],
  },
  "bil/check-lines": {
    srsScreenId: "UI-BIL-02",
    moduleCode: "BIL",
    title: "Check Line Items",
    subtitle: "Inspect itemized charges and allocated discounts across guest checks",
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
    subtitle: "Track split bills across guests and manage unpaid split reversals",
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
    title: "Receipts",
    subtitle: "Browse official numbered receipts and issue duplicate reprints",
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
    title: "Payments",
    subtitle: "View cash and electronic payments, tendered amounts, and change returned",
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
      {
        label: "Verify Reference",
        pathSuffix: "authorize",
        tone: "secondary",
        needs: "approve",
        states: ["pending", "uncertain"],
        prompts: [{ key: "provider_ref", label: "Bank or Provider Reference", required: true }],
      },
      { label: "Post", pathSuffix: "post", tone: "success", states: ["verified"] },
    ],
  },
  "pay/payment-events": {
    srsScreenId: "UI-PAY-02",
    moduleCode: "PAY",
    title: "KHQR Transactions",
    subtitle: "Verify incoming KHQR and payment provider confirmations",
    endpoint: "/payment-events",
    columns: [
      { key: "provider_ref", label: "Provider Ref" },
      { key: "event_key", label: "Event Key" },
      { key: "amount", label: "Amount", isMoney: true },
      { key: "currency", label: "Currency" },
      { key: "outcome", label: "Outcome", isStatus: true },
      { key: "resolution_code", label: "Resolution" },
    ],
    rowActions: [
      {
        label: "Reconcile",
        pathSuffix: "reconcile",
        tone: "secondary",
        needs: "approve",
        states: ["unmatched", "mismatch", "failed", "unapplied_funds"],
        prompts: [{ key: "resolution_code", label: "Resolution", required: true }],
      },
    ],
  },
  "pay/refunds": {
    srsScreenId: "UI-PAY-03",
    moduleCode: "PAY",
    title: "Refunds",
    subtitle: "Process and approve customer payment refunds against settled transactions",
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
      { key: "reason", label: "Refund Reason", required: true },
    ],
    rowActions: [
      { label: "Approve", pathSuffix: "approve", tone: "secondary", needs: "approve", states: ["requested"] },
      {
        label: "Submit & Confirm",
        pathSuffix: "submit",
        tone: "success",
        states: ["approved"],
        prompts: [{ key: "provider_ref", label: "Provider Refund Reference (not needed for cash)" }],
      },
      {
        label: "Confirm With Reference",
        pathSuffix: "reconcile",
        tone: "secondary",
        needs: "approve",
        states: ["submitted", "uncertain"],
        prompts: [{ key: "provider_ref", label: "Provider Refund Reference", required: true }],
      },
    ],
  },
  "pay/fx-rates": {
    srsScreenId: "UI-PAY-04",
    moduleCode: "PAY",
    title: "Exchange Rates",
    subtitle: "Manage authorized USD to KHR exchange rates and historical rate records",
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
    rowActions: [{ label: "Publish", pathSuffix: "publish", tone: "success", needs: "approve", unlessSet: "published" }],
  },

  // M09 REC
  "rec/recipes": {
    srsScreenId: "UI-REC-01",
    moduleCode: "REC",
    title: "Recipes",
    subtitle: "Maintain standard drink and kitchen recipes with version history and yield sizes",
    endpoint: "/recipes",
    columns: [
      { key: "name", label: "Recipe Name" },
      { key: "revision", label: "Revision" },
      { key: "servings", label: "Yield Servings" },
      { key: "yield_unit", label: "Yield Unit" },
      { key: "status", label: "Status", isStatus: true },
    ],
    createFields: [
      { key: "variant_id", label: "Menu Variant", lookupEndpoint: "/variants", lookupLabelKey: "label_en", lookupPrefixKey: "item_label" },
      { key: "name", label: "Recipe Name", required: true, defaultValue: "Large Iced Latte v2" },
      { key: "servings", label: "Servings", type: "number", defaultValue: "1" },
      { key: "yield_unit", label: "Yield Unit", defaultValue: "drink" },
    ],
    rowActions: [
      { label: "Publish (Retire Prior)", pathSuffix: "publish", tone: "success", defaultBody: { auto_retire_prior: true }, states: ["draft"] },
      { label: "Retire", pathSuffix: "retire", tone: "danger", states: ["published"] },
    ],
  },
  "rec/components": {
    srsScreenId: "UI-REC-02",
    moduleCode: "REC",
    title: "Recipe Ingredients",
    subtitle: "Define exact ingredient quantities, units, and preparation trim loss per recipe",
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
    title: "Batch Preparation",
    subtitle: "Record house syrups, sauces, and pre-prepped kitchen batches with unit costing",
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
    ],
    rowActions: [
      { label: "Post Batch", pathSuffix: "post", tone: "success", states: ["draft"] },
      { label: "Reverse", pathSuffix: "reverse", tone: "danger", requiresReason: true, states: ["posted"] },
    ],
  },
  "rec/usage-events": {
    srsScreenId: "UI-REC-04",
    moduleCode: "REC",
    title: "Ingredient Usage",
    subtitle: "Track automatic ingredient deductions from kitchen and bar preparation",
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
    title: "Ingredients",
    subtitle: "Manage raw ingredients, base units, purchase pack sizes, and minimum stock alerts",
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
    title: "Stock Batches",
    subtitle: "Track received ingredient batches, expiry dates, unit costs, and quality holds",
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
    rowActions: [{ label: "Quarantine Lot", pathSuffix: "quarantine", tone: "danger", requiresReason: true, states: ["eligible"] }],
  },
  "inv/movements": {
    srsScreenId: "UI-INV-03",
    moduleCode: "INV",
    title: "Stock Movements",
    subtitle: "Complete audit history of deliveries, recipe usage, transfers, waste, and adjustments",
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
    title: "Storage Locations",
    subtitle: "Manage dry stores, chillers, bar prep bins, and hold areas per outlet",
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
    subtitle: "Maintain approved food, beverage, and packaging vendors",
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
      { label: "Approve", pathSuffix: "approve", tone: "success", needs: "approve", unlessSet: "approved" },
      { label: "Suspend", pathSuffix: "suspend", tone: "danger", requiresReason: true },
    ],
  },
  "pur/purchase-orders": {
    srsScreenId: "UI-PUR-02",
    moduleCode: "PUR",
    title: "Purchase Orders",
    subtitle: "Create, approve, and track supplier orders and outstanding deliveries",
    endpoint: "/purchase-orders",
    columns: [
      { key: "doc_no", label: "PO Number" },
      { key: "currency", label: "Currency" },
      { key: "total_amount", label: "Total", isMoney: true },
      { key: "expected_at", label: "Expected At" },
      { key: "status", label: "Status", isStatus: true },
    ],
    rowActions: [
      { label: "Submit", pathSuffix: "submit", tone: "secondary", states: ["draft"] },
      { label: "Approve", pathSuffix: "approve", tone: "success", needs: "approve", states: ["submitted"] },
      { label: "Close", pathSuffix: "close", tone: "outline", states: ["approved", "received"] },
    ],
  },
  "pur/goods-receipts": {
    srsScreenId: "UI-PUR-03",
    moduleCode: "PUR",
    title: "Goods Receipts",
    subtitle: "Record supplier deliveries into stock and verify delivery note numbers",
    endpoint: "/goods-receipts",
    columns: [
      { key: "doc_no", label: "GRN Number" },
      { key: "supplier_ref", label: "Delivery Note" },
      { key: "supplier_name", label: "Supplier" },
      { key: "total", label: "Total", isMoney: true },
      { key: "status", label: "Status", isStatus: true },
    ],
    rowActions: [
      { label: "Post GRN", pathSuffix: "post", tone: "success", states: ["draft"] },
      { label: "Reverse", pathSuffix: "reverse", tone: "danger", requiresReason: true, states: ["posted"] },
    ],
  },
  "pur/transfers": {
    srsScreenId: "UI-PUR-04",
    moduleCode: "PUR",
    title: "Stock Transfers",
    subtitle: "Move stock between outlets or storage locations and confirm received quantities",
    endpoint: "/transfers",
    columns: [
      { key: "doc_no", label: "Transfer No" },
      { key: "from_id", label: "Origin Bin" },
      { key: "to_id", label: "Destination Bin" },
      { key: "status", label: "Status", isStatus: true },
    ],
    createFields: [
      { key: "from_id", label: "Origin", required: true, lookupEndpoint: "/locations", lookupLabelKey: "location_code" },
      { key: "to_id", label: "Destination", required: true, lookupEndpoint: "/locations", lookupLabelKey: "location_code" },
      { key: "ingredient_id", label: "Ingredient", required: true, lookupEndpoint: "/ingredients", lookupLabelKey: "name" },
      { key: "quantity", label: "Quantity in Base Units", type: "number", required: true },
    ],
    toBody: ({ ingredient_id, quantity, ...rest }) => ({ ...rest, lines: [{ ingredient_id, quantity }] }),
    rowActions: [
      { label: "Dispatch", pathSuffix: "dispatch", tone: "primary", states: ["draft"] },
      { label: "Receive Full", pathSuffix: "receive", tone: "success", states: ["dispatched"] },
      { label: "Dispute", pathSuffix: "dispute", tone: "danger", requiresReason: true, states: ["dispatched"] },
      { label: "Settle Dispute", pathSuffix: "receive", tone: "success", requiresReason: true, states: ["disputed"] },
    ],
  },

  // M12 CNT
  "cnt/waste": {
    srsScreenId: "UI-CNT-01",
    moduleCode: "CNT",
    title: "Waste & Spoilage",
    subtitle: "Record expired stock, spills, and kitchen discards with cost tracking",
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
    rowActions: [{ label: "Approve", pathSuffix: "approve", tone: "success", needs: "approve", unlessSet: "approved_by" }],
  },
  "cnt/counts": {
    srsScreenId: "UI-CNT-02",
    moduleCode: "CNT",
    title: "Stock Counts",
    subtitle: "Run physical inventory counts by storage area with blind count verification",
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
      { label: "Freeze Snapshot", pathSuffix: "freeze", tone: "secondary", states: ["planned"] },
      {
        label: "Close Count",
        pathSuffix: "close",
        tone: "outline",
        states: ["counted", "reviewed"],
        prompts: [{ key: "review_note", label: "Review Note (needed when a variance stays unposted)" }],
      },
    ],
  },
  "cnt/count-lines": {
    srsScreenId: "UI-CNT-03",
    moduleCode: "CNT",
    title: "Count Entries",
    subtitle: "Review counted quantities against expected system balances and variances",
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
      { key: "counted_qty", label: "Observed Quantity", type: "number", required: true },
    ],
  },
  "cnt/adjustments": {
    srsScreenId: "UI-CNT-04",
    moduleCode: "CNT",
    title: "Stock Adjustments",
    subtitle: "Approve and post inventory variance adjustments after physical counts",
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
      { label: "Approve", pathSuffix: "approve", tone: "secondary", needs: "approve", states: ["requested"] },
      { label: "Post Adjustment", pathSuffix: "post", tone: "success", states: ["approved"] },
    ],
  },

  // M13 CRM
  "crm/customers": {
    srsScreenId: "UI-CRM-01",
    moduleCode: "CRM",
    title: "Customers",
    subtitle: "Manage guest profiles, contact numbers, language preferences, and loyalty balances",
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
    title: "Loyalty Program",
    subtitle: "Configure point earning rates and minimum qualifying spend thresholds",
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
    rowActions: [{ label: "Publish", pathSuffix: "publish", tone: "success", needs: "approve", unlessSet: "published" }],
  },
  "crm/point-events": {
    srsScreenId: "UI-CRM-03",
    moduleCode: "CRM",
    title: "Points History",
    subtitle: "View earned points, reward redemptions, and refund adjustments",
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
    title: "Notification Preferences",
    subtitle: "Manage guest SMS and Telegram opt-in preferences for order updates and promotions",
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
    title: "Delivery Orders",
    subtitle: "Manage incoming food delivery platform orders and kitchen acceptance",
    endpoint: "/channel-orders",
    columns: [
      { key: "partner_code", label: "Partner" },
      { key: "external_ref", label: "External Ref" },
      { key: "promised_at", label: "Promised At" },
      { key: "review_notes", label: "Needs Attention" },
      { key: "status", label: "Status", isStatus: true },
    ],
    createFields: [
      { key: "partner_code", label: "Partner Name", required: true, defaultValue: "GrabFood" },
      { key: "external_ref", label: "External Reference", required: true },
      { key: "variant_id", label: "Menu Item", required: true, lookupEndpoint: "/variants", lookupLabelKey: "label_en", lookupPrefixKey: "item_label" },
      { key: "quantity", label: "Quantity", type: "number", required: true, defaultValue: "1" },
      { key: "options", label: "Option Codes (comma separated)" },
      { key: "total", label: "Partner Total ($)", type: "number", required: true },
    ],
    toBody: ({ variant_id, quantity, options, ...rest }) => ({
      ...rest,
      items: [
        {
          variant_id,
          quantity,
          options: String(options || "")
            .split(",")
            .map((code) => code.trim())
            .filter(Boolean),
        },
      ],
    }),
    rowActions: [
      { label: "Accept & Fire", pathSuffix: "accept", tone: "success", states: ["pending_review"] },
      { label: "Reject", pathSuffix: "reject", tone: "danger", requiresReason: true, states: ["pending_review", "review_required"] },
    ],
  },
  "dlv/pickup-queue": {
    srsScreenId: "UI-DLV-02",
    moduleCode: "DLV",
    title: "Pickup Queue",
    subtitle: "Manage counter pickup announcements and guest order collections",
    endpoint: "/pickup-queue",
    columns: [
      { key: "public_code", label: "Public Code" },
      { key: "counter_label", label: "Counter" },
      { key: "ready_at", label: "Ready At" },
      { key: "collected_at", label: "Collected At" },
      { key: "state", label: "State", isStatus: true },
    ],
    rowActions: [
      { label: "Announce Ready", pathSuffix: "announce", tone: "primary", states: ["preparing"] },
      { label: "Confirm Collected", pathSuffix: "collect", tone: "success", states: ["ready"] },
    ],
  },
  "dlv/dispatches": {
    srsScreenId: "UI-DLV-03",
    moduleCode: "DLV",
    title: "Courier Dispatches",
    subtitle: "Track driver handoffs and delivery completion confirmations",
    endpoint: "/dispatches",
    columns: [
      { key: "doc_no", label: "Dispatch No" },
      { key: "courier_ref", label: "Courier" },
      { key: "delivery_address", label: "Delivery Address" },
      { key: "proof_ref", label: "Proof Ref" },
      { key: "status", label: "Status", isStatus: true },
    ],
    createFields: [
      { key: "order_id", label: "Delivery Order", required: true, lookupEndpoint: "/orders", lookupLabelKey: "doc_no" },
      { key: "delivery_address", label: "Delivery Address", required: true },
      { key: "recipient_phone", label: "Recipient Phone" },
      { key: "courier_ref", label: "Courier" },
    ],
    rowActions: [
      { label: "Release to Courier", pathSuffix: "release", tone: "primary", states: ["ready"] },
      {
        label: "Confirm Delivered",
        pathSuffix: "complete",
        tone: "success",
        states: ["dispatched"],
        prompts: [{ key: "proof_ref", label: "Proof of Delivery Reference", required: true }],
      },
    ],
  },
  "dlv/partner-settlements": {
    srsScreenId: "UI-DLV-04",
    moduleCode: "DLV",
    title: "Partner Settlements",
    subtitle: "Reconcile delivery platform payouts, commission fees, and remittance variances",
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
      { key: "gross", label: "Gross Sales ($)", type: "number", required: true },
      { key: "fee", label: "Platform Fee ($)", type: "number", required: true },
      { key: "received", label: "Remitted Amount ($)", type: "number" },
    ],
    rowActions: [
      {
        label: "Reconcile",
        pathSuffix: "reconcile",
        tone: "secondary",
        states: ["pending", "open", "exception"],
        prompts: [{ key: "received", label: "Remitted Amount ($)", type: "number", required: true }],
      },
    ],
  },

  // M15 FIN
  "fin/shifts": {
    srsScreenId: "UI-FIN-01",
    moduleCode: "FIN",
    title: "Register Shifts",
    subtitle: "View active and closed cashier drawer sessions by terminal and currency",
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
    title: "Cash Movements",
    subtitle: "Track cash sales, float top-ups, petty cash payouts, and safe drops",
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
    title: "Shift Closings",
    subtitle: "Review end-of-shift cash counts, overages, shortages, and supervisor sign-offs",
    endpoint: "/closings",
    columns: [
      { key: "expected", label: "Expected", isMoney: true },
      { key: "counted", label: "Counted", isMoney: true },
      { key: "difference", label: "Difference", isMoney: true },
      { key: "disposition_note", label: "Disposition" },
      { key: "reviewed_by", label: "Reviewer" },
    ],
    rowActions: [
      {
        label: "Approve Variance Review",
        pathSuffix: "review",
        tone: "success",
        needs: "approve",
        unlessSet: "reviewed_by",
        prompts: [{ key: "disposition_note", label: "Review Note" }],
      },
    ],
  },
  "fin/journals": {
    srsScreenId: "UI-FIN-04",
    moduleCode: "FIN",
    title: "Journal Entries",
    subtitle: "Browse balanced double-entry accounting postings ready for financial export",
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
    title: "Report Snapshots",
    subtitle: "Access previously generated operational and financial report snapshots",
    endpoint: "/report-runs",
    createEndpoint: "/report-runs/run",
    columns: [
      { key: "report_code", label: "Report" },
      { key: "row_count", label: "Rows" },
      { key: "cutoff_at", label: "Generated At" },
    ],
    createFields: [
      { key: "report_code", label: "Report Template", required: true, defaultValue: "RPT-01" },
    ],
  },
  "rpt/audit-events": {
    srsScreenId: "UI-RPT-02",
    moduleCode: "RPT",
    title: "Audit Log",
    subtitle: "Review administrative changes, approvals, price updates, voids, and refunds",
    endpoint: "/audit-events",
    columns: [
      { key: "occurred_at", label: "Occurred At" },
      { key: "actor_ref", label: "Actor" },
      { key: "action_code", label: "Action", isStatus: true },
      { key: "source_ref", label: "Source Ref" },
      { key: "reviewed_by", label: "Reviewed By" },
    ],
    rowActions: [{ label: "Mark Reviewed", pathSuffix: "review", tone: "secondary", unlessSet: "reviewed_by" }],
  },
  "rpt/imports": {
    srsScreenId: "UI-RPT-03",
    moduleCode: "RPT",
    title: "Bulk Imports",
    subtitle: "Validate and import menu items, recipes, and opening stock balances",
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
      { label: "Validate", pathSuffix: "validate", tone: "secondary", states: ["staged"] },
      { label: "Commit Live", pathSuffix: "commit", tone: "success", states: ["validated"] },
    ],
  },
  "rpt/device-jobs": {
    srsScreenId: "UI-RPT-04",
    moduleCode: "RPT",
    title: "Print Queue",
    subtitle: "Monitor receipt and kitchen printer jobs and retry failed print dispatches",
    endpoint: "/device-jobs",
    columns: [
      { key: "job_type", label: "Job Type" },
      { key: "operation_key", label: "Operation Key" },
      { key: "attempt_count", label: "Attempts" },
      { key: "outcome", label: "Outcome", isStatus: true },
      { key: "acknowledged_at", label: "Acknowledged At" },
    ],
    rowActions: [
      { label: "Dispatch", pathSuffix: "dispatch", tone: "secondary", states: ["queued"] },
      { label: "Printed", pathSuffix: "dispatch", tone: "success", defaultBody: { outcome: "acknowledged" }, states: ["sent"] },
      { label: "Not Printed", pathSuffix: "dispatch", tone: "danger", defaultBody: { outcome: "failed" }, states: ["sent"] },
      { label: "Safe Retry", pathSuffix: "retry", tone: "primary", states: ["failed", "sent"] },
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

  // Action that waits for a reason or other details
  const [temporary, setTemporary] = useState<{ login_name: string; temporary_password: string } | null>(null);
  const [pendingAction, setPendingAction] = useState<{ rowId: string; act: ActionSpec } | null>(null);
  const [actionValues, setActionValues] = useState<Record<string, string>>({});
  const [actionError, setActionError] = useState("");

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
            label: [f.lookupPrefixKey ? it[f.lookupPrefixKey] : "", it[f.lookupLabelKey || "name"] || it.doc_no || it.code || it.id]
              .filter(Boolean)
              .join(" · "),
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
      if (f.type === "number") {
        if (raw !== undefined && raw !== "") body[f.key] = Number(raw);
      }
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
        body: JSON.stringify(config.toBody ? config.toBody(body) : body),
      });
      setCreateOpen(false);
      setBanner({ tone: "success", text: tr("Record created successfully.") });
      await loadList();
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Create failed" });
    }
  };

  const actionFields = (act: ActionSpec): FieldSpec[] => [
    ...(act.prompts || []),
    ...(act.requiresReason ? [{ key: "reason", label: "Reason", required: true } as FieldSpec] : []),
  ];

  const startRowAction = (rowId: string, act: ActionSpec) => {
    if (actionFields(act).length === 0 && !act.note) {
      void executeRowAction(rowId, act, {});
      return;
    }
    setActionValues({});
    setActionError("");
    setPendingAction({ rowId, act });
  };

  const executeRowAction = async (rowId: string, act: ActionSpec, values: Record<string, string>) => {
    if (!config) return;
    setBanner(null);
    const body: Record<string, unknown> = { ...(act.defaultBody || {}) };
    for (const f of actionFields(act)) {
      const raw = (values[f.key] || "").trim();
      if (raw) body[f.key] = f.type === "number" ? Number(raw) : raw;
    }
    try {
      const url = act.collectionAction
        ? `${config.endpoint}/${act.pathSuffix}`
        : `${config.endpoint}/${rowId}/${act.pathSuffix}`;
      const res = await apiFetch(url, {
        method: "POST",
        body: JSON.stringify(body),
      });
      setPendingAction(null);
      if (res?.data?.temporary_password) setTemporary(res.data);
      setBanner({ tone: "success", text: `${tr(act.label)}: ${tr("completed")}` });
      await loadList();
      if (inspected?.id === rowId) {
        await inspectRecord(rowId);
      }
    } catch (err: any) {
      const text = err?.message || tr("The action could not be completed.");
      if (actionFields(act).length > 0 || act.note) setActionError(text);
      else setBanner({ tone: "danger", text });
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
      <Section title="Page Not Found">
        <p className="khmer-safe text-sm text-muted-foreground">
          {tr("The requested management view could not be found.")}
        </p>
      </Section>
    );
  }

  // The picture takes room, so long names wrap in such a list and the buttons stay in view
  const hasPhotos = config.columns.some((c) => c.isPhoto);

  const canCreate = Boolean(config.createFields?.length) && (can(config.moduleCode, "create") || can(config.moduleCode, "execute"));

  const actionsFor = (row: any): ActionSpec[] =>
    (config.rowActions || []).filter(
      (act) =>
        can(config.moduleCode, act.needs || "execute") &&
        (!act.states || act.states.includes(recordState(row))) &&
        !(act.unlessSet && row[act.unlessSet])
    );

  const formatCellDisplay = (val: unknown): React.ReactNode => {
    if (val === null || val === undefined || val === "") return "—";
    if (typeof val === "string") {
      if (/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(val)) {
        return (
          <span data-tip={val} className="rounded-md bg-muted px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">
            #{val.slice(0, 8)}
          </span>
        );
      }
      if (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(val)) {
        const dt = new Date(val);
        if (!Number.isNaN(dt.getTime())) return dt.toLocaleString();
      }
      return CHANNEL_NAMES[val] ? tr(CHANNEL_NAMES[val]) : val;
    }
    if (typeof val === "object") return JSON.stringify(val);
    return String(val);
  };

  return (
    <div className="space-y-6">
      <PageHeader
        icon={Database}
        title={config.title}
        subtitle={config.subtitle}
        badge={
          activeOutlet ? (
            <Badge tone="primary" dot>
              {activeOutlet.code}
            </Badge>
          ) : undefined
        }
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
          className={`khmer-safe rounded-xl border px-4 py-3 text-sm font-medium ${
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
                    sortable={!col.isPhoto}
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
                      if (col.isPhoto) {
                        return (
                          <td key={col.key} className="py-2 pl-4 pr-0">
                            <MenuPhoto item={row} onChanged={loadList} />
                          </td>
                        );
                      }
                      if (col.isStatus) {
                        const statusText =
                          typeof raw === "boolean" ? (/active|enabled/.test(col.key) ? (raw ? "Active" : "Inactive") : raw ? "Yes" : "No") : String(raw ?? "—");
                        return (
                          <td key={col.key} className="px-4 py-3">
                            <Badge tone={statusToTone(statusText)} dot={typeof raw !== "boolean" || /active|enabled/.test(col.key)}>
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
                      return (
                        <td key={col.key} className={`khmer-safe max-w-[220px] px-4 py-3 text-xs font-medium ${hasPhotos ? "" : "truncate"}`}>
                          {formatCellDisplay(raw)}
                        </td>
                      );
                    })}
                    <td className="px-4 py-2.5 text-right">
                      <div className="inline-flex flex-wrap items-center justify-end gap-1.5">
                        <Button variant="ghost" size="xs" onClick={() => inspectRecord(row.id)}>
                          <Eye className="h-3.5 w-3.5" />
                          {tr("Inspect")}
                        </Button>
                        {actionsFor(row).map((act) => (
                          <Button
                            key={act.label}
                            variant={act.tone || "outline"}
                            size="xs"
                            onClick={() => startRowAction(row.id, act)}
                          >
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
        title={`${tr("New")} · ${tr(config.title)}`}
        subtitle="Complete the fields below to save a new record"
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
                  type={f.type === "number" || f.type === "password" ? f.type : "text"}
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

      <Modal open={Boolean(temporary)} onClose={() => setTemporary(null)} title="Temporary Password" maxWidth="max-w-md">
        {temporary ? (
          <div className="space-y-3">
            <p className="khmer-safe text-sm text-muted-foreground">
              {tr("Give this to the person yourself. It is shown only once and works until they choose their own password.")}
            </p>
            <div className="rounded-lg border border-border bg-muted/40 p-4 text-center">
              <p className="text-sm font-semibold text-foreground">{temporary.login_name}</p>
              <p className="mt-1 select-all font-mono text-xl font-bold tracking-wide text-foreground">{temporary.temporary_password}</p>
            </div>
            <div className="flex justify-end">
              <Button onClick={() => setTemporary(null)}>{tr("Done")}</Button>
            </div>
          </div>
        ) : null}
      </Modal>

      {/* Reason or details for an action */}
      <Modal
        open={Boolean(pendingAction)}
        onClose={() => setPendingAction(null)}
        title={pendingAction?.act.label || ""}
        subtitle={pendingAction?.act.note ? undefined : "What you enter here is kept in the activity history"}
      >
        {pendingAction ? (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void executeRowAction(pendingAction.rowId, pendingAction.act, actionValues);
            }}
            className="space-y-4"
          >
            {actionError ? (
              <div className="khmer-safe rounded-lg border border-danger/25 bg-danger-soft px-3 py-2 text-xs text-danger">{actionError}</div>
            ) : null}
            {pendingAction.act.note ? <p className="khmer-safe text-sm text-muted-foreground">{tr(pendingAction.act.note)}</p> : null}
            {actionFields(pendingAction.act).map((f) => (
              <div key={f.key}>
                <FieldLabel required={f.required}>{f.label}</FieldLabel>
                <Input
                  type={f.type === "number" ? "number" : "text"}
                  step={f.type === "number" ? "any" : undefined}
                  value={actionValues[f.key] || ""}
                  onChange={(e) => setActionValues({ ...actionValues, [f.key]: e.target.value })}
                  required={f.required}
                />
              </div>
            ))}
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="outline" onClick={() => setPendingAction(null)}>
                {tr("Cancel")}
              </Button>
              <Button type="submit" variant={pendingAction.act.tone || "primary"}>
                {tr(pendingAction.act.label)}
              </Button>
            </div>
          </form>
        ) : null}
      </Modal>

      {/* Record Detail & Audit History Modal */}
      <Modal
        open={Boolean(inspected)}
        onClose={() => setInspected(null)}
        title="Record Details & Activity History"
        maxWidth="max-w-2xl"
      >
        {inspected ? (
          <div className="space-y-5">
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
              {Object.entries(inspected)
                .filter(
                  ([k, v]) =>
                    !["tenant_id", "row_version", "created_by", "updated_by", "password_hash", "totp_secret", "photo"].includes(k) &&
                    v !== null &&
                    v !== undefined &&
                    v !== ""
                )
                .map(([k, v]) => {
                  const humanKey = k
                    .replace(/_/g, " ")
                    .replace(/\b\w/g, (ch) => ch.toUpperCase());
                  const isBool = typeof v === "boolean";
                  const isStatusField = ["status", "state", "state_code", "outcome"].includes(k);
                  return (
                    <div key={k} className="rounded-lg border border-border bg-muted/25 px-3.5 py-2.5">
                      <p className="text-[11px] font-semibold uppercase tracking-wide text-muted-foreground">
                        {humanKey}
                      </p>
                      <div className="khmer-safe mt-1 break-words text-xs font-semibold text-foreground">
                        {isBool ? (
                          <Badge tone={v ? "success" : "neutral"}>{v ? "Yes" : "No"}</Badge>
                        ) : isStatusField && typeof v === "string" ? (
                          <Badge tone={statusToTone(v)} dot>
                            {trStatus(v)}
                          </Badge>
                        ) : typeof v === "object" ? (
                          <span className="font-mono text-[11px] text-muted-foreground">
                            {Array.isArray(v) ? `${v.length} item(s)` : Object.entries(v as Record<string, unknown>).map(([sk, sv]) => `${sk}: ${String(sv)}`).join(" · ") || "—"}
                          </span>
                        ) : (
                          formatCellDisplay(v)
                        )}
                      </div>
                    </div>
                  );
                })}
            </div>

            <div>
              <h4 className="khmer-safe mb-2 flex items-center gap-1.5 text-xs font-bold uppercase text-muted-foreground">
                <History className="h-3.5 w-3.5" />
                {tr("Activity History")} ({historyEvents.length})
              </h4>
              {historyEvents.length === 0 ? (
                <p className="khmer-safe text-xs text-muted-foreground">
                  {tr("No activity history recorded for this item yet.")}
                </p>
              ) : (
                <div className="max-h-48 space-y-1.5 overflow-y-auto">
                  {historyEvents.map((ev) => (
                    <div key={ev.id} className="rounded-lg border border-border p-2.5 text-xs">
                      <div className="flex items-center justify-between">
                        <Badge tone="primary">{String(ev.action_code || "").replace(/_/g, " ")}</Badge>
                        <span className="tabular-nums text-muted-foreground">
                          {new Date(ev.occurred_at).toLocaleString()}
                        </span>
                      </div>
                      <p className="mt-1 text-[11px] text-muted-foreground">
                        {tr("Staff Member")}: <span className="font-mono font-semibold text-foreground">{ev.actor_ref}</span>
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
