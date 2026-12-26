"use client";

import React, { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  AreaChart as AreaChartIcon,
  ArrowDownRight,
  ArrowUpRight,
  ChefHat,
  Coffee,
  FileBarChart2,
  LayoutDashboard,
  RefreshCw,
  ShoppingBag,
  ShoppingCart,
  Table2,
  UtensilsCrossed,
  Wallet,
} from "lucide-react";
import { AreaChart, AreaPoint, AreaSeries } from "@/components/area-chart";
import { useAuth } from "@/components/auth-provider";
import { Badge, Button, PageHeader, Section, StatCard, TableEmpty, Th } from "@/components/ui";
import { CHANNEL_NAMES, formatDay } from "@/lib/i18n";
import { apiFetch, formatKHR, formatUSD } from "@/lib/api";

const PERIODS = [
  { id: "today", label: "Today" },
  { id: "7d", label: "7 days" },
  { id: "30d", label: "30 days" },
  { id: "12m", label: "12 months" },
] as const;
type Period = (typeof PERIODS)[number]["id"];

export default function DashboardPage() {
  const router = useRouter();
  const { user, activeOutlet, tenant, locale, canViewCost, can, tr } = useAuth();
  const [data, setData] = useState<any | null>(null);
  const [period, setPeriod] = useState<Period>("30d");
  const [asTable, setAsTable] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const loadDashboard = useCallback(async () => {
    setBusy(true);
    try {
      const res = await apiFetch(`/dashboard?period=${period}`);
      setData(res?.data || null);
      setError("");
    } catch (err: any) {
      setError(err?.message || "Could not load the overview");
    } finally {
      setBusy(false);
    }
  }, [period]);

  useEffect(() => {
    if (user) loadDashboard();
  }, [user, activeOutlet?.id, loadDashboard]);

  const fxRate = Number(tenant?.usd_to_khr_rate || 4000);
  const kpis = data?.kpis || {};
  const totals = data?.period_totals;
  const shown: Period = data?.period || period;
  const chartSeries: AreaSeries[] = [
    { key: "revenue", name: tr("Revenue"), color: "var(--series-1)" },
    ...(canViewCost ? [{ key: "expenses", name: tr("Cost and fees"), color: "var(--series-2)" }] : []),
  ];
  const points: AreaPoint[] = (data?.revenue_series || []).map((pt: { date: string; hour?: string; revenue: number; expenses: number | null }) => {
    return {
      label: pt.hour || formatDay(pt.date, locale, shown === "12m" ? "month" : "short"),
      title: `${formatDay(pt.date, locale, shown === "12m" ? "month-year" : "full")}${pt.hour ? ` · ${pt.hour}` : ""}`,
      values: { revenue: pt.revenue, expenses: pt.expenses ?? 0 },
    };
  });
  const mix: { channel: string; amount: number }[] = data?.channel_mix || [];
  const reorder: any[] = data?.reorder_queue || [];
  const collections: any[] = data?.recent_collections || [];

  const totalMix = mix.reduce((acc, m) => acc + m.amount, 0);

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
        <div className="khmer-safe rounded-xl border border-danger/25 bg-danger-soft px-4 py-3 text-sm font-medium text-danger">{tr(error)}</div>
      ) : null}

      {/* KPI cards: only the figures this person may see */}
      <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-3 xl:grid-cols-5">
        {kpis.net_sales_usd != null ? (
          <StatCard
            label="Net sales today"
            value={formatUSD(kpis.net_sales_usd || 0)}
            subvalue={formatKHR((kpis.net_sales_usd || 0) * fxRate)}
            icon={Wallet}
            tone="success"
          />
        ) : null}
        {kpis.settled_checks != null ? (
          <StatCard
            label="Settled checks"
            value={kpis.settled_checks ?? 0}
            subvalue="Paid today"
            icon={Coffee}
            tone="primary"
          />
        ) : null}
        {kpis.active_kds_tickets != null ? (
          <StatCard
            label="Kitchen tickets"
            value={kpis.active_kds_tickets ?? 0}
            subvalue="Waiting or in preparation"
            icon={ChefHat}
            tone="info"
          />
        ) : null}
        {kpis.seated_tables != null ? (
          <StatCard
            label="Seated tables"
            value={kpis.seated_tables ?? 0}
            subvalue="Guests now at a table"
            icon={UtensilsCrossed}
            tone="primary"
          />
        ) : null}
        {kpis.low_stock_count != null ? (
          <StatCard
            label="Low stock"
            value={kpis.low_stock_count ?? 0}
            subvalue="At or below the minimum"
            icon={AlertTriangle}
            tone={(kpis.low_stock_count ?? 0) > 0 ? "warning" : "success"}
          />
        ) : null}
      </div>

      {/* Sales over the chosen period */}
      {totals ? (
        <div className={`space-y-3 transition-opacity ${busy ? "opacity-60" : ""}`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="khmer-safe text-lg font-semibold tracking-tight text-foreground">{tr("Sales performance")}</h2>
            <div role="group" aria-label={tr("Period")} className="flex rounded-lg border border-border bg-muted/50 p-0.5">
              {PERIODS.map((p) => (
                <button
                  key={p.id}
                  type="button"
                  aria-pressed={period === p.id}
                  onClick={() => setPeriod(p.id)}
                  className={`khmer-safe rounded-md px-3 py-1 text-xs font-medium transition-colors ${
                    period === p.id ? "bg-card text-foreground shadow-sm ring-1 ring-border" : "text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {tr(p.label)}
                </button>
              ))}
            </div>
          </div>
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-3">
            <Section
              title={canViewCost ? "Revenue and cost" : "Revenue"}
              description={{ today: "By hour", "7d": "By trading day", "30d": "By trading day", "12m": "By month" }[shown]}
              className="xl:col-span-2"
              actions={
                <Button variant="ghost" size="xs" aria-pressed={asTable} onClick={() => setAsTable((v) => !v)}>
                  {asTable ? <AreaChartIcon className="size-3.5" /> : <Table2 className="size-3.5" />}
                  {tr(asTable ? "Show chart" : "Show table")}
                </Button>
              }
            >
              <dl className="mb-4 flex flex-wrap gap-x-8 gap-y-3">
                {chartSeries.map((s) => (
                  <div key={s.key}>
                    <dt className="khmer-safe flex items-center gap-2 text-xs text-muted-foreground">
                      <span className="size-2.5 rounded-sm" style={{ background: s.color }} />
                      {s.name}
                    </dt>
                    <dd className="mt-0.5 flex items-baseline gap-2 text-xl font-semibold tracking-tight text-foreground">
                      {formatUSD(totals[s.key])}
                      {s.key === "revenue" && totals.revenue_change_pct != null ? (
                        <span
                          data-tip={tr(shown === "today" ? "Compared with yesterday up to this time" : "Complete days, compared with the period before")}
                          className={`inline-flex items-center gap-0.5 text-xs font-medium tracking-normal ${totals.revenue_change_pct >= 0 ? "text-success" : "text-danger"}`}
                        >
                          {totals.revenue_change_pct >= 0 ? <ArrowUpRight className="size-3.5" /> : <ArrowDownRight className="size-3.5" />}
                          {Math.abs(totals.revenue_change_pct)}%
                          <span className="khmer-safe font-normal text-muted-foreground">{tr(shown === "today" ? "vs yesterday by now" : "vs previous period")}</span>
                        </span>
                      ) : null}
                    </dd>
                  </div>
                ))}
                {canViewCost && totals.revenue > 0 ? (
                  <div>
                    <dt className="khmer-safe text-xs text-muted-foreground">{tr("Margin")}</dt>
                    <dd className="mt-0.5 text-xl font-semibold tracking-tight text-foreground">
                      {Math.round(((totals.revenue - totals.expenses) / totals.revenue) * 100)}%
                    </dd>
                  </div>
                ) : null}
              </dl>
              {asTable ? (
                <div className="scrollbar-thin h-[280px] overflow-auto rounded-lg border border-border">
                  <table className="w-full text-sm">
                    <thead className="sticky top-0 bg-card">
                      <tr>
                        <Th>{shown === "12m" ? "Month" : shown === "today" ? "Hour" : "Trading day"}</Th>
                        {chartSeries.map((s) => (
                          <Th key={s.key} align="right">
                            {s.name}
                          </Th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {[...points].reverse().map((p) => (
                        <tr key={p.title}>
                          <td className="khmer-safe px-4 py-2">{p.title}</td>
                          {chartSeries.map((s) => (
                            <td key={s.key} className="tabular-nums px-4 py-2 text-right">
                              {formatUSD(p.values[s.key])}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <AreaChart
                  points={points}
                  series={chartSeries}
                  format={formatUSD}
                  formatAxis={(v) => `$${v.toLocaleString("en-US")}`}
                  lastIsRunning
                  ariaLabel={tr("Sales chart. Use the left and right arrow keys to read each point.")}
                />
              )}
            </Section>

            <Section
              title="Sales by channel"
              description="Settled checks, tax and service included"
              actions={
                can("RPT", "view") ? (
                  <Button variant="ghost" size="xs" onClick={() => router.push("/reports")}>
                    <FileBarChart2 className="size-3.5" />
                    {tr("Reports")}
                  </Button>
                ) : null
              }
            >
              <p className="text-xl font-semibold tracking-tight text-foreground">{formatUSD(totalMix)}</p>
              <ul className="mt-5 space-y-5">
                {mix.map((m) => {
                  const pct = totalMix > 0 ? Math.round((m.amount / totalMix) * 100) : 0;
                  return (
                    <li key={m.channel}>
                      <div className="flex items-baseline justify-between gap-2 text-sm">
                        <span className="khmer-safe font-medium text-foreground">{tr(CHANNEL_NAMES[m.channel] || m.channel)}</span>
                        <span className="tabular-nums text-foreground">
                          {formatUSD(m.amount)} <span className="inline-block w-10 text-right text-xs text-muted-foreground">{pct}%</span>
                        </span>
                      </div>
                      <div className="mt-2 h-2 overflow-hidden rounded-full bg-muted">
                        <div className="h-full rounded-full transition-[width]" style={{ width: `${Math.max(0, pct)}%`, background: "var(--series-1)" }} />
                      </div>
                    </li>
                  );
                })}
              </ul>
              <div className="mt-6 flex items-center justify-between gap-2 border-t border-border pt-4 text-sm">
                <span className="khmer-safe text-muted-foreground">{tr("Public Pickup Screen")}</span>
                <Button variant="outline" size="xs" onClick={() => router.push("/pickup-board")}>
                  <ShoppingBag className="size-3.5" />
                  {tr("Open Board")}
                </Button>
              </div>
            </Section>
          </div>
        </div>
      ) : null}

      {/* Bottom Row: Low-Stock Reorder Queue + Recent Collections */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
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
                    collections.slice(0, 6).map((rcp) => (
                      <tr key={rcp.id} className="hover:bg-muted/40">
                        <td className="px-4 py-3 font-mono text-xs font-semibold text-foreground">{rcp.receipt_no}</td>
                        <td className="khmer-safe px-4 py-3 text-xs text-muted-foreground">
                          {rcp.snapshot?.pickup_no || "—"} · {tr(CHANNEL_NAMES[rcp.snapshot?.channel] || "Takeaway")}
                        </td>
                        <td className="tabular-nums px-4 py-3 text-right font-semibold text-foreground">
                          {formatUSD(rcp.snapshot?.total || 0)}
                        </td>
                        <td className="px-4 py-3">
                          <Badge tone="success" dot>
                            Settled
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
