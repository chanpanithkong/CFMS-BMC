"use client";

import React, { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Bell,
  Building2,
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
import { AccentColor, FontScale, useAuth } from "@/components/auth-provider";
import { Badge, Button, Input, Modal, useDismissPopover } from "@/components/ui";
import { apiFetch, formatKHR } from "@/lib/api";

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
    setLocale,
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

  return (
    <div className="flex min-h-screen bg-background text-foreground">
      {/* Mobile Sidebar Backdrop */}
      {sidebarOpen ? (
        <div
          onClick={() => setSidebarOpen(false)}
          className="fixed inset-0 z-40 bg-black/50 lg:hidden"
        />
      ) : null}

      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-50 flex w-68 flex-col border-r border-border bg-card transition-transform lg:static lg:translate-x-0 ${
          sidebarOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        {/* Brand Header */}
        <div className="flex h-16 items-center gap-3 border-b border-border px-4">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-primary text-primary-foreground shadow-sm">
            <Coffee className="h-5 w-5" />
          </div>
          <div className="min-w-0">
            <p className="khmer-safe truncate text-sm font-bold text-foreground">
              {locale === "km" && tenant?.name_km ? tenant.name_km : tenant?.name || "ICT BMC Café & Bistro"}
            </p>
            <p className="khmer-safe truncate text-[11px] font-medium text-muted-foreground">
              {tr("Café & Restaurant Suite")}
            </p>
          </div>
        </div>

        {/* Navigation Scroll Area */}
        <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-4">
          <div>
            <p className="khmer-safe mb-2 px-2.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
              {tr("Operations & Workspaces")}
            </p>
            <div className="space-y-0.5">
              {visibleWorkspaces.map((item) => {
                const Icon = item.icon;
                const active = pathname === item.href;
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={() => setSidebarOpen(false)}
                    className={`khmer-safe flex items-center gap-2.5 rounded-xl px-2.5 py-2 text-sm font-medium transition-colors ${
                      active
                        ? "bg-accent font-semibold text-primary"
                        : "text-muted-foreground hover:bg-muted hover:text-foreground"
                    }`}
                  >
                    <Icon className="h-4 w-4 shrink-0" />
                    <span className="truncate">{tr(item.label)}</span>
                  </Link>
                );
              })}
            </div>
          </div>

          <div>
            <p className="khmer-safe mb-2 px-2.5 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
              {tr("Back Office & Management")}
            </p>
            <div className="space-y-1">
              {visibleGroups.map((group) => {
                const Icon = group.icon;
                const hasActiveChild = group.items.some((i) => pathname === i.href);
                const isOpen = expandedGroups[group.title] ?? hasActiveChild;
                return (
                  <div key={group.title}>
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedGroups((prev) => ({ ...prev, [group.title]: !isOpen }))
                      }
                      className={`khmer-safe flex w-full items-center justify-between rounded-xl px-2.5 py-1.5 text-xs font-semibold transition-colors ${
                        hasActiveChild ? "text-primary" : "text-foreground/85 hover:bg-muted"
                      }`}
                    >
                      <span className="flex items-center gap-2 truncate">
                        <Icon className="h-3.5 w-3.5 shrink-0 text-muted-foreground" />
                        <span className="truncate">{tr(group.title)}</span>
                      </span>
                      <ChevronRight
                        className={`h-3.5 w-3.5 shrink-0 text-muted-foreground transition-transform ${
                          isOpen ? "rotate-90" : ""
                        }`}
                      />
                    </button>
                    {isOpen ? (
                      <div className="mt-0.5 ml-4 space-y-0.5 border-l border-border pl-2.5">
                        {group.items.map((sub) => {
                          const subActive = pathname === sub.href;
                          return (
                            <Link
                              key={sub.href}
                              href={sub.href}
                              onClick={() => setSidebarOpen(false)}
                              className={`khmer-safe block truncate rounded-lg px-2 py-1.5 text-xs transition-colors ${
                                subActive
                                  ? "bg-accent font-semibold text-primary"
                                  : "text-muted-foreground hover:bg-muted hover:text-foreground"
                              }`}
                            >
                              {tr(sub.label)}
                            </Link>
                          );
                        })}
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </div>
          </div>
        </nav>

        {/* Sidebar Footer */}
        <div className="border-t border-border p-3 text-xs text-muted-foreground">
          <div className="flex items-center justify-between">
            <span className="khmer-safe font-medium text-foreground">
              {activeOutlet ? `${activeOutlet.code} · ${tr("Cutoff")} ${activeOutlet.trading_cutoff}` : "PP01"}
            </span>
            <Badge tone="success" dot>
              {tr("Online")}
            </Badge>
          </div>
        </div>
      </aside>

      {/* Main Content Wrapper */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top Enterprise Header */}
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between gap-3 border-b border-border bg-card/90 px-4 backdrop-blur-md lg:px-6">
          <div className="flex min-w-0 items-center gap-2.5">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="rounded-xl border border-border p-2 text-muted-foreground hover:bg-muted lg:hidden"
            >
              <Menu className="h-4 w-4" />
            </button>

            {/* Ctrl+K Search Trigger */}
            <button
              type="button"
              onClick={() => setPaletteOpen(true)}
              className="khmer-safe flex min-w-0 items-center gap-2.5 rounded-xl border border-border bg-muted/50 px-3 py-1.5 text-xs text-muted-foreground transition-colors hover:border-primary/40 hover:text-foreground"
            >
              <Search className="h-3.5 w-3.5 shrink-0" />
              <span className="hidden truncate sm:inline">{tr("Search orders, receipts, menu, SKU...")}</span>
              <kbd className="shrink-0 whitespace-nowrap rounded border border-border bg-card px-1.5 py-0.5 font-mono text-[10px] font-semibold">
                Ctrl+K
              </kbd>
            </button>
          </div>

          <div className="flex shrink-0 items-center gap-2 whitespace-nowrap">
            {/* Quick Create Popover */}
            <div ref={quickRef} className="relative">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setQuickOpen((v) => !v)}
              >
                <Plus className="h-3.5 w-3.5" />
                <span className="hidden md:inline">{tr("Quick Action")}</span>
              </Button>
              {quickOpen ? (
                <div className="absolute right-0 mt-2 w-56 rounded-2xl border border-border bg-card p-1.5 shadow-xl">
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
                        className="khmer-safe flex w-full items-center gap-2 rounded-xl px-3 py-2 text-left text-xs font-medium text-foreground hover:bg-muted"
                      >
                        <Plus className="h-3.5 w-3.5 text-primary" />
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
                className="khmer-safe inline-flex items-center gap-2 rounded-full border border-border bg-card px-3 py-1.5 text-xs font-medium text-foreground shadow-xs transition-colors hover:border-primary/40"
              >
                <Building2 className="h-3.5 w-3.5 text-primary" />
                <span className="rounded-full bg-accent px-1.5 py-0.5 font-mono text-[11px] font-bold text-primary">
                  {activeOutlet?.code || "PP01"}
                </span>
                <span className="hidden max-w-[150px] truncate xl:inline">
                  {locale === "km" && activeOutlet?.name_km ? activeOutlet.name_km : activeOutlet?.name}
                </span>
                <ChevronDown className={`h-3.5 w-3.5 text-muted-foreground transition-transform ${branchOpen ? "rotate-180" : ""}`} />
              </button>
              {branchOpen ? (
                <div
                  role="listbox"
                  className="absolute right-0 mt-2 w-72 rounded-2xl border border-border bg-card p-1.5 shadow-xl"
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
                        className={`flex w-full items-center justify-between gap-2 rounded-xl px-3 py-2 text-left text-xs transition-colors ${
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
            <div className="tabular-nums hidden items-center gap-1 rounded-full border border-border bg-muted/60 px-2.5 py-1 text-xs font-semibold text-muted-foreground md:inline-flex">
              <span>$1 =</span>
              <span className="text-foreground">{formatKHR(fxRate)}</span>
            </div>

            {/* EN / KM Bilingual Switcher */}
            <div className="inline-flex rounded-full border border-border bg-muted/60 p-0.5 text-xs font-semibold">
              <button
                type="button"
                onClick={() => setLocale("en")}
                className={`rounded-full px-2.5 py-1 transition-colors ${
                  locale === "en" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
                }`}
              >
                EN
              </button>
              <button
                type="button"
                onClick={() => setLocale("km")}
                className={`khmer-safe rounded-full px-2.5 py-1 transition-colors ${
                  locale === "km" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
                }`}
              >
                ខ្មែរ
              </button>
            </div>

            {/* Notifications Dropdown */}
            <div ref={notifRef} className="relative">
              <button
                type="button"
                onClick={() => setNotifOpen((v) => !v)}
                className="relative rounded-xl border border-border bg-card p-2 text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
              >
                <Bell className="h-4 w-4" />
                {unreadCount > 0 ? (
                  <span className="tabular-nums absolute -right-1 -top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-danger px-1 text-[10px] font-bold text-white">
                    {unreadCount}
                  </span>
                ) : null}
              </button>
              {notifOpen ? (
                <div className="absolute right-0 mt-2 w-80 overflow-hidden rounded-2xl border border-border bg-card shadow-xl">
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
                  <div className="max-h-80 divide-y divide-border overflow-y-auto">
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
                className="flex items-center gap-2 rounded-full border border-border bg-card py-1 pl-1.5 pr-2.5 text-xs font-medium text-foreground hover:border-primary/40"
              >
                <div className="flex h-7 w-7 items-center justify-center rounded-full bg-accent font-bold text-primary">
                  {(user?.full_name || user?.login_name || "U").slice(0, 1).toUpperCase()}
                </div>
                <span className="hidden max-w-[110px] truncate sm:inline">{user?.login_name}</span>
                <ChevronDown className="h-3.5 w-3.5 text-muted-foreground" />
              </button>

              {userMenuOpen ? (
                <div className="absolute right-0 mt-2 w-72 rounded-2xl border border-border bg-card p-3 shadow-xl">
                  <div className="border-b border-border pb-2.5">
                    <p className="khmer-safe truncate text-sm font-bold text-foreground">{user?.full_name}</p>
                    <p className="truncate text-xs text-muted-foreground">{roles.join(", ")}</p>
                  </div>

                  {/* Theme Light / Dark */}
                  <div className="mt-3">
                    <p className="khmer-safe mb-1.5 text-[11px] font-semibold uppercase text-muted-foreground">
                      {tr("Theme")}
                    </p>
                    <div className="grid grid-cols-2 gap-1.5">
                      <button
                        type="button"
                        onClick={() => setTheme("light")}
                        className={`khmer-safe flex items-center justify-center gap-1.5 rounded-lg border py-1.5 text-xs font-medium ${
                          theme === "light" ? "border-primary bg-accent text-primary" : "border-border text-muted-foreground"
                        }`}
                      >
                        <Sun className="h-3.5 w-3.5" />
                        {tr("Light")}
                      </button>
                      <button
                        type="button"
                        onClick={() => setTheme("dark")}
                        className={`khmer-safe flex items-center justify-center gap-1.5 rounded-lg border py-1.5 text-xs font-medium ${
                          theme === "dark" ? "border-primary bg-accent text-primary" : "border-border text-muted-foreground"
                        }`}
                      >
                        <Moon className="h-3.5 w-3.5" />
                        {tr("Dark")}
                      </button>
                    </div>
                  </div>

                  {/* Accent Swatches */}
                  <div className="mt-3">
                    <p className="khmer-safe mb-1.5 text-[11px] font-semibold uppercase text-muted-foreground">
                      {tr("Accent Color")}
                    </p>
                    <div className="flex items-center gap-2">
                      {(
                        [
                          { id: "indigo", cls: "bg-indigo-600" },
                          { id: "emerald", cls: "bg-emerald-600" },
                          { id: "amber", cls: "bg-amber-500" },
                          { id: "rose", cls: "bg-rose-600" },
                          { id: "cyan", cls: "bg-cyan-600" },
                        ] as { id: AccentColor; cls: string }[]
                      ).map((sw) => (
                        <button
                          key={sw.id}
                          type="button"
                          onClick={() => setAccent(sw.id)}
                          className={`flex h-6 w-6 items-center justify-center rounded-full ${sw.cls} ${
                            accent === sw.id ? "ring-2 ring-foreground ring-offset-2 ring-offset-card" : ""
                          }`}
                        >
                          {accent === sw.id ? <Check className="h-3 w-3 text-white" /> : null}
                        </button>
                      ))}
                    </div>
                  </div>

                  {/* Text Scale */}
                  <div className="mt-3">
                    <p className="khmer-safe mb-1.5 text-[11px] font-semibold uppercase text-muted-foreground">
                      {tr("Text Size")}
                    </p>
                    <div className="grid grid-cols-4 gap-1">
                      {(["sm", "md", "lg", "xl"] as FontScale[]).map((sc) => (
                        <button
                          key={sc}
                          type="button"
                          onClick={() => setFontScale(sc)}
                          className={`rounded-lg border py-1 text-xs font-semibold uppercase ${
                            fontScale === sc ? "border-primary bg-accent text-primary" : "border-border text-muted-foreground"
                          }`}
                        >
                          {sc}
                        </button>
                      ))}
                    </div>
                  </div>

                  <div className="mt-3 space-y-1 border-t border-border pt-2.5">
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
        <main className="flex-1 p-4 lg:p-6">{children}</main>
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
            <div className="divide-y divide-border rounded-xl border border-border">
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
                  className="khmer-safe flex items-center gap-2 rounded-xl border border-border p-2.5 text-left text-xs font-medium text-foreground hover:bg-muted"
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
            <div className="rounded-xl border border-danger/25 bg-danger-soft px-3 py-2 text-xs text-danger">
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
