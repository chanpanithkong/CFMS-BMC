"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Lock, Plus, RefreshCw, Wallet } from "lucide-react";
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
import { apiFetch, formatKHR, formatUSD } from "@/lib/api";

export default function CloseRegisterWorkspacePage() {
  const { user, activeOutlet, terminals, tr, trStatus } = useAuth();

  const [shifts, setShifts] = useState<any[]>([]);
  const [selectedShift, setSelectedShift] = useState<any | null>(null);
  const [openModal, setOpenModal] = useState(false);
  const [newTerminalId, setNewTerminalId] = useState("");
  const [newCurrency, setNewCurrency] = useState("USD");
  const [newFloat, setNewFloat] = useState("50.00");

  // Cash entry
  const [entryReason, setEntryReason] = useState("payout");
  const [entryAmount, setEntryAmount] = useState("5.00");

  // Count & Close
  const [countedCash, setCountedCash] = useState("");
  const [dispositionNote, setDispositionNote] = useState("");
  const [banner, setBanner] = useState<{ tone: "success" | "danger" | "info"; text: string } | null>(null);

  const outletTerminals = terminals.filter((t) => !activeOutlet || t.outlet_id === activeOutlet.id);

  const loadShifts = useCallback(async () => {
    const res = await apiFetch("/shifts?page_size=25");
    const list = res?.items || [];
    setShifts(list);
    if (list.length > 0) {
      const target = list.find((s: any) => s.status === "open") || list[0];
      const detail = await apiFetch(`/shifts/${target.id}`);
      setSelectedShift(detail?.data || null);
      setCountedCash(String(detail?.data?.expected_cash ?? 0));
    }
  }, []);

  useEffect(() => {
    if (user) loadShifts();
  }, [user, activeOutlet?.id, loadShifts]);

  const inspectShift = async (id: string) => {
    const detail = await apiFetch(`/shifts/${id}`);
    setSelectedShift(detail?.data || null);
    setCountedCash(String(detail?.data?.expected_cash ?? 0));
  };

  const handleStartShift = async (e: React.FormEvent) => {
    e.preventDefault();
    setBanner(null);
    try {
      await apiFetch("/shifts/start", {
        method: "POST",
        body: JSON.stringify({
          terminal_id: newTerminalId || outletTerminals[0]?.id,
          currency: newCurrency,
          float_amount: Number(newFloat),
        }),
      });
      setOpenModal(false);
      setBanner({ tone: "success", text: `Opened ${newCurrency} register drawer session.` });
      await loadShifts();
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Could not start shift" });
    }
  };

  const handleRecordCashEntry = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedShift) return;
    setBanner(null);
    try {
      await apiFetch("/cash-entries/record", {
        method: "POST",
        body: JSON.stringify({
          shift_id: selectedShift.id,
          reason_code: entryReason,
          signed_amount: Number(entryAmount),
        }),
      });
      setBanner({ tone: "info", text: "Physical cash movement posted to drawer." });
      await inspectShift(selectedShift.id);
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Could not record cash movement" });
    }
  };

  const handleCloseShift = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedShift) return;
    setBanner(null);
    try {
      await apiFetch(`/shifts/${selectedShift.id}/close`, {
        method: "POST",
        body: JSON.stringify({
          counted: Number(countedCash),
          disposition_note: dispositionNote.trim() || undefined,
        }),
      });
      setBanner({ tone: "success", text: `Shift ${selectedShift.doc_no} reconciled and closed.` });
      await loadShifts();
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Shift closure blocked" });
    }
  };

  const fmtAmt = (val: number, cur: string) => (cur === "KHR" ? formatKHR(val) : formatUSD(val));

  return (
    <div className="space-y-6">
      <PageHeader
        icon={Wallet}
        title="Register Shift & Cash Drawer Reconciliation"
        subtitle="Separate USD and KHR drawers (LOC-03), non-cash QR exclusion (FR-124), and supervisor shortage disposition (FR-126)"
        action={
          <>
            <Button variant="outline" size="sm" onClick={loadShifts}>
              <RefreshCw className="h-3.5 w-3.5" />
              {tr("Refresh")}
            </Button>
            <Button
              size="sm"
              onClick={() => {
                setNewTerminalId(outletTerminals[0]?.id || "");
                setOpenModal(true);
              }}
            >
              <Plus className="h-4 w-4" />
              {tr("Start Drawer Shift")}
            </Button>
          </>
        }
      />

      {banner ? (
        <div
          className={`khmer-safe rounded-2xl border px-4 py-3 text-sm font-medium ${
            banner.tone === "success"
              ? "border-success/25 bg-success-soft text-success"
              : banner.tone === "danger"
              ? "border-danger/25 bg-danger-soft text-danger"
              : "border-info/25 bg-info-soft text-info"
          }`}
        >
          {banner.text}
        </div>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <Section title="Register Shifts" flush className="lg:col-span-6">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr>
                  <Th>Shift No</Th>
                  <Th>Trading Date</Th>
                  <Th>Currency</Th>
                  <Th align="right">Float</Th>
                  <Th>Status</Th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {shifts.length === 0 ? (
                  <TableEmpty message="No shifts found" colSpan={5} />
                ) : (
                  shifts.map((s) => (
                    <tr
                      key={s.id}
                      onClick={() => inspectShift(s.id)}
                      className={`cursor-pointer hover:bg-muted/50 ${selectedShift?.id === s.id ? "bg-accent/50" : ""}`}
                    >
                      <td className="px-4 py-3 font-mono text-xs font-semibold">{s.doc_no}</td>
                      <td className="tabular-nums px-4 py-3 text-xs">{s.business_date}</td>
                      <td className="px-4 py-3 font-semibold">{s.currency}</td>
                      <td className="tabular-nums px-4 py-3 text-right">{fmtAmt(s.float_amount, s.currency)}</td>
                      <td className="px-4 py-3">
                        <Badge tone={statusToTone(s.status)} dot>
                          {trStatus(s.status)}
                        </Badge>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </Section>

        <Section
          title={selectedShift ? `${selectedShift.doc_no} (${selectedShift.currency})` : "Drawer Details"}
          description="Physical cash movements and blind drawer count reconciliation"
          className="lg:col-span-6"
        >
          {!selectedShift ? (
            <p className="khmer-safe py-8 text-center text-sm text-muted-foreground">
              {tr("Select a shift to view movements and close drawer")}
            </p>
          ) : (
            <div className="space-y-5">
              <div className="grid grid-cols-2 gap-3 rounded-xl border border-border bg-muted/30 p-3.5 text-sm">
                <div>
                  <p className="khmer-safe text-xs text-muted-foreground">{tr("Opening Float")}</p>
                  <p className="tabular-nums text-lg font-bold text-foreground">
                    {fmtAmt(selectedShift.float_amount, selectedShift.currency)}
                  </p>
                </div>
                <div>
                  <p className="khmer-safe text-xs text-muted-foreground">{tr("Expected Physical Cash")}</p>
                  <p className="tabular-nums text-lg font-bold text-primary">
                    {fmtAmt(selectedShift.expected_cash || 0, selectedShift.currency)}
                  </p>
                </div>
              </div>

              {selectedShift.status === "open" ? (
                <form onSubmit={handleRecordCashEntry} className="rounded-xl border border-border p-3.5 space-y-3">
                  <p className="khmer-safe text-xs font-bold uppercase text-muted-foreground">
                    {tr("Post Paid-In / Payout / Safe Drop (FR-123)")}
                  </p>
                  <div className="grid grid-cols-3 gap-2">
                    <Select
                      value={entryReason}
                      onChange={setEntryReason}
                      options={[
                        { value: "payout", label: "Petty Payout (-)" },
                        { value: "drop", label: "Safe Drop (-)" },
                        { value: "paid_in", label: "Float Top-Up (+)" },
                      ]}
                    />
                    <Input
                      type="number"
                      step="0.01"
                      value={entryAmount}
                      onChange={(e) => setEntryAmount(e.target.value)}
                      placeholder="Amount"
                    />
                    <Button type="submit" variant="secondary" size="sm">
                      {tr("Record")}
                    </Button>
                  </div>
                </form>
              ) : null}

              {selectedShift.status !== "closed" ? (
                <form onSubmit={handleCloseShift} className="rounded-xl border border-border p-3.5 space-y-3">
                  <p className="khmer-safe text-xs font-bold uppercase text-muted-foreground">
                    {tr("Count & Close Drawer (FR-125 / FR-126)")}
                  </p>
                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <FieldLabel required>Counted Physical Notes & Coins</FieldLabel>
                      <Input
                        type="number"
                        step="0.01"
                        value={countedCash}
                        onChange={(e) => setCountedCash(e.target.value)}
                        required
                      />
                    </div>
                    <div>
                      <FieldLabel>Variance Disposition Note</FieldLabel>
                      <Input
                        value={dispositionNote}
                        onChange={(e) => setDispositionNote(e.target.value)}
                        placeholder="Required if shortage/overage"
                      />
                    </div>
                  </div>
                  <div className="flex items-center justify-between pt-1">
                    <span className="tabular-nums text-xs font-semibold text-muted-foreground">
                      {tr("Variance")}:{" "}
                      {fmtAmt(Number(countedCash || 0) - Number(selectedShift.expected_cash || 0), selectedShift.currency)}
                    </span>
                    <Button type="submit">
                      <Lock className="h-4 w-4" />
                      {tr("Reconcile & Close Shift")}
                    </Button>
                  </div>
                </form>
              ) : null}
            </div>
          )}
        </Section>
      </div>

      <Modal open={openModal} onClose={() => setOpenModal(false)} title="Start Register Drawer Session">
        <form onSubmit={handleStartShift} className="space-y-4">
          <div>
            <FieldLabel required>Paired Register Terminal</FieldLabel>
            <Select
              value={newTerminalId}
              onChange={setNewTerminalId}
              options={outletTerminals.map((t) => ({ value: t.id, label: `${t.terminal_code} — ${t.name}` }))}
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <FieldLabel>Drawer Currency</FieldLabel>
              <Select
                value={newCurrency}
                onChange={(c) => {
                  setNewCurrency(c);
                  setNewFloat(c === "KHR" ? "200000" : "50.00");
                }}
                options={[
                  { value: "USD", label: "USD ($)" },
                  { value: "KHR", label: "KHR (៛)" },
                ]}
              />
            </div>
            <div>
              <FieldLabel required>Opening Float</FieldLabel>
              <Input type="number" step="0.01" value={newFloat} onChange={(e) => setNewFloat(e.target.value)} required />
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setOpenModal(false)}>
              {tr("Cancel")}
            </Button>
            <Button type="submit">{tr("Open Drawer")}</Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
