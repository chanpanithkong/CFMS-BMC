"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Bell,
  Building2,
  CalendarDays,
  Check,
  ChefHat,
  ChevronDown,
  ChevronRight,
  Coffee,
  CreditCard,
  FileBarChart2,
  FlaskConical,
  LayoutDashboard,
  Lock,
  LogOut,
  Maximize2,
  Menu,
  Moon,
  Package,
  PanelLeft,
  Plus,
  Receipt,
  Scale,
  Search,
  Settings,
  ShieldCheck,
  ShoppingBag,
  ShoppingCart,
  Sun,
  Truck,
  UserCircle2,
  Users,
  UtensilsCrossed,
  Wallet,
} from "lucide-react";
import { ACCENTS, AccentColor, FontScale, useAuth } from "@/components/auth-provider";
import { LanguageMenu } from "@/components/language-menu";
import { Badge, Button, Input, Modal, useDismissPopover } from "@/components/ui";
import { apiFetch, formatKHR } from "@/lib/api";

/** The rounded controls of the header. */
const CONTROL = "h-10 rounded-full border border-border bg-card shadow-[0_1px_2px_0_rgb(0_0_0/0.04)]";
const POPOVER = "absolute right-0 z-50 mt-2 overflow-hidden rounded-xl border border-border bg-popover text-popover-foreground shadow-xl";
const SEGMENT = "khmer-safe flex min-h-6 items-center gap-1 rounded-md px-2 text-xs font-medium";
const segment = (on: boolean) => `${SEGMENT} ${on ? "bg-card text-foreground shadow-sm ring-1 ring-border" : "text-muted-foreground"}`;

interface NavItem {
  label: string;
  href: string;
  module?: string;
}

interface NavGroup {
  title: string;
  icon: React.ComponentType<{ className?: string }>;
  module?: string;
  items: NavItem[];
}

const PRIMARY_WORKSPACES: { label: string; href: string; icon: React.ComponentType<{ className?: string }>; module?: string; action?: string }[] = [
  { label: "Dashboard", href: "/", icon: LayoutDashboard },
  { label: "Point of Sale", href: "/ord/workspace", icon: ShoppingCart, module: "ORD", action: "create" },
  { label: "Kitchen & Bar Display", href: "/kds/workspace", icon: ChefHat, module: "KDS" },
  { label: "Billing & Split", href: "/bil/workspace", icon: Receipt, module: "BIL" },
  { label: "Register & Shifts", href: "/fin/workspace", icon: Wallet, module: "FIN" },
  { label: "Stock & Purchasing", href: "/inv/workspace", icon: Package, module: "INV" },
  { label: "Pickup Display", href: "/pickup-board", icon: ShoppingBag },
  { label: "Reports & Accounting", href: "/reports", icon: FileBarChart2, module: "RPT" },
  { label: "Settings & Access", href: "/settings", icon: Settings, module: "IAM" },
];

const MODULE_GROUPS: NavGroup[] = [
  {
    title: "Outlets & Staff",
    icon: Building2,
    module: "IAM",
    items: [
      { label: "Outlets", href: "/iam/outlets", module: "IAM" },
      { label: "POS Terminals", href: "/iam/terminals", module: "IAM" },
      { label: "Staff Accounts", href: "/iam/users", module: "IAM" },
      { label: "Role Assignments", href: "/iam/grants", module: "IAM" },
    ],
  },
  {
    title: "Menu & Modifiers",
    icon: Coffee,
    module: "MNU",
    items: [
      { label: "Menu Items", href: "/mnu/menu-items", module: "MNU" },
      { label: "Sizes & Barcodes", href: "/mnu/variants", module: "MNU" },
      { label: "Modifier Groups", href: "/mnu/modifier-groups", module: "MNU" },
      { label: "Modifier Options", href: "/mnu/options", module: "MNU" },
    ],
  },
  {
    title: "Pricing & Promotions",
    icon: CreditCard,
    module: "PRC",
    items: [
      { label: "Price Books", href: "/prc/price-books", module: "PRC" },
      { label: "Promotions", href: "/prc/offers", module: "PRC" },
      { label: "Taxes & Service Charges", href: "/prc/charges", module: "PRC" },
      { label: "Discounts & Comps", href: "/prc/overrides", module: "PRC" },
    ],
  },
  {
    title: "Floor & Tables",
    icon: UtensilsCrossed,
    module: "FLR",
    items: [
      { label: "Dining Areas", href: "/flr/areas", module: "FLR" },
      { label: "Dining Tables", href: "/flr/dining-tables", module: "FLR" },
      { label: "Table Sessions", href: "/flr/table-sessions", module: "FLR" },
      { label: "Seat Assignments", href: "/flr/seat-allocations", module: "FLR" },
    ],
  },
  {
    title: "Orders & Service",
    icon: ShoppingCart,
    module: "ORD",
    items: [
      { label: "Orders", href: "/ord/orders", module: "ORD" },
      { label: "Order Items", href: "/ord/order-lines", module: "ORD" },
      { label: "Item Modifiers", href: "/ord/line-options", module: "ORD" },
      { label: "Order Handoffs", href: "/ord/handoffs", module: "ORD" },
    ],
  },
  {
    title: "Kitchen & Bar",
    icon: ChefHat,
    module: "KDS",
    items: [
      { label: "Prep Stations", href: "/kds/stations", module: "KDS" },
      { label: "Station Tickets", href: "/kds/tickets", module: "KDS" },
      { label: "Ticket Items", href: "/kds/ticket-items", module: "KDS" },
      { label: "Remake Log", href: "/kds/remakes", module: "KDS" },
    ],
  },
  {
    title: "Billing & Receipts",
    icon: Receipt,
    module: "BIL",
    items: [
      { label: "Guest Checks", href: "/bil/checks", module: "BIL" },
      { label: "Check Line Items", href: "/bil/check-lines", module: "BIL" },
      { label: "Bill Splits", href: "/bil/splits", module: "BIL" },
      { label: "Receipts", href: "/bil/receipts", module: "BIL" },
    ],
  },
  {
    title: "Payments & Currency",
    icon: Wallet,
    module: "PAY",
    items: [
      { label: "Payments", href: "/pay/tenders", module: "PAY" },
      { label: "KHQR Transactions", href: "/pay/payment-events", module: "PAY" },
      { label: "Refunds", href: "/pay/refunds", module: "PAY" },
      { label: "Exchange Rates", href: "/pay/fx-rates", module: "PAY" },
    ],
  },
  {
    title: "Recipes & Prep",
    icon: FlaskConical,
    module: "REC",
    items: [
      { label: "Recipes", href: "/rec/recipes", module: "REC" },
      { label: "Recipe Ingredients", href: "/rec/components", module: "REC" },
      { label: "Batch Preparation", href: "/rec/prep-batches", module: "REC" },
      { label: "Ingredient Usage", href: "/rec/usage-events", module: "REC" },
    ],
  },
  {
    title: "Inventory & Stock",
    icon: Package,
    module: "INV",
    items: [
      { label: "Ingredients", href: "/inv/ingredients", module: "INV" },
      { label: "Stock Batches", href: "/inv/lots", module: "INV" },
      { label: "Stock Movements", href: "/inv/movements", module: "INV" },
      { label: "Storage Locations", href: "/inv/locations", module: "INV" },
    ],
  },
  {
    title: "Purchasing & Transfers",
    icon: ShoppingBag,
    module: "PUR",
    items: [
      { label: "Suppliers", href: "/pur/suppliers", module: "PUR" },
      { label: "Purchase Orders", href: "/pur/purchase-orders", module: "PUR" },
      { label: "Goods Receipts", href: "/pur/goods-receipts", module: "PUR" },
      { label: "Stock Transfers", href: "/pur/transfers", module: "PUR" },
    ],
  },
  {
    title: "Waste & Stock Counts",
    icon: Scale,
    module: "CNT",
    items: [
      { label: "Waste & Spoilage", href: "/cnt/waste", module: "CNT" },
      { label: "Stock Counts", href: "/cnt/counts", module: "CNT" },
      { label: "Count Entries", href: "/cnt/count-lines", module: "CNT" },
      { label: "Stock Adjustments", href: "/cnt/adjustments", module: "CNT" },
    ],
  },
  {
    title: "Customers & Loyalty",
    icon: Users,
    module: "CRM",
    items: [
      { label: "Customers", href: "/crm/customers", module: "CRM" },
      { label: "Loyalty Program", href: "/crm/loyalty-rules", module: "CRM" },
      { label: "Points History", href: "/crm/point-events", module: "CRM" },
      { label: "Notification Preferences", href: "/crm/consents", module: "CRM" },
    ],
  },
  {
    title: "Pickup & Delivery",
    icon: Truck,
    module: "DLV",
    items: [
      { label: "Delivery Orders", href: "/dlv/channel-orders", module: "DLV" },
      { label: "Pickup Queue", href: "/dlv/pickup-queue", module: "DLV" },
      { label: "Courier Dispatches", href: "/dlv/dispatches", module: "DLV" },
      { label: "Partner Settlements", href: "/dlv/partner-settlements", module: "DLV" },
    ],
  },
  {
    title: "Cashier & Accounting",
    icon: Wallet,
    module: "FIN",
    items: [
      { label: "Register Shifts", href: "/fin/shifts", module: "FIN" },
      { label: "Cash Movements", href: "/fin/cash-entries", module: "FIN" },
      { label: "Shift Closings", href: "/fin/closings", module: "FIN" },
      { label: "Journal Entries", href: "/fin/journals", module: "FIN" },
    ],
  },
  {
    title: "Reports & Audit",
    icon: ShieldCheck,
    module: "RPT",
    items: [
      { label: "Report Snapshots", href: "/rpt/report-runs", module: "RPT" },
      { label: "Audit Log", href: "/rpt/audit-events", module: "RPT" },
      { label: "Bulk Imports", href: "/rpt/imports", module: "RPT" },
      { label: "Print Queue", href: "/rpt/device-jobs", module: "RPT" },
    ],
  },
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname() || "/";
  const router = useRouter();
  const {
    user,
    roles,
    outlets,
    activeOutlet,
    tenant,
    locale,
    theme,
    accent,
    fontScale,
    idleLocked,
    setTheme,
    setAccent,
    setFontScale,
    setActiveOutlet,
    unlockIdle,
    can,
    tr,
    logout,
  } = useAuth();

  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [expandedGroups, setExpandedGroups] = useState<Record<string, boolean>>({
    "Menu & Modifiers": true,
    "Floor & Tables": true,
    "Orders & Service": true,
  });

  const [collapsed, setCollapsed] = useState(false);
  useEffect(() => setCollapsed(window.localStorage.getItem("cfms_sidebar") === "collapsed"), []);
  const changeCollapsed = (next: boolean) => {
    setCollapsed(next);
    window.localStorage.setItem("cfms_sidebar", next ? "collapsed" : "open");
  };

  // The trading day turns at the outlet's cutoff, not at midnight.
  const [tradingDay, setTradingDay] = useState("");
  useEffect(() => {
    const [h, m] = (activeOutlet?.trading_cutoff || "04:00").split(":").map(Number);
    const show = () =>
      setTradingDay(new Date(Date.now() - (h * 60 + (m || 0)) * 60_000).toLocaleDateString("en-CA", { timeZone: "Asia/Phnom_Penh" }));
    show();
    const timer = setInterval(show, 60_000);
    return () => clearInterval(timer);
  }, [activeOutlet?.trading_cutoff]);

  // Header Popovers
  const [quickOpen, setQuickOpen] = useState(false);
  const [branchOpen, setBranchOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [userMenuOpen, setUserMenuOpen] = useState(false);
  const [paletteOpen, setPaletteOpen] = useState(false);

  const quickRef = useRef<HTMLDivElement | null>(null);
  const branchRef = useRef<HTMLDivElement | null>(null);
  const notifRef = useRef<HTMLDivElement | null>(null);
  const userMenuRef = useRef<HTMLDivElement | null>(null);

  useDismissPopover(quickOpen, () => setQuickOpen(false), [quickRef]);
  useDismissPopover(branchOpen, () => setBranchOpen(false), [branchRef]);
  useDismissPopover(notifOpen, () => setNotifOpen(false), [notifRef]);
  useDismissPopover(userMenuOpen, () => setUserMenuOpen(false), [userMenuRef]);

  // Notifications
  const [notifications, setNotifications] = useState<any[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);

  // Command Palette
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<any[]>([]);

  // Idle Unlock
  const [unlockPw, setUnlockPw] = useState("");
  const [unlockErr, setUnlockErr] = useState("");

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setPaletteOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (!user) return;
    apiFetch("/notifications")
      .then((res) => {
        setNotifications(res?.data?.items || []);
        setUnreadCount(res?.data?.unread_count || 0);
      })
      .catch(() => {});
  }, [user, pathname, activeOutlet?.id]);

  useEffect(() => {
    if (!paletteOpen || !searchQuery.trim()) {
      setSearchResults([]);
      return;
    }
    const timer = setTimeout(() => {
      apiFetch(`/search?q=${encodeURIComponent(searchQuery.trim())}`)
        .then((res) => setSearchResults(res?.data || []))
        .catch(() => {});
    }, 160);
    return () => clearTimeout(timer);
  }, [paletteOpen, searchQuery]);

  // Render bare page on /login or standalone /pickup-board when unauthenticated
  if (pathname === "/login" || (pathname === "/pickup-board" && !user)) {
    return <>{children}</>;
  }

  const fxRate = Number(tenant?.usd_to_khr_rate || 4000);

  const visibleWorkspaces = PRIMARY_WORKSPACES.filter((w) => !w.module || can(w.module, w.action || "view"));
  const visibleGroups = MODULE_GROUPS.filter((g) => !g.module || can(g.module, "view"));

  const markAllRead = async () => {
    await apiFetch("/notifications/read-all", { method: "POST" });
    setNotifications((prev) => prev.map((n) => ({ ...n, is_read: true })));
    setUnreadCount(0);
  };

  const toggleFullscreen = () => {
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen().catch(() => {});
    } else {
      document.exitFullscreen().catch(() => {});
    }
  };

  const workspace = PRIMARY_WORKSPACES.find((w) => w.href === pathname);
  const area = MODULE_GROUPS.find((g) => g.items.some((i) => pathname === i.href || pathname.startsWith(`${i.href}/`)));
  const areaItem = area?.items.find((i) => pathname === i.href || pathname.startsWith(`${i.href}/`));
  const here = { section: area?.title || "Workspaces", label: areaItem?.label || workspace?.label || "My Account" };
  const mini = collapsed && !sidebarOpen;

  const itemClass = (active: boolean) =>
    `khmer-safe group relative flex min-h-10 items-center gap-3 rounded-lg text-[0.9rem] transition-colors ${mini ? "justify-center px-0" : "px-3"} ${
      active
        ? "bg-card font-medium text-foreground shadow-[0_1px_2px_0_rgb(0_0_0/0.06)] ring-1 ring-sidebar-border"
        : "hover:bg-sidebar-accent hover:text-sidebar-accent-foreground"
    }`;
  const iconClass = (active: boolean) =>
    `size-[18px] shrink-0 ${active ? "text-primary" : "text-muted-foreground group-hover:text-sidebar-accent-foreground"}`;

  return (
    <div className="flex min-h-screen bg-sidebar text-foreground">
      {/* Mobile Sidebar Backdrop */}
      {sidebarOpen ? (
        <div onClick={() => setSidebarOpen(false)} className="fixed inset-0 z-40 bg-black/50 backdrop-blur-sm lg:hidden" />
      ) : null}

      {/* Sidebar */}
      <aside
        data-tip-side={mini ? "right" : undefined}
        className={`fixed inset-y-0 left-0 z-50 flex h-screen shrink-0 flex-col bg-sidebar text-sidebar-foreground transition-[width,transform] duration-200 lg:sticky lg:top-0 lg:z-20 lg:translate-x-0 ${
          mini ? "w-16" : "w-[17rem]"
        } ${sidebarOpen ? "translate-x-0 border-r border-sidebar-border shadow-2xl" : "-translate-x-full"}`}
      >
        {/* Brand Header */}
        <div className={`flex h-16 shrink-0 items-center ${mini ? "justify-center" : "px-4"}`}>
          <Link href="/" aria-label={tr("Dashboard")} className="flex min-w-0 items-center gap-3 rounded-lg">
            <span className="relative grid size-9 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-primary to-primary/75 text-primary-foreground shadow-sm ring-1 ring-primary/20">
              <Coffee className="size-[18px]" />
              <span className="absolute -bottom-0.5 -right-0.5 size-2.5 rounded-full border-2 border-sidebar bg-gold" aria-hidden />
            </span>
            {!mini ? (
              <span className="min-w-0">
                <span className="khmer-safe block truncate text-[15px] font-semibold !leading-snug tracking-tight text-foreground">
                  {locale === "km" && tenant?.name_km ? tenant.name_km : tenant?.name || "ICT BMC Café & Bistro"}
                </span>
                <span className="khmer-safe block truncate text-[11px] !leading-snug text-muted-foreground">{tr("Café & Restaurant Suite")}</span>
              </span>
            ) : null}
          </Link>
        </div>

        {/* Navigation Scroll Area */}
        <nav aria-label={tr("Main menu")} className="scrollbar-thin flex-1 overflow-y-auto px-2 pb-3 pt-1">
          {!mini ? (
            <p className="khmer-safe px-2.5 py-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              {tr("Operations & Workspaces")}
            </p>
          ) : null}
          <ul className="space-y-1">
            {visibleWorkspaces.map((item) => {
              const Icon = item.icon;
              const active = pathname === item.href;
              return (
                <li key={item.href}>
                  <Link
                    href={item.href}
                    onClick={() => setSidebarOpen(false)}
                    aria-current={active ? "page" : undefined}
                    aria-label={mini ? tr(item.label) : undefined}
                    className={itemClass(active)}
                  >
                    <Icon className={iconClass(active)} />
                    {!mini ? <span className="flex-1 truncate">{tr(item.label)}</span> : null}
                  </Link>
                </li>
              );
            })}
          </ul>

          {mini ? (
            <div className="mx-2 my-3 h-px bg-sidebar-border" />
          ) : (
            <p className="khmer-safe mt-4 px-2.5 py-1.5 text-xs font-semibold uppercase tracking-wider text-muted-foreground">
              {tr("Back Office & Management")}
            </p>
          )}
          <ul className="space-y-1">
            {visibleGroups.map((group) => {
              const Icon = group.icon;
              const hasActiveChild = area?.title === group.title;
              const isOpen = !mini && (expandedGroups[group.title] ?? hasActiveChild);
              return (
                <li key={group.title}>
                  <button
                    type="button"
                    aria-expanded={isOpen}
                    aria-label={mini ? tr(group.title) : undefined}
                    onClick={() => {
                      if (mini) changeCollapsed(false);
                      setExpandedGroups((prev) => ({ ...prev, [group.title]: mini || !isOpen }));
                    }}
                    className={`w-full text-left ${itemClass(mini && hasActiveChild)}`}
                  >
                    <Icon className={iconClass(hasActiveChild)} />
                    {!mini ? (
                      <>
                        <span className={`flex-1 truncate ${hasActiveChild ? "font-medium text-foreground" : ""}`}>{tr(group.title)}</span>
                        <ChevronRight className={`size-3.5 shrink-0 text-muted-foreground transition-transform ${isOpen ? "rotate-90" : ""}`} />
                      </>
                    ) : null}
                  </button>
                  {isOpen ? (
                    <ul className="ml-[21px] mt-1 space-y-0.5 border-l border-sidebar-border pl-3">
                      {group.items.map((sub) => {
                        const active = areaItem?.href === sub.href;
                        return (
                          <li key={sub.href}>
                            <Link
                              href={sub.href}
                              onClick={() => setSidebarOpen(false)}
                              aria-current={active ? "page" : undefined}
                              className={`khmer-safe block truncate rounded-lg px-2.5 py-1.5 text-[13px] transition-colors ${
                                active
                                  ? "bg-card font-medium text-foreground shadow-[0_1px_2px_0_rgb(0_0_0/0.06)] ring-1 ring-sidebar-border"
                                  : "text-sidebar-foreground/85 hover:bg-sidebar-accent hover:text-sidebar-accent-foreground"
                              }`}
                            >
                              {tr(sub.label)}
                            </Link>
                          </li>
                        );
                      })}
                    </ul>
                  ) : null}
                </li>
              );
            })}
          </ul>
        </nav>

        {/* Who is working, and where */}
        {!mini && user ? (
          <div className="p-2 pt-1">
            <div className="rounded-xl border border-sidebar-border bg-background/70 px-3 py-2.5 shadow-[0_1px_2px_0_rgb(0_0_0/0.04)]">
              <div className="flex min-w-0 items-center gap-2">
                <span className="khmer-safe min-w-0 truncate text-sm font-semibold text-foreground">{user.full_name}</span>
                <span className="ml-auto shrink-0 rounded-md bg-sidebar-accent px-1.5 py-0.5 text-[10px] font-medium text-sidebar-accent-foreground">{roles[0]}</span>
              </div>
              <div className="mt-2 flex items-baseline gap-2 border-t border-sidebar-border pt-2 text-xs">
                <span className="khmer-safe min-w-0 flex-1 truncate">
                  {locale === "km" && activeOutlet?.name_km ? activeOutlet.name_km : activeOutlet?.name}
                </span>
                <span className="khmer-safe shrink-0 text-[10.5px] text-muted-foreground">
                  {tr("Cutoff")} {activeOutlet?.trading_cutoff}
                </span>
              </div>
            </div>
          </div>
        ) : null}
      </aside>

      {/* Framed page */}
      <div className="flex min-w-0 flex-1 flex-col lg:py-2 lg:pr-2">
        <div className="flex min-h-screen flex-1 flex-col bg-background shadow-[0_1px_3px_0_rgb(0_0_0/0.05)] lg:min-h-[calc(100vh-1rem)] lg:rounded-xl lg:border lg:border-border">
        <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center gap-2 border-b border-border bg-background/90 px-3 backdrop-blur lg:rounded-t-xl lg:px-5">
          <div className="flex min-w-0 flex-1 items-center gap-2">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              aria-label={tr("Open menu")}
              className="grid size-9 shrink-0 place-items-center rounded-md text-muted-foreground hover:bg-accent hover:text-foreground lg:hidden"
            >
              <Menu className="size-4" />
            </button>
            <button
              type="button"
              onClick={() => changeCollapsed(!collapsed)}
              aria-label={tr(collapsed ? "Expand menu" : "Collapse menu")}
              className="hidden size-8 shrink-0 place-items-center rounded-md text-muted-foreground hover:bg-accent hover:text-foreground lg:grid"
            >
              <PanelLeft className="size-4" />
            </button>
            <div className="mx-0.5 hidden h-4 w-px bg-border lg:block" />
            <div className="khmer-safe hidden min-w-0 max-w-72 shrink-0 items-center gap-1.5 text-sm xl:flex">
              <span className="hidden whitespace-nowrap text-muted-foreground 2xl:inline">{tr(here.section)}</span>
              <ChevronRight className="hidden size-3.5 shrink-0 text-muted-foreground 2xl:block" />
              <span className="truncate font-medium">{tr(here.label)}</span>
            </div>

            {/* Ctrl+K Search Trigger */}
            <button
              type="button"
              onClick={() => setPaletteOpen(true)}
              aria-label={tr("Search orders, receipts, menu, SKU...")}
              className={`${CONTROL} khmer-safe flex min-w-0 max-w-md items-center gap-2.5 px-3 text-left text-xs text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground sm:flex-1 xl:mx-auto xl:px-3.5`}
            >
              <Search className="h-3.5 w-3.5 shrink-0" />
              <span className="hidden flex-1 truncate sm:inline">{tr("Search orders, receipts, menu, SKU...")}</span>
              <kbd className="hidden shrink-0 whitespace-nowrap rounded-md border border-border bg-muted/60 px-1.5 py-0.5 font-mono text-[10px] font-medium md:inline">
                Ctrl+K
              </kbd>
            </button>
          </div>

          <div className="flex shrink-0 items-center gap-1.5 whitespace-nowrap sm:gap-2">
            {/* Quick Create Popover */}
            <div ref={quickRef} className="relative">
              <button
                type="button"
                onClick={() => setQuickOpen((v) => !v)}
                aria-expanded={quickOpen}
                aria-label={tr("Quick Action")}
                className="khmer-safe inline-flex h-10 items-center gap-1.5 rounded-full bg-primary px-3.5 text-xs font-semibold text-primary-foreground shadow-[0_1px_2px_0_rgb(0_0_0/0.08)] transition-all hover:bg-primary/90 active:scale-[0.98]"
              >
                <Plus className="size-3.5" />
                <span className="hidden xl:inline">{tr("Quick Action")}</span>
                <ChevronDown className={`hidden size-3 transition-transform xl:inline ${quickOpen ? "rotate-180" : ""}`} />
              </button>
              {quickOpen ? (
                <div className={`${POPOVER} w-64 p-1.5`}>
                  {[
                    { label: "New Counter Order (POS)", href: "/ord/workspace", mod: "ORD", action: "create" },
                    { label: "Seat Dining Table", href: "/flr/dining-tables", mod: "FLR", action: "execute" },
                    { label: "Open Bar & Kitchen KDS", href: "/kds/workspace", mod: "KDS", action: "view" },
                    { label: "Create Menu Item", href: "/mnu/menu-items", mod: "MNU", action: "create" },
                    { label: "New Purchase Order", href: "/pur/purchase-orders", mod: "PUR", action: "create" },
                    { label: "Start Register Shift", href: "/fin/workspace", mod: "FIN", action: "execute" },
                  ]
                    .filter((x) => can(x.mod, x.action))
                    .map((act) => (
                      <button
                        key={act.href}
                        type="button"
                        onClick={() => {
                          setQuickOpen(false);
                          router.push(act.href);
                        }}
                        className="khmer-safe flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-xs font-medium text-foreground transition-colors hover:bg-accent"
                      >
                        <span className="grid size-7 shrink-0 place-items-center rounded-lg bg-accent text-primary">
                          <Plus className="size-3.5" />
                        </span>
                        {tr(act.label)}
                      </button>
                    ))}
                </div>
              ) : null}
            </div>

            {/* Custom BranchSwitcher Pill Popover (Never a native <select>) */}
            <div ref={branchRef} className="relative">
              <button
                type="button"
                aria-haspopup="listbox"
                aria-expanded={branchOpen}
                onClick={() => setBranchOpen((v) => !v)}
                className={`${CONTROL} khmer-safe inline-flex items-center gap-2 px-3 text-xs font-medium text-foreground transition-colors hover:border-primary/40`}
              >
                <Building2 className="h-3.5 w-3.5 text-primary" />
                <span className="font-mono text-[11px] font-bold text-primary">
                  {activeOutlet?.code || "PP01"}
                </span>
                <span className="hidden max-w-[150px] truncate 2xl:inline">
                  {locale === "km" && activeOutlet?.name_km ? activeOutlet.name_km : activeOutlet?.name}
                </span>
                <ChevronDown className={`h-3.5 w-3.5 text-muted-foreground transition-transform ${branchOpen ? "rotate-180" : ""}`} />
              </button>
              {branchOpen ? (
                <div
                  role="listbox"
                  className={`${POPOVER} w-72 p-1.5`}
                >
                  <p className="khmer-safe px-3 py-1.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                    {tr("Authorized Outlets")}
                  </p>
                  {outlets.map((o) => {
                    const isAct = o.id === activeOutlet?.id;
                    return (
                      <button
                        key={o.id}
                        type="button"
                        role="option"
                        aria-selected={isAct}
                        onClick={() => {
                          setBranchOpen(false);
                          setActiveOutlet(o.id);
                        }}
                        className={`flex w-full items-center justify-between gap-2 rounded-lg px-3 py-2 text-left text-xs transition-colors ${
                          isAct ? "bg-accent text-primary font-semibold" : "text-foreground hover:bg-muted"
                        }`}
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5">
                            <span className="font-mono font-bold">{o.code}</span>
                            <span className="truncate">{o.name}</span>
                          </div>
                          {o.name_km ? <p className="khmer-safe truncate text-[11px] text-muted-foreground">{o.name_km}</p> : null}
                        </div>
                        {isAct ? <Check className="h-4 w-4 shrink-0 text-primary" /> : null}
                      </button>
                    );
                  })}
                </div>
              ) : null}
            </div>

            {/* Active Dual-Currency FX Pill */}
            <div className="tabular-nums hidden h-10 items-center gap-1 rounded-full border border-success/25 bg-success-soft/70 px-3.5 text-xs font-semibold text-success 2xl:inline-flex">
              <span>$1 =</span>
              <span>{formatKHR(fxRate)}</span>
            </div>

            {/* Trading day */}
            <div data-tip={tr("Trading day")} className={`${CONTROL} tabular-nums hidden items-center gap-2 px-3 text-xs font-semibold text-foreground 2xl:flex`}>
              <CalendarDays className="size-3.5 text-muted-foreground" />
              {tradingDay}
            </div>

            <LanguageMenu className="hidden sm:block" />

            {/* Notifications Dropdown */}
            <div ref={notifRef} className="relative">
              <button
                type="button"
                onClick={() => setNotifOpen((v) => !v)}
                aria-label={tr("Operational Alerts")}
                aria-expanded={notifOpen}
                className={`${CONTROL} relative grid w-10 place-items-center text-muted-foreground transition-colors hover:bg-accent hover:text-foreground`}
              >
                <Bell className="h-4 w-4" />
                {unreadCount > 0 ? (
                  <span className="tabular-nums absolute -right-1 -top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-danger px-1 text-[10px] font-bold text-white">
                    {unreadCount}
                  </span>
                ) : null}
              </button>
              {notifOpen ? (
                <div className={`${POPOVER} w-80 whitespace-normal sm:w-96`}>
                  <div className="flex items-center justify-between border-b border-border px-4 py-2.5">
                    <span className="khmer-safe text-xs font-bold text-foreground">{tr("Operational Alerts")}</span>
                    {unreadCount > 0 ? (
                      <button
                        type="button"
                        onClick={markAllRead}
                        className="khmer-safe text-[11px] font-semibold text-primary hover:underline"
                      >
                        {tr("Mark all read")}
                      </button>
                    ) : null}
                  </div>
                  <div className="scrollbar-thin max-h-80 divide-y divide-border overflow-y-auto">
                    {notifications.length === 0 ? (
                      <p className="khmer-safe px-4 py-6 text-center text-xs text-muted-foreground">
                        {tr("No operational notifications")}
                      </p>
                    ) : (
                      notifications.map((n) => (
                        <button
                          key={n.id}
                          type="button"
                          onClick={() => {
                            setNotifOpen(false);
                            if (n.href) router.push(n.href);
                          }}
                          className={`block w-full px-4 py-3 text-left transition-colors hover:bg-muted ${
                            !n.is_read ? "bg-accent/40" : ""
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="khmer-safe text-xs font-semibold text-foreground">{n.title}</span>
                            <Badge tone={n.severity === "danger" ? "danger" : n.severity === "warning" ? "warning" : "info"}>
                              {n.category}
                            </Badge>
                          </div>
                          <p className="khmer-safe mt-1 text-[11px] text-muted-foreground">{n.message}</p>
                        </button>
                      ))
                    )}
                  </div>
                </div>
              ) : null}
            </div>

            {/* User Menu */}
            <div ref={userMenuRef} className="relative">
              <button
                type="button"
                onClick={() => setUserMenuOpen((v) => !v)}
                aria-label={tr("My Account")}
                aria-expanded={userMenuOpen}
                className={`${CONTROL} flex items-center gap-2 pl-1 pr-1 text-xs font-medium text-foreground transition-colors hover:bg-accent/60 xl:pr-3`}
              >
                <div className="relative grid size-8 shrink-0 place-items-center rounded-full bg-gradient-to-br from-primary to-primary/70 font-semibold text-primary-foreground">
                  {(user?.full_name || user?.login_name || "U").slice(0, 1).toUpperCase()}
                  <span aria-hidden className="absolute -bottom-0.5 -right-0.5 size-2.5 rounded-full bg-success ring-2 ring-card" />
                </div>
                <span className="hidden max-w-[110px] truncate xl:inline">{user?.login_name}</span>
                <ChevronDown className="hidden size-3.5 text-muted-foreground xl:block" />
              </button>

              {userMenuOpen ? (
                <div className={`${POPOVER.replace("overflow-hidden ", "")} w-72`}>
                  <div className="rounded-t-xl border-b border-border bg-gradient-to-br from-primary/10 via-primary/5 to-transparent px-3.5 py-3">
                    <p className="khmer-safe truncate text-sm font-semibold text-foreground">{user?.full_name}</p>
                    <p className="truncate text-xs text-muted-foreground">{roles.join(", ")}</p>
                  </div>
                  <div className="space-y-2.5 px-3.5 py-3">
                    <div className="flex items-center justify-between gap-2 sm:hidden">
                      <span className="khmer-safe text-xs text-muted-foreground">{tr("Language")}</span>
                      <LanguageMenu />
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="khmer-safe text-xs text-muted-foreground">{tr("Theme")}</span>
                      <div className="flex rounded-lg border border-border bg-muted/40 p-0.5">
                        {(["light", "dark"] as const).map((m) => (
                          <button key={m} type="button" aria-pressed={theme === m} onClick={() => setTheme(m)} className={segment(theme === m)}>
                            {m === "light" ? <Sun className="size-3.5" /> : <Moon className="size-3.5" />}
                            {tr(m === "light" ? "Light" : "Dark")}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="khmer-safe text-xs text-muted-foreground">{tr("Accent Color")}</span>
                      <div className="flex gap-1.5">
                        {(Object.keys(ACCENTS) as AccentColor[]).map((a) => (
                          <button
                            key={a}
                            type="button"
                            aria-label={tr(a[0].toUpperCase() + a.slice(1))}
                            aria-pressed={accent === a}
                            onClick={() => setAccent(a)}
                            className={`size-[18px] rounded-full ring-offset-2 ring-offset-popover ${accent === a ? "ring-2 ring-foreground/60" : ""}`}
                            style={{ background: ACCENTS[a] }}
                          />
                        ))}
                      </div>
                    </div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="khmer-safe text-xs text-muted-foreground">{tr("Text Size")}</span>
                      <div className="flex rounded-lg border border-border bg-muted/40 p-0.5">
                        {(["sm", "md", "lg", "xl"] as FontScale[]).map((sc) => (
                          <button key={sc} type="button" data-tip={tr({ sm: "Small", md: "Normal", lg: "Large", xl: "Extra large" }[sc])} aria-pressed={fontScale === sc} onClick={() => setFontScale(sc)} className={segment(fontScale === sc)}>
                            {sc.toUpperCase()}
                          </button>
                        ))}
                      </div>
                    </div>
                  </div>

                  <div className="space-y-0.5 border-t border-border p-1.5">
                    <button
                      type="button"
                      onClick={toggleFullscreen}
                      className="khmer-safe flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs font-medium text-foreground hover:bg-muted"
                    >
                      <Maximize2 className="h-3.5 w-3.5 text-muted-foreground" />
                      {tr("Toggle Fullscreen")}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setUserMenuOpen(false);
                        router.push("/account");
                      }}
                      className="khmer-safe flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs font-medium text-foreground hover:bg-muted"
                    >
                      <UserCircle2 className="h-3.5 w-3.5 text-muted-foreground" />
                      {tr("My Account")}
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setUserMenuOpen(false);
                        logout();
                      }}
                      className="khmer-safe flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-xs font-medium text-danger hover:bg-danger-soft"
                    >
                      <LogOut className="h-3.5 w-3.5" />
                      {tr("Sign Out")}
                    </button>
                  </div>
                </div>
              ) : null}
            </div>
          </div>
        </header>

        {/* Page Main Content */}
        <main className="flex-1 px-4 py-6 lg:px-8">
          <div className="mx-auto w-full max-w-[1500px]">{children}</div>
        </main>
        </div>
      </div>

      {/* Ctrl+K Global Command Palette */}
      <Modal
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        title="Global Search & Command Palette"
        subtitle="Jump to any order, receipt, menu item, ingredient, or screen"
      >
        <div className="space-y-4">
          <Input
            autoFocus
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Type order number (A017), SKU (MNU-LATTE), receipt, or module..."
          />
          {searchResults.length > 0 ? (
            <div className="divide-y divide-border rounded-lg border border-border">
              {searchResults.map((item, idx) => (
                <button
                  key={idx}
                  type="button"
                  onClick={() => {
                    setPaletteOpen(false);
                    router.push(item.href);
                  }}
                  className="flex w-full items-center justify-between px-3.5 py-2.5 text-left hover:bg-muted"
                >
                  <div>
                    <p className="khmer-safe text-sm font-semibold text-foreground">{item.title}</p>
                    <p className="khmer-safe text-xs text-muted-foreground">{item.subtitle}</p>
                  </div>
                  <Badge tone="primary">{item.type}</Badge>
                </button>
              ))}
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-2">
              {visibleWorkspaces.map((w) => (
                <button
                  key={w.href}
                  type="button"
                  onClick={() => {
                    setPaletteOpen(false);
                    router.push(w.href);
                  }}
                  className="khmer-safe flex items-center gap-2 rounded-lg border border-border p-2.5 text-left text-xs font-medium text-foreground hover:bg-muted"
                >
                  <w.icon className="h-4 w-4 text-primary" />
                  {tr(w.label)}
                </button>
              ))}
            </div>
          )}
        </div>
      </Modal>

      {/* Unattended Terminal Lock Modal */}
      <Modal
        open={idleLocked}
        onClose={() => {}}
        title="Terminal Locked"
        subtitle="Re-enter your password to resume your active register session"
      >
        <form
          onSubmit={async (e) => {
            e.preventDefault();
            setUnlockErr("");
            try {
              await unlockIdle(unlockPw);
              setUnlockPw("");
            } catch (err: any) {
              setUnlockErr(err?.message || "Invalid password");
            }
          }}
          className="space-y-4"
        >
          {unlockErr ? (
            <div className="rounded-lg border border-danger/25 bg-danger-soft px-3 py-2 text-xs text-danger">
              {unlockErr}
            </div>
          ) : null}
          <Input
            type="password"
            value={unlockPw}
            onChange={(e) => setUnlockPw(e.target.value)}
            placeholder="Enter staff password..."
            required
          />
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={logout}>
              {tr("Sign Out")}
            </Button>
            <Button type="submit">
              <Lock className="h-4 w-4" />
              {tr("Unlock Terminal")}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
