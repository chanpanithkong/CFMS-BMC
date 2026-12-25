"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  ChefHat,
  Coffee,
  FileBarChart2,
  LayoutDashboard,
  RefreshCw,
  ShoppingBag,
  ShoppingCart,
  UtensilsCrossed,
  Wallet,
} from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { Badge, Button, PageHeader, Section, StatCard, TableEmpty, Th } from "@/components/ui";
import { apiFetch, formatDualCurrency, formatUSD } from "@/lib/api";

export default function DashboardPage() {
  const router = useRouter();
  const { user, activeOutlet, tenant, locale, canViewCost, can, tr } = useAuth();
  const [data, setData] = useState<any | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const loadDashboard = useCallback(async () => {
    setBusy(true);
    try {
      const res = await apiFetch("/dashboard");
      setData(res?.data || null);
      setError("");
    } catch (err: any) {
      setError(err?.message || "Could not load the overview");
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    if (user) loadDashboard();
  }, [user, activeOutlet?.id, loadDashboard]);

  const fxRate = Number(tenant?.usd_to_khr_rate || 4000);
  const kpis = data?.kpis || {};
  const series: { date: string; revenue: number; expenses: number }[] = data?.revenue_series || [];
  const mix: { channel: string; amount: number }[] = data?.channel_mix || [];
  const reorder: any[] = data?.reorder_queue || [];
  const collections: any[] = data?.recent_collections || [];

  const maxBar = Math.max(10, ...series.map((s) => Math.max(s.revenue, s.expenses)));
  const totalMix = Math.max(0.01, mix.reduce((acc, m) => acc + m.amount, 0));

  return (
    <div className="space-y-6">
      <PageHeader
        icon={LayoutDashboard}
        title="Operations Overview"
        subtitle="Live outlet sales, kitchen preparation queue, low-stock alerts, and recent receipts"
        badge={
          activeOutlet ? (
            <Badge tone="primary" dot>
              {activeOutlet.code}
            </Badge>
          ) : null
        }
        action={
          <>
            <Button variant="outline" size="sm" onClick={loadDashboard} disabled={busy}>
              <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} />
              {tr("Refresh")}
            </Button>
            {can("KDS", "view") ? (
              <Button variant="secondary" size="sm" onClick={() => router.push("/kds/workspace")}>
                <ChefHat className="h-4 w-4" />
                {tr("Kitchen & Bar Display")}
              </Button>
            ) : null}
            {can("ORD", "create") ? (
              <Button size="sm" onClick={() => router.push("/ord/workspace")}>
                <ShoppingCart className="h-4 w-4" />
                {tr("Point of Sale")}
              </Button>
            ) : null}
          </>
        }
      />

      {error ? (
        <div className="khmer-safe rounded-2xl border border-danger/25 bg-danger-soft px-4 py-3 text-sm font-medium text-danger">{tr(error)}</div>
      ) : null}

      {/* KPI cards: only the figures this person may see */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {kpis.net_sales_usd != null ? (
          <StatCard
            label="Net Sales (Trading Day)"
            value={formatUSD(kpis.net_sales_usd || 0)}
            subvalue={formatDualCurrency(kpis.net_sales_usd || 0, fxRate)}
            icon={Wallet}
            tone="success"
          />
        ) : null}
        {kpis.settled_checks != null ? (
          <StatCard
            label="Settled Checks"
            value={kpis.settled_checks ?? 0}
            subvalue="Verified final receipts"
            icon={Coffee}
            tone="primary"
          />
        ) : null}
        {kpis.active_kds_tickets != null ? (
          <StatCard
            label="Active KDS Tickets"
            value={kpis.active_kds_tickets ?? 0}
            subvalue="Bar & Hot Kitchen queues"
            icon={ChefHat}
            tone="info"
          />
        ) : null}
        {kpis.seated_tables != null ? (
          <StatCard
            label="Seated Dining Tables"
            value={kpis.seated_tables ?? 0}
            subvalue="Active floor sessions"
            icon={UtensilsCrossed}
            tone="primary"
          />
        ) : null}
        {kpis.low_stock_count != null ? (
          <StatCard
            label="Reorder Alerts"
            value={kpis.low_stock_count ?? 0}
            subvalue="At or below threshold"
            icon={AlertTriangle}
            tone={(kpis.low_stock_count ?? 0) > 0 ? "warning" : "success"}
          />
        ) : null}
      </div>

      {/* Charts Row: Dual-Series Revenue vs Expenses + Channel Mix Donut */}
      {series.length > 0 ? (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <Section
            title="7-Day Revenue vs. F&B Cost"
            description="Recognized net menu sales compared against posted recipe issues, fees, and waste"
            className="lg:col-span-2"
            actions={
              <div className="flex items-center gap-3 text-xs">
                <span className="khmer-safe inline-flex items-center gap-1.5 font-medium text-foreground">
                  <span className="h-2.5 w-2.5 rounded-full bg-primary" />
                  {tr("Revenue")}
                </span>
                {canViewCost ? (
                  <span className="khmer-safe inline-flex items-center gap-1.5 font-medium text-muted-foreground">
                    <span className="h-2.5 w-2.5 rounded-full bg-warning" />
                    {tr("COGS & Fees")}
                  </span>
                ) : null}
              </div>
            }
          >
            <div className="grid h-56 grid-cols-7 items-end gap-3 pt-4">
              {series.map((pt) => {
                const revPct = Math.max(0, Math.round((pt.revenue / maxBar) * 100));
                const expPct = Math.max(0, Math.round((pt.expenses / maxBar) * 100));
                return (
                  <div key={pt.date} className="flex h-full flex-col items-center justify-end gap-2">
                    <div className="flex h-44 w-full items-end justify-center gap-1.5">
                      <div
                        title={`Revenue: ${formatUSD(pt.revenue)}`}
                        style={{ height: `${revPct}%` }}
                        className="w-4 rounded-t-lg bg-primary transition-all sm:w-5"
                      />
                      {canViewCost ? (
                        <div
                          title={`Cost: ${formatUSD(pt.expenses)}`}
                          style={{ height: `${expPct}%` }}
                          className="w-3 rounded-t-lg bg-warning/80 transition-all sm:w-4"
                        />
                      ) : null}
                    </div>
                    <span className="tabular-nums text-[11px] font-medium text-muted-foreground">{pt.date}</span>
                  </div>
                );
              })}
            </div>
          </Section>

          <Section
            title="Channel Revenue Mix"
            description="Takeaway, Dine-In, and Delivery Partner share"
            actions={
              can("RPT", "view") ? (
                <Button variant="ghost" size="xs" onClick={() => router.push("/reports")}>
                  <FileBarChart2 className="h-3.5 w-3.5" />
                  {tr("Reports & GL")}
                </Button>
              ) : null
            }
          >
            <div className="space-y-4 py-2">
              {mix.map((m) => {
                const pct = Math.round((m.amount / totalMix) * 100);
                const colorCls =
                  m.channel === "takeaway"
                    ? "bg-primary"
                    : m.channel === "dine_in"
                    ? "bg-success"
                    : "bg-info";
                return (
                  <div key={m.channel} className="space-y-1.5">
                    <div className="flex items-center justify-between text-xs">
                      <span className="khmer-safe font-semibold capitalize text-foreground">
                        {tr(m.channel.replace("_", " "))}
                      </span>
                      <span className="tabular-nums font-medium text-muted-foreground">
                        {formatUSD(m.amount)} ({pct}%)
                      </span>
                    </div>
                    <div className="h-2.5 w-full overflow-hidden rounded-full bg-muted">
                      <div style={{ width: `${Math.max(0, pct)}%` }} className={`h-full rounded-full ${colorCls}`} />
                    </div>
                  </div>
                );
              })}
              <div className="mt-4 rounded-xl border border-border bg-muted/40 p-3 text-xs">
                <div className="flex items-center justify-between">
                  <span className="khmer-safe text-muted-foreground">{tr("Public Pickup Screen")}</span>
                  <Button variant="outline" size="xs" onClick={() => router.push("/pickup-board")}>
                    <ShoppingBag className="h-3.5 w-3.5" />
                    {tr("Open Board")}
                  </Button>
                </div>
              </div>
            </div>
          </Section>
        </div>
      ) : null}

      {/* Bottom Row: Low-Stock Reorder Queue + Recent Collections */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {can("INV", "view") ? (
          <Section
            title="Low-Stock Replenishment"
            description="Ingredients currently at or below their minimum stock threshold"
            flush
            actions={
              can("INV", "view") ? (
                <Button variant="outline" size="xs" onClick={() => router.push("/inv/workspace")}>
                  {tr("Stock & Purchasing")}
                </Button>
              ) : null
            }
          >
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr>
                    <Th>SKU</Th>
                    <Th>Ingredient</Th>
                    <Th align="right">Available</Th>
                    <Th align="right">Threshold</Th>
                    <Th>Status</Th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {reorder.length === 0 ? (
                    <TableEmpty message="All ingredients are above reorder threshold" colSpan={5} />
                  ) : (
                    reorder.map((item) => (
                      <tr key={item.id} className="hover:bg-muted/40">
                        <td className="px-4 py-3 font-mono text-xs font-semibold text-primary">{item.sku}</td>
                        <td className="khmer-safe px-4 py-3 font-medium text-foreground">
                          {locale === "km" && item.name_km ? item.name_km : item.name}
                        </td>
                        <td className="tabular-nums px-4 py-3 text-right font-semibold text-warning">
                          {item.available.toLocaleString()} {item.base_unit}
                        </td>
                        <td className="tabular-nums px-4 py-3 text-right text-muted-foreground">
                          {item.reorder_level.toLocaleString()} {item.base_unit}
                        </td>
                        <td className="px-4 py-3">
                          <Badge tone="warning" dot>
                            Reorder Due
                          </Badge>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </Section>
        ) : null}

        {can("BIL", "view") ? (
          <Section
            title="Recent Verified Collections"
            description="Final numbered guest receipts settled across active registers"
            flush
            actions={
              can("BIL", "view") ? (
                <Button variant="outline" size="xs" onClick={() => router.push("/bil/receipts")}>
                  {tr("All Receipts")}
                </Button>
              ) : null
            }
          >
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr>
                    <Th>Receipt No</Th>
                    <Th>Pickup / Channel</Th>
                    <Th align="right">Total</Th>
                    <Th>Status</Th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {collections.length === 0 ? (
                    <TableEmpty message="No settled receipts yet" colSpan={4} />
                  ) : (
                    collections.map((rcp) => (
                      <tr key={rcp.id} className="hover:bg-muted/40">
                        <td className="px-4 py-3 font-mono text-xs font-semibold text-foreground">{rcp.receipt_no}</td>
                        <td className="khmer-safe px-4 py-3 text-xs text-muted-foreground">
                          {rcp.snapshot?.pickup_no || "—"} · {tr(rcp.snapshot?.channel || "takeaway")}
                        </td>
                        <td className="tabular-nums px-4 py-3 text-right font-semibold text-foreground">
                          {formatUSD(rcp.snapshot?.total || 0)}
                        </td>
                        <td className="px-4 py-3">
                          <Badge tone="success" dot>
                            SETTLED
                          </Badge>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </Section>
        ) : null}
      </div>
    </div>
  );
}
