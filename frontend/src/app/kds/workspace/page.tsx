"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Check, ChefHat, Clock, Flame, PackageCheck, RefreshCw, RotateCcw } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { Badge, Button, FieldLabel, Input, Modal, PageHeader, Section, statusToTone } from "@/components/ui";
import { apiFetch } from "@/lib/api";

export default function KdsExpediterWorkspacePage() {
  const { user, activeOutlet, locale, tr, trStatus } = useAuth();
  const [stations, setStations] = useState<any[]>([]);
  const [tickets, setTickets] = useState<any[]>([]);
  const [stationFilter, setStationFilter] = useState("ALL");
  const [showCompleted, setShowCompleted] = useState(false);
  const [busy, setBusy] = useState(false);
  const [banner, setBanner] = useState<{ tone: "success" | "danger" | "info"; text: string } | null>(null);

  // Remake modal
  const [remakeItem, setRemakeItem] = useState<any | null>(null);
  const [remakeReason, setRemakeReason] = useState("Preparation quality / incorrect milk");

  const loadKds = useCallback(async () => {
    setBusy(true);
    try {
      const [stRes, tktRes] = await Promise.all([apiFetch("/stations"), apiFetch("/tickets?page_size=100")]);
      setStations(stRes?.items || []);
      setTickets(tktRes?.items || []);
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Failed to load KDS queue" });
    } finally {
      setBusy(false);
    }
  }, []);

  useEffect(() => {
    if (user) loadKds();
  }, [user, activeOutlet?.id, loadKds]);

  const handleAckTicket = async (ticketId: string) => {
    try {
      await apiFetch(`/tickets/${ticketId}/acknowledge`, { method: "POST", body: JSON.stringify({}) });
      await loadKds();
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Acknowledge failed" });
    }
  };

  const handleStartTicket = async (ticketId: string) => {
    setBanner(null);
    try {
      await apiFetch("/tickets/start", {
        method: "POST",
        body: JSON.stringify({ ticket_id: ticketId }),
      });
      setBanner({ tone: "info", text: "Preparation started and frozen FEFO recipe ingredients issued once." });
      await loadKds();
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Cannot start preparation" });
    }
  };

  const handleReadyTicket = async (ticketId: string) => {
    setBanner(null);
    try {
      await apiFetch(`/tickets/${ticketId}/ready`, { method: "POST", body: JSON.stringify({}) });
      setBanner({ tone: "success", text: "Station ticket marked Ready for pickup/expediter." });
      await loadKds();
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Cannot mark ready" });
    }
  };

  const handleCompleteHandoff = async (orderId: string, pickupNo: string) => {
    setBanner(null);
    try {
      const hRes = await apiFetch("/handoffs", {
        method: "POST",
        body: JSON.stringify({ order_id: orderId, handoff_type: "counter_pickup", recipient_ref: pickupNo }),
      });
      await apiFetch(`/handoffs/${hRes.data.id}/complete`, { method: "POST", body: JSON.stringify({}) });
      setBanner({ tone: "success", text: `Order ${pickupNo} handed over and removed from public ready queue.` });
      await loadKds();
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Handoff withheld due to pending station items" });
    }
  };

  const handleAuthorizeRemake = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!remakeItem) return;
    try {
      const rm = await apiFetch("/remakes", {
        method: "POST",
        body: JSON.stringify({ ticket_item_id: remakeItem.id, reason: remakeReason }),
      });
      await apiFetch(`/remakes/${rm.data.id}/authorize`, {
        method: "POST",
        body: JSON.stringify({ start_immediately: true }),
      });
      setRemakeItem(null);
      setBanner({ tone: "info", text: "Replacement remake authorized and started with zero extra guest charge." });
      await loadKds();
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Remake failed" });
    }
  };

  const visibleTickets = tickets.filter((t) => {
    if (stationFilter !== "ALL" && t.station_id !== stationFilter) return false;
    if (!showCompleted && ["handed_over", "cancelled"].includes(t.status)) return false;
    return true;
  });

  return (
    <div className="space-y-5">
      <PageHeader
        icon={ChefHat}
        title="Kitchen, Barista KDS & Expediter View"
        subtitle="Sanitized station tickets (zero guest PII), dietary acknowledgments, atomic recipe issues, and handoff coordination"
        action={
          <>
            <Button
              variant={showCompleted ? "secondary" : "outline"}
              size="sm"
              onClick={() => setShowCompleted((v) => !v)}
            >
              {showCompleted ? tr("Hide Handed Over") : tr("Show Handed Over")}
            </Button>
            <Button variant="outline" size="sm" onClick={loadKds} disabled={busy}>
              <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} />
              {tr("Refresh")}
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

      {/* Station Filter Pills */}
      <div className="flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={() => setStationFilter("ALL")}
          className={`khmer-safe rounded-full border px-3.5 py-1.5 text-xs font-semibold ${
            stationFilter === "ALL"
              ? "border-primary bg-primary text-primary-foreground"
              : "border-border bg-card text-muted-foreground hover:text-foreground"
          }`}
        >
          {tr("All Stations (Expediter)")}
        </button>
        {stations.map((st) => (
          <button
            key={st.id}
            type="button"
            onClick={() => setStationFilter(st.id)}
            className={`khmer-safe rounded-full border px-3.5 py-1.5 text-xs font-semibold ${
              stationFilter === st.id
                ? "border-primary bg-primary text-primary-foreground"
                : "border-border bg-card text-muted-foreground hover:text-foreground"
            }`}
          >
            {st.code} · {locale === "km" && st.name_km ? st.name_km : st.name}
          </button>
        ))}
      </div>

      {/* KDS Ticket Cards Grid */}
      {visibleTickets.length === 0 ? (
        <Section>
          <p className="khmer-safe py-10 text-center text-sm text-muted-foreground">
            {tr("No active preparation tickets in queue")}
          </p>
        </Section>
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {visibleTickets.map((tkt) => (
            <div
              key={tkt.id}
              className="flex flex-col justify-between overflow-hidden rounded-2xl border border-border bg-card shadow-sm"
            >
              <div>
                <div className="flex items-center justify-between border-b border-border bg-muted/40 px-4 py-3">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-base font-extrabold text-foreground">
                        {tkt.pickup_no || tkt.order_no}
                      </span>
                      <Badge tone="primary">{tkt.station_code}</Badge>
                      <Badge tone={statusToTone(tkt.status)} dot>
                        {trStatus(tkt.status)}
                      </Badge>
                    </div>
                    <p className="mt-0.5 text-[11px] text-muted-foreground">
                      {tkt.doc_no} · Rev {tkt.send_revision} · {tr(tkt.channel || "takeaway")}
                    </p>
                  </div>
                  <div className="text-right text-xs">
                    <div className="tabular-nums inline-flex items-center gap-1 font-semibold text-muted-foreground">
                      <Clock className="h-3.5 w-3.5" />
                      {Math.floor((tkt.total_elapsed_seconds || 0) / 60)}m {(tkt.total_elapsed_seconds || 0) % 60}s
                    </div>
                    {tkt.prep_late ? (
                      <div className="mt-0.5">
                        <Badge tone="danger">LATE</Badge>
                      </div>
                    ) : null}
                  </div>
                </div>

                {/* Ticket Items */}
                <div className="divide-y divide-border p-4">
                  {(tkt.items || []).map((ti: any) => {
                    const disp = ti.item_display || {};
                    return (
                      <div key={ti.id} className="py-2.5 first:pt-0 last:pb-0">
                        <div className="flex items-start justify-between gap-2">
                          <div>
                            <p className="khmer-safe text-sm font-bold text-foreground">
                              <span className="tabular-nums mr-1.5 text-primary">{Number(ti.quantity)}×</span>
                              {locale === "km" && disp.label_km ? disp.label_km : disp.label_en || "Item"}
                              {disp.size_code ? ` (${disp.size_code})` : ""}
                            </p>
                            {disp.options?.length ? (
                              <p className="khmer-safe mt-0.5 text-xs font-medium text-info">
                                {disp.options.map((o: any) => o.label_en).join(" · ")}
                              </p>
                            ) : null}
                            {disp.note ? (
                              <p className="khmer-safe mt-0.5 text-xs font-semibold text-warning">
                                Note: {disp.note}
                              </p>
                            ) : null}
                            {disp.amended ? <Badge tone="warning">AMENDED</Badge> : null}
                            {ti.is_remake ? <Badge tone="info">REMAKE</Badge> : null}
                          </div>
                          <div className="flex items-center gap-1.5">
                            <Badge tone={statusToTone(ti.state_code)}>{trStatus(ti.state_code)}</Badge>
                            {["preparing", "ready"].includes(ti.state_code) ? (
                              <button
                                type="button"
                                title="Request Remake"
                                onClick={() => setRemakeItem(ti)}
                                className="rounded-lg border border-border p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                              >
                                <RotateCcw className="h-3.5 w-3.5" />
                              </button>
                            ) : null}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Station Touch Controls (>= 44px height per NFR-24) */}
              <div className="flex flex-wrap items-center gap-2 border-t border-border bg-muted/20 px-4 py-3">
                {tkt.status === "queued" ? (
                  <Button size="lg" variant="outline" className="flex-1" onClick={() => handleAckTicket(tkt.id)}>
                    <Check className="h-4 w-4" />
                    {tr("Acknowledge")}
                  </Button>
                ) : null}
                {["queued", "acknowledged"].includes(tkt.status) ? (
                  <Button size="lg" variant="primary" className="flex-1" onClick={() => handleStartTicket(tkt.id)}>
                    <Flame className="h-4 w-4" />
                    {tr("Start Prep")}
                  </Button>
                ) : null}
                {tkt.status === "preparing" ? (
                  <Button size="lg" variant="success" className="flex-1" onClick={() => handleReadyTicket(tkt.id)}>
                    <Check className="h-4 w-4" />
                    {tr("Mark Ready")}
                  </Button>
                ) : null}
                {tkt.status === "ready" ? (
                  <Button
                    size="lg"
                    variant="secondary"
                    className="flex-1"
                    onClick={() => handleCompleteHandoff(tkt.order_id, tkt.pickup_no || tkt.order_no)}
                  >
                    <PackageCheck className="h-4 w-4" />
                    {tr("Confirm Handoff")}
                  </Button>
                ) : null}
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Remake Modal */}
      <Modal
        open={Boolean(remakeItem)}
        onClose={() => setRemakeItem(null)}
        title="Authorize Station Remake (FR-051 / FR-052)"
        subtitle="Links replacement to original preparation item, records disposal loss, and issues replacement stock at $0 guest charge"
      >
        <form onSubmit={handleAuthorizeRemake} className="space-y-4">
          <div>
            <FieldLabel required>Remake Reason</FieldLabel>
            <Input
              value={remakeReason}
              onChange={(e) => setRemakeReason(e.target.value)}
              placeholder="Enter remake reason..."
              required
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setRemakeItem(null)}>
              {tr("Cancel")}
            </Button>
            <Button type="submit">{tr("Authorize & Start Remake")}</Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
