"use client";

import React, { useCallback, useEffect, useState } from "react";
import { RefreshCw, ShoppingBag } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { Badge, Button, PageHeader, Section, Select } from "@/components/ui";
import { apiFetch } from "@/lib/api";

export default function PublicPickupBoardPage() {
  const { activeOutlet, outlets, locale, tr } = useAuth();
  const [outletCode, setOutletCode] = useState(activeOutlet?.code || "PP01");
  const [board, setBoard] = useState<{ preparing: any[]; ready: any[]; outlet_name?: string; outlet_name_km?: string }>({
    preparing: [],
    ready: [],
  });

  const loadBoard = useCallback(async () => {
    try {
      const res = await apiFetch(`/pickup-queue/public?outlet_code=${outletCode}`, { skipAuth: true });
      setBoard(res?.data || { preparing: [], ready: [] });
    } catch {
      // ignore
    }
  }, [outletCode]);

  useEffect(() => {
    loadBoard();
    const timer = setInterval(loadBoard, 8000);
    return () => clearInterval(timer);
  }, [loadBoard]);

  const outletOpts =
    outlets.length > 0
      ? outlets.map((o) => ({ value: o.code, label: `${o.code} — ${o.name}` }))
      : [
          { value: "PP01", label: "PP01 — Phnom Penh BKK1" },
          { value: "SR01", label: "SR01 — Siem Reap Riverside" },
        ];

  return (
    <div className="space-y-6">
      <PageHeader
        icon={ShoppingBag}
        title="Public Guest Pickup Display (FR-115 / SEC-23)"
        subtitle="Sanitized public ready board showing ONLY pickup codes and counters — zero guest names, phones, or receipt secrets"
        action={
          <div className="flex items-center gap-2">
            <div className="w-56">
              <Select value={outletCode} onChange={setOutletCode} options={outletOpts} />
            </div>
            <Button variant="outline" size="sm" onClick={loadBoard}>
              <RefreshCw className="h-3.5 w-3.5" />
              {tr("Refresh")}
            </Button>
          </div>
        }
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Section
          title="Preparing Now"
          description={locale === "km" && board.outlet_name_km ? board.outlet_name_km : board.outlet_name}
          actions={<Badge tone="warning" dot>{`${board.preparing.length}`}</Badge>}
        >
          {board.preparing.length === 0 ? (
            <p className="khmer-safe py-12 text-center text-sm text-muted-foreground">
              {tr("No orders currently in preparation")}
            </p>
          ) : (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              {board.preparing.map((item) => (
                <div
                  key={item.public_code}
                  className="rounded-2xl border border-warning/30 bg-warning-soft p-5 text-center"
                >
                  <p className="font-mono text-3xl font-extrabold tracking-tight text-warning">{item.public_code}</p>
                  <p className="khmer-safe mt-1 text-xs font-semibold text-warning">{tr("Preparing")}</p>
                </div>
              ))}
            </div>
          )}
        </Section>

        <Section
          title="Ready for Collection"
          description="Please present your pickup number at the counter"
          actions={<Badge tone="success" dot>{`${board.ready.length}`}</Badge>}
        >
          {board.ready.length === 0 ? (
            <p className="khmer-safe py-12 text-center text-sm text-muted-foreground">
              {tr("No orders awaiting collection")}
            </p>
          ) : (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              {board.ready.map((item) => (
                <div
                  key={item.public_code}
                  className="rounded-2xl border border-success/25 bg-success-soft p-5 text-center shadow-sm"
                >
                  <p className="font-mono text-3xl font-extrabold tracking-tight text-success">{item.public_code}</p>
                  <p className="khmer-safe mt-1 text-xs font-bold text-success">{item.counter}</p>
                </div>
              ))}
            </div>
          )}
        </Section>
      </div>
    </div>
  );
}
