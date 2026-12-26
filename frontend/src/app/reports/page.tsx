"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import { BookOpen, Download, FileBarChart2, FileSpreadsheet, Play } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { Badge, Button, FieldLabel, Input, PageHeader, Section, StatCard, TableEmpty, Th } from "@/components/ui";
import { CHANNEL_NAMES } from "@/lib/i18n";
import { apiFetch, downloadFile, formatUSD } from "@/lib/api";

/** Report columns that hold money; the rest are counts, quantities or percentages. */
const MONEY = /sales|total|refund|service|tax|gross|^net$|proceeds|fees|revenue|cost|contribution|margin$|applied|captured|expected|counted|variance|float|discount|amount|value/;
const COUNTS = /units|items|points|remakes|movements/;

function isNumberColumn(rows: any[] | undefined, col: string): boolean {
  const first = rows?.find((r) => r[col] !== null && r[col] !== undefined);
  return typeof first?.[col] === "number";
}

function formatFigure(col: string, value: number, currency?: string): string {
  if (currency && MONEY.test(col) && !COUNTS.test(col)) {
    const digits = currency === "KHR" ? 0 : 2;
    return value.toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
  }
  return `${value.toLocaleString("en-US", { maximumFractionDigits: 4 })}${col.endsWith("_pct") ? "%" : ""}`;
}

export default function ReportsAndJournalWorkspacePage() {
  const { user, activeOutlet, canViewCost, tr } = useAuth();

  const [mode, setMode] = useState<"explorer" | "journal">("explorer");
  const [catalog, setCatalog] = useState<any[]>([]);
  const [domainFilter, setDomainFilter] = useState("ALL");
  const [search, setSearch] = useState("");
  const [selectedCode, setSelectedCode] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [reportResult, setReportResult] = useState<any | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  // Double-entry Journal
  const [journals, setJournals] = useState<any[]>([]);
  const [trialBalance, setTrialBalance] = useState<Record<string, any>>({});

  const loadCatalogAndJournal = useCallback(async () => {
    const [catRes, jRes] = await Promise.all([
      apiFetch("/reports/catalog"),
      apiFetch("/journals?page_size=100").catch(() => ({ items: [], trial_balance: {} })),
    ]);
    const reports: any[] = catRes?.data?.reports || [];
    setCatalog(reports);
    setJournals(jRes?.items || []);
    setTrialBalance(jRes?.trial_balance || {});
    return reports;
  }, []);

  const runSelectedReport = useCallback(
    async (code: string) => {
      if (!code) return;
      setBusy(true);
      setError("");
      try {
        const res = await apiFetch("/report-runs/run", {
          method: "POST",
          body: JSON.stringify({
            report_code: code,
            outlet_id: activeOutlet?.id,
            date_from: dateFrom || undefined,
            date_to: dateTo || undefined,
          }),
        });
        setReportResult(res?.data?.snapshot || null);
      } catch (err: any) {
        setReportResult(null);
        setError(err?.message || "The report could not be run");
      } finally {
        setBusy(false);
      }
    },
    [activeOutlet?.id, dateFrom, dateTo]
  );

  useEffect(() => {
    if (!user) return;
    loadCatalogAndJournal()
      .then((reports) => {
        const code = reports.some((r) => r.code === selectedCode) ? selectedCode : reports[0]?.code || "";
        setSelectedCode(code);
        return runSelectedReport(code);
      })
      .catch((err: any) => setError(err?.message || "The report list could not be loaded"));
  }, [user, activeOutlet?.id, loadCatalogAndJournal]);

  const domains = useMemo(() => {
    const s = new Set<string>(["ALL"]);
    catalog.forEach((r) => s.add(r.domain));
    return Array.from(s);
  }, [catalog]);

  const filteredReports = useMemo(() => {
    return catalog.filter((r) => {
      if (domainFilter !== "ALL" && r.domain !== domainFilter) return false;
      if (search.trim()) {
        const q = search.toLowerCase();
        return r.code.toLowerCase().includes(q) || r.title.toLowerCase().includes(q);
      }
      return true;
    });
  }, [catalog, domainFilter, search]);

  const usdTb = trialBalance["USD"] || { total_debit: 0, total_credit: 0, balanced: true };

  const buildExportUrl = (fmt: "pdf" | "xlsx") => {
    const qs = new URLSearchParams({ format: fmt });
    if (activeOutlet?.id) qs.set("outlet_id", activeOutlet.id);
    if (dateFrom) qs.set("date_from", dateFrom);
    if (dateTo) qs.set("date_to", dateTo);
    return `/reports/${selectedCode}/export?${qs.toString()}`;
  };

  const exportReport = async (fmt: "pdf" | "xlsx") => {
    setError("");
    try {
      await downloadFile(buildExportUrl(fmt), `${selectedCode.toLowerCase()}.${fmt}`);
    } catch (err: any) {
      setError(err?.message || "The export was refused");
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        icon={FileBarChart2}
        title="Reports & General Ledger"
        subtitle="Operational, sales, inventory, and financial reports with PDF/Excel export and balanced double-entry accounting"
        badge={
          <Badge tone={canViewCost ? "success" : "info"}>
            {canViewCost ? "Cost & Margin Included" : "Sales View"}
          </Badge>
        }
        action={
          <div className="inline-flex rounded-lg border border-border bg-card p-1">
            <button
              type="button"
              onClick={() => setMode("explorer")}
              className={`khmer-safe rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                mode === "explorer" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
              }`}
            >
              {tr("Business Reports")}
            </button>
            <button
              type="button"
              onClick={() => setMode("journal")}
              className={`khmer-safe rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                mode === "journal" ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:text-foreground"
              }`}
            >
              {tr("General Ledger")}
            </button>
          </div>
        }
      />

      {error ? (
        <div className="khmer-safe rounded-xl border border-danger/25 bg-danger-soft px-4 py-3 text-sm font-medium text-danger">{tr(error)}</div>
      ) : null}

      {mode === "explorer" ? (
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
          {/* Left Report Selector */}
          <div className="space-y-4 xl:col-span-4">
            <Section title="Report Library" description="Browse by operational area">
              <div className="space-y-3">
                <Input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search sales, inventory, shifts, loyalty..."
                />
                <div className="flex flex-wrap gap-1.5">
                  {domains.map((dom) => (
                    <button
                      key={dom}
                      type="button"
                      onClick={() => setDomainFilter(dom)}
                      className={`khmer-safe rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                        domainFilter === dom
                          ? "border-primary bg-accent text-primary"
                          : "border-border text-muted-foreground hover:text-foreground"
                      }`}
                    >
                      {tr(dom)}
                    </button>
                  ))}
                </div>
                <div className="max-h-[460px] space-y-1.5 overflow-y-auto pr-1">
                  {filteredReports.map((r) => {
                    const active = selectedCode === r.code;
                    return (
                      <button
                        key={r.code}
                        type="button"
                        onClick={() => {
                          setSelectedCode(r.code);
                          runSelectedReport(r.code);
                        }}
                        className={`flex w-full items-center justify-between rounded-lg border p-3 text-left transition-colors ${
                          active
                            ? "border-primary bg-accent text-primary"
                            : "border-border bg-card text-foreground hover:bg-muted"
                        }`}
                      >
                        <div className="min-w-0">
                          <p className="khmer-safe truncate text-sm font-semibold">{tr(r.title)}</p>
                          <p className="khmer-safe text-[11px] text-muted-foreground">{tr(r.domain)}</p>
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>
            </Section>
          </div>

          {/* Right Report Execution & Output Table */}
          <div className="space-y-4 xl:col-span-8">
            <Section
              title={reportResult ? tr(reportResult.title) : "Report Preview"}
              description={
                reportResult
                  ? `Outlets: ${(reportResult.scoped_outlets || []).join(", ")} · Generated ${new Date(reportResult.cutoff_at).toLocaleString()}`
                  : "Choose a date range and run report"
              }
              actions={
                <div className="flex flex-wrap items-center gap-2">
                  <Button size="sm" onClick={() => runSelectedReport(selectedCode)} disabled={busy}>
                    <Play className="h-3.5 w-3.5" />
                    {tr("Run Report")}
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={!selectedCode}
                    onClick={() => exportReport("pdf")}
                  >
                    <Download className="h-3.5 w-3.5" />
                    {tr("A4 PDF")}
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={!selectedCode}
                    onClick={() => exportReport("xlsx")}
                  >
                    <FileSpreadsheet className="h-3.5 w-3.5" />
                    {tr("Excel (.xlsx)")}
                  </Button>
                </div>
              }
            >
              <div className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <FieldLabel>Trading Date From</FieldLabel>
                  <Input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
                </div>
                <div>
                  <FieldLabel>Trading Date To</FieldLabel>
                  <Input type="date" value={dateTo} onChange={(e) => setDateTo(e.target.value)} />
                </div>
              </div>

              <div className="overflow-x-auto rounded-lg border border-border">
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr>
                      {(reportResult?.columns || ["Status"]).map((col: string) => (
                        <Th key={col} align={isNumberColumn(reportResult?.rows, col) ? "right" : "left"}>
                          {col.replace(/_/g, " ")}
                        </Th>
                      ))}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {!reportResult?.rows || reportResult.rows.length === 0 ? (
                      <TableEmpty
                        message={reportResult ? "No records in selected date window" : "Loading..."}
                        colSpan={Math.max(1, reportResult?.columns?.length || 1)}
                      />
                    ) : (
                      reportResult.rows.map((row: any, idx: number) => (
                        <tr key={idx} className="hover:bg-muted/40">
                          {(reportResult.columns || []).map((col: string) => {
                            const val = row[col];
                            const isNum = typeof val === "number";
                            return (
                              <td
                                key={col}
                                className={`px-4 py-2.5 text-xs ${
                                  isNum ? "tabular-nums text-right font-medium text-foreground" : "khmer-safe text-foreground"
                                } ${/^\d{4}-\d{2}-\d{2}/.test(String(val)) ? "whitespace-nowrap" : ""
                                }`}
                              >
                                {typeof val === "boolean"
                                  ? tr(val ? "Yes" : "No")
                                  : typeof val === "object" && val !== null
                                  ? JSON.stringify(val)
                                  : isNum
                                  ? formatFigure(col, val, row.currency)
                                  : tr(CHANNEL_NAMES[val] || String(val ?? "—"))}
                              </td>
                            );
                          })}
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </Section>
          </div>
        </div>
      ) : (
        /* Double-Entry Journal & Trial Balance Mode (FR-127, FR-128, Appendix F) */
        <div className="space-y-5">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <StatCard
              label="Total USD Debits (DR)"
              value={formatUSD(usdTb.total_debit)}
              icon={BookOpen}
              tone="primary"
            />
            <StatCard
              label="Total USD Credits (CR)"
              value={formatUSD(usdTb.total_credit)}
              icon={BookOpen}
              tone="info"
            />
            <StatCard
              label="Ledger Balance Status"
              value={usdTb.balanced ? "BALANCED" : "UNBALANCED"}
              subvalue="Debits equal credits across all accounts"
              icon={BookOpen}
              tone={usdTb.balanced ? "success" : "danger"}
            />
          </div>

          <Section
            title="General Ledger Journal Entries"
            description="Cash, KHQR clearing, partner receivables, inventory, supplier payables, menu revenue, food cost, and waste"
            flush
            actions={
              <Badge tone={usdTb.balanced ? "success" : "danger"} dot>
                {usdTb.balanced ? "BALANCED" : "OUT OF BALANCE"}
              </Badge>
            }
          >
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr>
                    <Th>Posting Date</Th>
                    <Th>Event Ref</Th>
                    <Th>Account</Th>
                    <Th>Description</Th>
                    <Th align="right">Debit (DR)</Th>
                    <Th align="right">Credit (CR)</Th>
                    <Th>Currency</Th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {journals.length === 0 ? (
                    <TableEmpty message="No accounting journal entries posted yet" colSpan={7} />
                  ) : (
                    journals.map((j) => (
                      <tr key={j.id} className="hover:bg-muted/40">
                        <td className="tabular-nums whitespace-nowrap px-4 py-2.5 text-xs">{j.posting_date}</td>
                        <td className="px-4 py-2.5 font-mono text-xs font-semibold text-primary">{j.event_ref}</td>
                        <td className="khmer-safe px-4 py-2.5 text-xs font-semibold">
                          {j.account_code} · {j.account_name}
                        </td>
                        <td className="khmer-safe px-4 py-2.5 text-xs text-muted-foreground">{j.description}</td>
                        <td className="tabular-nums px-4 py-2.5 text-right font-semibold">
                          {Number(j.debit) > 0 ? formatUSD(j.debit) : "—"}
                        </td>
                        <td className="tabular-nums px-4 py-2.5 text-right font-semibold">
                          {Number(j.credit) > 0 ? formatUSD(j.credit) : "—"}
                        </td>
                        <td className="px-4 py-2.5 text-xs font-medium">{j.currency}</td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </Section>
        </div>
      )}
    </div>
  );
}
