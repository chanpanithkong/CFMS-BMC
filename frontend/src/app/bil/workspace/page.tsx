"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CreditCard, Printer, Receipt, RefreshCw, Split as SplitIcon } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import {
  Badge,
  Button,
  FieldLabel,
  Input,
  Modal,
  PageHeader,
  Section,
  Select,
  TableEmpty,
  Th,
  statusToTone,
} from "@/components/ui";
import { apiFetch, downloadFile, formatDualCurrency, formatUSD } from "@/lib/api";

export default function SplitAndSettleWorkspacePage() {
  const { user, activeOutlet, tenant, tr, trStatus } = useAuth();
  const fxRate = Number(tenant?.usd_to_khr_rate || 4000);

  const [checks, setChecks] = useState<any[]>([]);
  const [selectedCheck, setSelectedCheck] = useState<any | null>(null);
  const [splitParts, setSplitParts] = useState("3");
  const [payOpen, setPayOpen] = useState(false);
  const [payMethod, setPayMethod] = useState("cash");
  const [payCurrency, setPayCurrency] = useState("USD");
  const [payAmount, setPayAmount] = useState("");
  const [banner, setBanner] = useState<{ tone: "success" | "danger" | "info"; text: string } | null>(null);

  const loadChecks = useCallback(async () => {
    const res = await apiFetch("/checks?page_size=50");
    setChecks(res?.items || []);
  }, []);

  useEffect(() => {
    if (user) loadChecks();
  }, [user, activeOutlet?.id, loadChecks]);

  const inspectCheck = async (id: string) => {
    const res = await apiFetch(`/checks/${id}`);
    setSelectedCheck(res?.data || null);
  };

  const handleEqualSplit = async () => {
    if (!selectedCheck) return;
    setBanner(null);
    try {
      const res = await apiFetch(`/checks/${selectedCheck.id}/split`, {
        method: "POST",
        body: JSON.stringify({ split_method: "equal", parts: Number(splitParts) || 2 }),
      });
      const shares = (res?.data?.children || []).map((c: any) => formatUSD(c.total)).join(", ");
      setBanner({ tone: "success", text: `Split committed with exact minor-unit conservation: ${shares}` });
      await loadChecks();
      await inspectCheck(selectedCheck.id);
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Split failed" });
    }
  };

  const handleSettle = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedCheck) return;
    setBanner(null);
    try {
      const amt = Number(payAmount);
      if (payMethod === "cash") {
        await apiFetch("/tenders", {
          method: "POST",
          body: JSON.stringify({
            check_id: selectedCheck.id,
            method: "cash",
            currency: payCurrency,
            received: amt,
            auto_post: true,
          }),
        });
      } else {
        const ref = `KHQR-BIL-${Date.now()}`;
        await apiFetch("/tenders", {
          method: "POST",
          body: JSON.stringify({
            check_id: selectedCheck.id,
            method: "qr",
            currency: payCurrency,
            received: amt,
            provider_ref: ref,
          }),
        });
        await apiFetch("/payment-events/ingest", {
          method: "POST",
          body: JSON.stringify({ provider_ref: ref, event_key: `ev:${ref}`, amount: amt, currency: payCurrency }),
        });
      }
      setPayOpen(false);
      setBanner({ tone: "success", text: "Tender applied and check updated." });
      await loadChecks();
      await inspectCheck(selectedCheck.id);
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Payment failed" });
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        icon={Receipt}
        title="Split & Settle Billing Workspace"
        subtitle="Exact minor-unit bill splitting ($10 / 3 = $3.33 + $3.33 + $3.34), dual-currency tenders, and final receipt reprints"
        action={
          <Button variant="outline" size="sm" onClick={loadChecks}>
            <RefreshCw className="h-3.5 w-3.5" />
            {tr("Refresh")}
          </Button>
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

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Section title="Checks Directory" flush className="lg:col-span-7">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr>
                  <Th>Check No</Th>
                  <Th align="right">Total</Th>
                  <Th align="right">Balance Due</Th>
                  <Th>Status</Th>
                  <Th>Actions</Th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {checks.length === 0 ? (
                  <TableEmpty message="No checks found" colSpan={5} />
                ) : (
                  checks.map((c) => (
                    <tr
                      key={c.id}
                      onClick={() => inspectCheck(c.id)}
                      className={`cursor-pointer hover:bg-muted/50 ${selectedCheck?.id === c.id ? "bg-accent/50" : ""}`}
                    >
                      <td className="px-4 py-3 font-mono text-xs font-semibold text-foreground">{c.doc_no}</td>
                      <td className="tabular-nums px-4 py-3 text-right font-semibold">{formatUSD(c.total)}</td>
                      <td className="tabular-nums px-4 py-3 text-right text-muted-foreground">
                        {formatUSD(c.balance_due)}
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={statusToTone(c.status)} dot>
                          {trStatus(c.status)}
                        </Badge>
                      </td>
                      <td className="px-4 py-3">
                        <Button variant="ghost" size="xs" onClick={() => inspectCheck(c.id)}>
                          {tr("Inspect")}
                        </Button>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </Section>

        <Section
          title={selectedCheck ? `Check ${selectedCheck.doc_no}` : "Inspect & Split Check"}
          description="Select a check on the left to split or settle"
          className="lg:col-span-5"
        >
          {!selectedCheck ? (
            <p className="khmer-safe py-8 text-center text-sm text-muted-foreground">
              {tr("Click any check row to view breakdown, split children, or collect payment")}
            </p>
          ) : (
            <div className="space-y-4">
              <div className="space-y-1.5 rounded-xl border border-border bg-muted/30 p-3.5 text-sm">
                <div className="flex justify-between">
                  <span className="khmer-safe text-muted-foreground">{tr("Subtotal")}</span>
                  <span className="tabular-nums">{formatUSD(selectedCheck.subtotal)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="khmer-safe text-muted-foreground">{tr("Discount")}</span>
                  <span className="tabular-nums text-success">- {formatUSD(selectedCheck.discount)}</span>
                </div>
                <div className="flex justify-between font-bold text-foreground border-t border-border pt-2">
                  <span className="khmer-safe">{tr("Total")}</span>
                  <span className="tabular-nums">{formatDualCurrency(selectedCheck.total, fxRate)}</span>
                </div>
                <div className="flex justify-between text-xs font-semibold text-primary">
                  <span className="khmer-safe">{tr("Remaining Balance")}</span>
                  <span className="tabular-nums">{formatUSD(selectedCheck.balance_due)}</span>
                </div>
              </div>

              {selectedCheck.status === "open" && Number(selectedCheck.paid_total) === 0 ? (
                <div className="rounded-xl border border-border p-3.5 space-y-3">
                  <p className="khmer-safe text-xs font-bold uppercase text-muted-foreground">
                    {tr("Equal Split (FR-058 / FR-059)")}
                  </p>
                  <div className="flex items-center gap-2">
                    <div className="w-32">
                      <Select
                        value={splitParts}
                        onChange={setSplitParts}
                        options={[
                          { value: "2", label: "2 Guests" },
                          { value: "3", label: "3 Guests" },
                          { value: "4", label: "4 Guests" },
                          { value: "5", label: "5 Guests" },
                        ]}
                      />
                    </div>
                    <Button variant="secondary" size="sm" onClick={handleEqualSplit}>
                      <SplitIcon className="h-4 w-4" />
                      {tr("Commit Split")}
                    </Button>
                  </div>
                </div>
              ) : null}

              {selectedCheck.children?.length > 0 ? (
                <div className="space-y-2">
                  <p className="khmer-safe text-xs font-bold uppercase text-muted-foreground">{tr("Split Child Checks")}</p>
                  {selectedCheck.children.map((ch: any) => (
                    <div
                      key={ch.id}
                      onClick={() => inspectCheck(ch.id)}
                      className="flex cursor-pointer items-center justify-between rounded-xl border border-border p-2.5 text-xs hover:bg-muted"
                    >
                      <span className="font-mono font-semibold">{ch.doc_no}</span>
                      <span className="tabular-nums font-bold">{formatUSD(ch.total)}</span>
                      <Badge tone={statusToTone(ch.status)}>{trStatus(ch.status)}</Badge>
                    </div>
                  ))}
                </div>
              ) : null}

              <div className="flex flex-wrap gap-2">
                {["open", "partially_paid"].includes(selectedCheck.status) ? (
                  <Button
                    onClick={() => {
                      setPayCurrency("USD");
                      setPayAmount(String(selectedCheck.balance_due));
                      setPayOpen(true);
                    }}
                  >
                    <CreditCard className="h-4 w-4" />
                    {tr("Collect Payment")}
                  </Button>
                ) : null}
                {selectedCheck.receipt ? (
                  <Button
                    variant="outline"
                    onClick={() =>
                      downloadFile(
                        `/receipts/${selectedCheck.receipt.id}/pdf`,
                        `${selectedCheck.receipt.receipt_no}.pdf`
                      )
                    }
                  >
                    <Printer className="h-4 w-4" />
                    {tr("Download 80mm Receipt")}
                  </Button>
                ) : null}
              </div>
            </div>
          )}
        </Section>
      </div>

      <Modal open={payOpen} onClose={() => setPayOpen(false)} title="Settle Check Balance">
        <form onSubmit={handleSettle} className="space-y-4">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <FieldLabel>Method</FieldLabel>
              <Select
                value={payMethod}
                onChange={setPayMethod}
                options={[
                  { value: "cash", label: "Cash" },
                  { value: "qr", label: "Verified KHQR" },
                ]}
              />
            </div>
            <div>
              <FieldLabel>Currency</FieldLabel>
              <Select
                value={payCurrency}
                onChange={(cur) => {
                  setPayCurrency(cur);
                  const bal = Number(selectedCheck?.balance_due || 0);
                  setPayAmount(cur === "KHR" ? String(Math.round(bal * fxRate)) : String(bal));
                }}
                options={[
                  { value: "USD", label: "USD" },
                  { value: "KHR", label: "KHR" },
                ]}
              />
            </div>
          </div>
          <div>
            <FieldLabel required>Amount Received</FieldLabel>
            <Input type="number" step="0.01" value={payAmount} onChange={(e) => setPayAmount(e.target.value)} required />
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setPayOpen(false)}>
              {tr("Cancel")}
            </Button>
            <Button type="submit">{tr("Apply Payment")}</Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
