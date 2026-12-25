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
import { apiFetch, confirmTestPayment, downloadFile, formatDualCurrency, formatUSD } from "@/lib/api";

export default function SplitAndSettleWorkspacePage() {
  const { user, activeOutlet, tenant, tr, trStatus } = useAuth();
  const fxRate = Number(tenant?.usd_to_khr_rate || 4000);

  const [checks, setChecks] = useState<any[]>([]);
  const [selectedCheck, setSelectedCheck] = useState<any | null>(null);
  const [splitMethod, setSplitMethod] = useState("equal");
  const [splitParts, setSplitParts] = useState("3");
  const [shareAmounts, setShareAmounts] = useState<string[]>([]);
  const [shareItems, setShareItems] = useState<Record<string, string>[]>([]);
  const [itemNames, setItemNames] = useState<Record<string, string>>({});
  const [dineIn, setDineIn] = useState(false);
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
    const order = res?.data?.order_id ? await apiFetch(`/orders/${res.data.order_id}`).catch(() => null) : null;
    setItemNames(Object.fromEntries((order?.data?.lines || []).map((l: any) => [l.id, l.item_label])));
    setDineIn(Boolean(order?.data?.session_id));
    chooseSplit("equal", "3");
    setSelectedCheck(res?.data || null);
  };

  // The last share always takes whatever the others leave, so nothing is missed or counted twice.
  const chooseSplit = (method: string, parts = splitParts) => {
    const count = Math.max(2, Number(parts) || 2);
    setSplitMethod(method);
    setSplitParts(String(count));
    setShareAmounts(Array(count - 1).fill(""));
    setShareItems(Array.from({ length: count - 1 }, () => ({})));
  };

  const amountLeft = Math.round((Number(selectedCheck?.total || 0) - shareAmounts.reduce((sum, a) => sum + (Number(a) || 0), 0)) * 100) / 100;
  const quantityLeft = (line: any) => Number(line.quantity) - shareItems.reduce((sum, share) => sum + (Number(share[line.line_id]) || 0), 0);
  const splitReady =
    splitMethod === "by_amount"
      ? amountLeft > 0 && shareAmounts.every((a) => Number(a) > 0)
      : splitMethod === "by_item"
        ? (selectedCheck?.check_lines || []).every((l: any) => quantityLeft(l) >= 0) &&
          shareItems.every((share) => Object.values(share).some((q) => Number(q) > 0))
        : true;

  const handleSplit = async () => {
    if (!selectedCheck) return;
    setBanner(null);
    const body: Record<string, any> = { split_method: splitMethod };
    if (splitMethod === "equal") body.parts = Number(splitParts);
    if (splitMethod === "by_amount") body.amounts = [...shareAmounts, amountLeft.toFixed(2)];
    if (splitMethod === "by_item") {
      body.groups = shareItems.map((share) =>
        Object.entries(share)
          .filter(([, q]) => Number(q) > 0)
          .map(([line_id, quantity]) => ({ line_id, quantity }))
      );
    }
    try {
      const res = await apiFetch(`/checks/${selectedCheck.id}/split`, { method: "POST", body: JSON.stringify(body) });
      const shares = (res?.data?.children || []).map((c: any) => formatUSD(c.total)).join(", ");
      setBanner({ tone: "success", text: `${tr("Bill split into")}: ${shares}` });
      await loadChecks();
      await inspectCheck(selectedCheck.id);
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || tr("Split failed") });
    }
  };

  const handleSettle = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedCheck) return;
    setBanner(null);
    try {
      const amt = Number(payAmount);
      let confirmed = true;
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
        const tender = await apiFetch("/tenders", {
          method: "POST",
          body: JSON.stringify({
            check_id: selectedCheck.id,
            method: "qr",
            currency: payCurrency,
            received: amt,
          }),
        });
        confirmed = await confirmTestPayment(tender.data.id);
      }
      setPayOpen(false);
      setBanner(
        confirmed
          ? { tone: "success", text: tr("Tender applied and check updated.") }
          : { tone: "info", text: tr("QR payment requested. The check is settled when the provider confirms, or when a supervisor verifies the reference.") }
      );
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
        title="Billing, Split & Settlement"
        subtitle="Split open guest checks, collect dual-currency USD or KHR payments, and reprint receipts"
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
                  <p className="khmer-safe text-xs font-bold uppercase text-muted-foreground">{tr("Split Bill")}</p>
                  <div className="flex flex-wrap items-center gap-2">
                    <div className="min-w-[11rem] flex-1">
                      <Select
                        value={splitMethod}
                        onChange={(v) => chooseSplit(v)}
                        options={[
                          { value: "equal", label: tr("Equal shares") },
                          { value: "by_item", label: tr("By item") },
                          { value: "by_amount", label: tr("By amount") },
                          ...(dineIn ? [{ value: "by_seat", label: tr("By guest seat") }] : []),
                        ]}
                      />
                    </div>
                    {splitMethod !== "by_seat" ? (
                      <div className="w-32">
                        <Select
                          value={splitParts}
                          onChange={(v) => chooseSplit(splitMethod, v)}
                          options={["2", "3", "4", "5"].map((n) => ({ value: n, label: `${n} ${tr("Guests")}` }))}
                        />
                      </div>
                    ) : null}
                  </div>

                  {splitMethod === "by_amount" ? (
                    <div className="space-y-2">
                      {shareAmounts.map((amount, i) => (
                        <label key={i} className="flex items-center justify-between gap-3 text-sm">
                          <span className="khmer-safe">{`${tr("Share")} ${i + 1} (USD)`}</span>
                          <Input
                            type="number"
                            min="0.01"
                            step="0.01"
                            className="!w-32"
                            value={amount}
                            onChange={(e) => setShareAmounts((prev) => prev.map((a, k) => (k === i ? e.target.value : a)))}
                          />
                        </label>
                      ))}
                      <p className={`flex justify-between text-sm font-semibold ${amountLeft > 0 ? "" : "text-destructive"}`}>
                        <span className="khmer-safe">{`${tr("Share")} ${splitParts} · ${tr("the rest")}`}</span>
                        <span className="tabular-nums">{formatUSD(amountLeft)}</span>
                      </p>
                    </div>
                  ) : null}

                  {splitMethod === "by_item" ? (
                    <div className="space-y-3">
                      {(selectedCheck.check_lines || []).map((line: any) => (
                        <div key={line.id} className="space-y-1.5 border-t border-border pt-2 text-sm">
                          <p className="flex justify-between gap-2 font-medium">
                            <span>{`${Number(line.quantity)}× ${itemNames[line.line_id] || line.line_id.slice(0, 8)}`}</span>
                            <span className="tabular-nums">{formatUSD(line.net)}</span>
                          </p>
                          <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                            {shareItems.map((share, i) => (
                              <label key={i} className="flex items-center gap-1.5">
                                <span className="khmer-safe">{`${tr("Share")} ${i + 1}`}</span>
                                <Input
                                  type="number"
                                  min="0"
                                  max={Number(line.quantity)}
                                  step="1"
                                  className="!w-16"
                                  value={share[line.line_id] || ""}
                                  onChange={(e) =>
                                    setShareItems((prev) => prev.map((s, k) => (k === i ? { ...s, [line.line_id]: e.target.value } : s)))
                                  }
                                />
                              </label>
                            ))}
                            <span className={`khmer-safe ${quantityLeft(line) < 0 ? "font-semibold text-destructive" : ""}`}>
                              {`${tr("Share")} ${splitParts} · ${tr("the rest")}: ${quantityLeft(line)}`}
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : null}

                  <Button variant="secondary" size="sm" onClick={handleSplit} disabled={!splitReady}>
                    <SplitIcon className="h-4 w-4" />
                    {tr("Commit Split")}
                  </Button>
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
                  { value: "qr", label: "KHQR" },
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
