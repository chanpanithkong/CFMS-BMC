"use client";

import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  Barcode,
  CheckCircle2,
  CreditCard,
  Flame,
  Plus,
  Printer,
  QrCode,
  ShoppingCart,
  Trash2,
  Utensils,
} from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { menuPhotoUrl } from "@/components/menu-photo";
import {
  Badge,
  Button,
  FieldLabel,
  Input,
  Modal,
  PageHeader,
  PillToggle,
  Section,
  Select,
  statusToTone,
} from "@/components/ui";
import { apiFetch, confirmTestPayment, downloadFile, formatDualCurrency, formatKHR, formatUSD } from "@/lib/api";
import { useBarcodeScanner } from "@/lib/use-barcode-scanner";

export default function QuickSaleWorkspacePage() {
  const { user, activeOutlet, tenant, locale, can, tr, trStatus } = useAuth();
  const fxRate = Number(tenant?.usd_to_khr_rate || 4000);

  const [channel, setChannel] = useState("takeaway");
  const [catalog, setCatalog] = useState<any[]>([]);
  const [tables, setTables] = useState<any[]>([]);
  const [customers, setCustomers] = useState<any[]>([]);
  const [selectedTableSessionId, setSelectedTableSessionId] = useState("");
  const [selectedCustomerId, setSelectedCustomerId] = useState("");

  const [categoryFilter, setCategoryFilter] = useState("ALL");
  const [search, setSearch] = useState("");

  // Active server-side Order & Check
  const [activeOrder, setActiveOrder] = useState<any | null>(null);
  const [orderLines, setOrderLines] = useState<any[]>([]);
  const [activeCheck, setActiveCheck] = useState<any | null>(null);
  const [receipt, setReceipt] = useState<any | null>(null);

  // Modifier Modal
  const [configItem, setConfigItem] = useState<any | null>(null);
  const [selectedVariantId, setSelectedVariantId] = useState("");
  const [selectedOptionIds, setSelectedOptionIds] = useState<string[]>([]);
  const [qty, setQty] = useState("1");
  const [note, setNote] = useState("");
  const [dietaryFlagged, setDietaryFlagged] = useState(false);

  // Payment Modal
  const [payOpen, setPayOpen] = useState(false);
  const [payMethod, setPayMethod] = useState("cash");
  const [payCurrency, setPayCurrency] = useState("USD");
  const [payAmount, setPayAmount] = useState("");
  const [qrProviderRef, setQrProviderRef] = useState("");

  const [banner, setBanner] = useState<{ tone: "success" | "danger" | "info"; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const loadCatalog = useCallback(async () => {
    try {
      const [catRes, tblRes, custRes] = await Promise.all([
        apiFetch(`/menu/catalog?channel=${channel}`),
        apiFetch("/dining-tables").catch(() => ({ items: [] })),
        can("CRM") ? apiFetch("/customers?page_size=200").catch(() => ({ items: [] })) : { items: [] },
      ]);
      setCatalog(catRes?.data || []);
      setTables(tblRes?.items || []);
      setCustomers(custRes?.items || []);
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Failed to load menu catalog" });
    }
  }, [channel, can]);

  useEffect(() => {
    if (user) loadCatalog();
  }, [user, activeOutlet?.id, loadCatalog]);

  const reloadOrderState = useCallback(async (orderId: string) => {
    const res = await apiFetch(`/orders/${orderId}`);
    const ord = res?.data;
    setActiveOrder(ord);
    setOrderLines((ord?.lines || []).filter((l: any) => l.line_state !== "voided"));
    const leafChk = (ord?.checks || []).find((c: any) => !c.parent_id) || ord?.checks?.[0] || null;
    if (leafChk) {
      const chkRes = await apiFetch(`/checks/${leafChk.id}`);
      setActiveCheck(chkRes?.data);
      setReceipt(chkRes?.data?.receipt || null);
    }
  }, []);

  // HID <50ms Barcode Scanner Hook
  useBarcodeScanner((barcode) => {
    for (const item of catalog) {
      const matchedVar = (item.variants || []).find((v: any) => v.barcode === barcode);
      if (matchedVar) {
        openItemConfigurator(item, matchedVar.id);
        setBanner({ tone: "info", text: `Scanned barcode ${barcode}: ${item.label_en} (${matchedVar.size_code})` });
        return;
      }
    }
    setBanner({ tone: "danger", text: `No menu variant matched barcode ${barcode}` });
  });

  const categories = useMemo(() => {
    const set = new Set<string>(["ALL"]);
    catalog.forEach((i) => set.add(i.category));
    return Array.from(set);
  }, [catalog]);

  const filteredCatalog = useMemo(() => {
    return catalog.filter((i) => {
      if (categoryFilter !== "ALL" && i.category !== categoryFilter) return false;
      if (search.trim()) {
        const q = search.toLowerCase();
        return (
          i.label_en.toLowerCase().includes(q) ||
          (i.label_km || "").toLowerCase().includes(q) ||
          i.sku.toLowerCase().includes(q)
        );
      }
      return true;
    });
  }, [catalog, categoryFilter, search]);

  const ensureOpenOrder = async (): Promise<string> => {
    if (activeOrder && activeOrder.status === "open") {
      return activeOrder.id;
    }
    if (channel === "dine_in" && !selectedTableSessionId) {
      throw new Error("Select an active seated table session for Dine-In orders.");
    }
    const res = await apiFetch("/orders/open", {
      method: "POST",
      body: JSON.stringify({
        channel,
        session_id: channel === "dine_in" ? selectedTableSessionId : undefined,
        customer_id: selectedCustomerId || undefined,
        delivery_meta: channel === "delivery" ? { address: "Counter Assisted Delivery" } : {},
      }),
    });
    const ord = res.data;
    setActiveOrder(ord);
    setActiveCheck(ord.check);
    setReceipt(null);
    return ord.id;
  };

  const openItemConfigurator = (item: any, preselectVariantId?: string) => {
    const availVars = (item.variants || []).filter((v: any) => v.available);
    const firstVar = preselectVariantId || availVars[0]?.id || item.variants?.[0]?.id || "";
    const defaultOpts: string[] = [];
    for (const grp of item.modifier_groups || []) {
      if (grp.min_choices >= 1 && grp.options?.length > 0) {
        defaultOpts.push(grp.options[0].id);
      }
    }
    setConfigItem(item);
    setSelectedVariantId(firstVar);
    setSelectedOptionIds(defaultOpts);
    setQty("1");
    setNote("");
    setDietaryFlagged(false);
  };

  const toggleModifierOption = (group: any, optId: string) => {
    const groupOptIds = new Set((group.options || []).map((o: any) => o.id));
    if (group.max_choices === 1) {
      const others = selectedOptionIds.filter((id) => !groupOptIds.has(id));
      if (selectedOptionIds.includes(optId) && group.min_choices === 0) {
        setSelectedOptionIds(others);
      } else {
        setSelectedOptionIds([...others, optId]);
      }
    } else {
      if (selectedOptionIds.includes(optId)) {
        setSelectedOptionIds(selectedOptionIds.filter((id) => id !== optId));
      } else {
        const curCount = selectedOptionIds.filter((id) => groupOptIds.has(id)).length;
        if (curCount < group.max_choices) {
          setSelectedOptionIds([...selectedOptionIds, optId]);
        }
      }
    }
  };

  const handleAddLine = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!configItem || !selectedVariantId) return;
    setBusy(true);
    setBanner(null);
    try {
      const orderId = await ensureOpenOrder();
      await apiFetch("/order-lines/add", {
        method: "POST",
        body: JSON.stringify({
          order_id: orderId,
          variant_id: selectedVariantId,
          quantity: Number(qty) || 1,
          option_ids: selectedOptionIds,
          note: note.trim() || undefined,
          dietary_flagged: dietaryFlagged,
        }),
      });
      setConfigItem(null);
      await reloadOrderState(orderId);
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Could not add order line" });
    } finally {
      setBusy(false);
    }
  };

  const handleVoidLine = async (lineId: string) => {
    if (!activeOrder) return;
    setBusy(true);
    try {
      await apiFetch(`/order-lines/${lineId}/void`, {
        method: "POST",
        body: JSON.stringify({ reason: "Cashier basket removal" }),
      });
      await reloadOrderState(activeOrder.id);
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Could not void line" });
    } finally {
      setBusy(false);
    }
  };

  const handleFireToStations = async () => {
    if (!activeOrder) return;
    setBusy(true);
    setBanner(null);
    try {
      const res = await apiFetch(`/orders/${activeOrder.id}/submit`, {
        method: "POST",
        body: JSON.stringify({}),
      });
      const tCount = res?.data?.dispatch?.ticket_ids?.length || 0;
      setBanner({
        tone: "success",
        text: `Production Released: ${tCount} station ticket(s) dispatched for ${activeOrder.pickup_no || activeOrder.doc_no}`,
      });
      await reloadOrderState(activeOrder.id);
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Station dispatch blocked" });
    } finally {
      setBusy(false);
    }
  };

  const handlePostTender = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeCheck || !activeOrder) return;
    setBusy(true);
    setBanner(null);
    try {
      const amtNum = Number(payAmount);
      let confirmed = true;
      if (payMethod === "cash") {
        await apiFetch("/tenders", {
          method: "POST",
          body: JSON.stringify({
            check_id: activeCheck.id,
            method: "cash",
            currency: payCurrency,
            received: amtNum,
            auto_post: true,
          }),
        });
      } else {
        const tender = await apiFetch("/tenders", {
          method: "POST",
          body: JSON.stringify({
            check_id: activeCheck.id,
            method: "qr",
            currency: payCurrency,
            received: amtNum,
            provider_ref: qrProviderRef.trim() || undefined,
          }),
        });
        confirmed = await confirmTestPayment(tender.data.id);
      }
      await reloadOrderState(activeOrder.id);
      setPayOpen(false);
      setBanner(
        confirmed
          ? { tone: "success", text: tr("Financial tender verified and applied to check.") }
          : { tone: "info", text: tr("QR payment requested. The check is settled when the provider confirms, or when a supervisor verifies the reference.") }
      );
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Payment failed" });
    } finally {
      setBusy(false);
    }
  };

  const startFreshOrder = () => {
    setActiveOrder(null);
    setOrderLines([]);
    setActiveCheck(null);
    setReceipt(null);
    setBanner(null);
  };

  const openSeatedTables = tables.filter((t) => t.active_session);

  return (
    <div className="space-y-5">
      {/* Persistent Top Context Strip (SRS Section 14.1) */}
      <PageHeader
        icon={ShoppingCart}
        title="Point of Sale"
        subtitle="Fast counter ordering, table service, item modifiers, and dual-currency checkout"
        badge={
          <div className="flex flex-wrap items-center gap-1.5">
            <Badge tone="primary" dot>
              {activeOutlet?.code || "PP01"}
            </Badge>
            <Badge tone="info">{user?.login_name}</Badge>
            {activeOrder ? (
              <Badge tone={statusToTone(activeOrder.status)} dot>
                {activeOrder.pickup_no || activeOrder.doc_no} · {trStatus(activeOrder.status)}
              </Badge>
            ) : null}
          </div>
        }
        action={
          <div className="flex items-center gap-2">
            <Badge tone="neutral">
              <Barcode className="mr-1 h-3.5 w-3.5" />
              {tr("Barcode Scanner Ready")}
            </Badge>
            <Button variant="outline" size="sm" onClick={startFreshOrder}>
              <Plus className="h-3.5 w-3.5" />
              {tr("New Order")}
            </Button>
          </div>
        }
      />

      {banner ? (
        <div
          className={`khmer-safe rounded-xl border px-4 py-3 text-sm font-medium ${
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

      <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
        {/* Left 7 Cols: Channel Bar + Category Filter + Menu Grid */}
        <div className="space-y-4 xl:col-span-7">
          <Section>
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <div>
                <FieldLabel>Service Channel</FieldLabel>
                <Select
                  value={channel}
                  onChange={(v) => {
                    setChannel(v);
                    startFreshOrder();
                  }}
                  options={[
                    { value: "takeaway", label: "Takeaway (Prepay)" },
                    { value: "dine_in", label: "Dine-In (Table Postpay)" },
                    { value: "delivery", label: "Assisted Delivery" },
                  ]}
                />
              </div>

              {channel === "dine_in" ? (
                <div>
                  <FieldLabel required>Active Seated Table</FieldLabel>
                  <Select
                    value={selectedTableSessionId}
                    onChange={setSelectedTableSessionId}
                    placeholder="Choose seated table..."
                    options={openSeatedTables.map((t) => ({
                      value: t.active_session.id,
                      label: `${t.label} (${t.active_session.guests} guests)`,
                    }))}
                  />
                </div>
              ) : (
                <div>
                  <FieldLabel>Loyalty Member (Optional)</FieldLabel>
                  <Select
                    value={selectedCustomerId}
                    onChange={setSelectedCustomerId}
                    placeholder="Walk-In Guest"
                    options={[
                      { value: "", label: "Walk-In Guest" },
                      ...customers.map((c) => ({
                        value: c.id,
                        label: `${c.name} (${c.points_balance} pts)`,
                      })),
                    ]}
                  />
                </div>
              )}

              <div>
                <FieldLabel>Search Menu / SKU</FieldLabel>
                <Input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search latte, sandwich, combo..."
                />
              </div>
            </div>

            {/* Category Pills */}
            <div className="mt-3 flex flex-wrap gap-1.5">
              {categories.map((cat) => (
                <button
                  key={cat}
                  type="button"
                  onClick={() => setCategoryFilter(cat)}
                  className={`khmer-safe rounded-full border px-3 py-1 text-xs font-semibold transition-colors ${
                    categoryFilter === cat
                      ? "border-primary bg-primary text-primary-foreground"
                      : "border-border bg-muted/50 text-muted-foreground hover:text-foreground"
                  }`}
                >
                  {tr(cat)}
                </button>
              ))}
            </div>
          </Section>

          {/* Menu Cards Grid */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 md:grid-cols-3">
            {filteredCatalog.map((item) => {
              const firstVar = item.variants?.[0];
              const price = firstVar?.effective_price ?? firstVar?.price ?? 0;
              const allSoldOut = (item.variants || []).every((v: any) => !v.available);
              return (
                <button
                  key={item.id}
                  type="button"
                  disabled={allSoldOut}
                  onClick={() => openItemConfigurator(item)}
                  className="group flex min-h-[124px] flex-col justify-between rounded-xl border border-border bg-card p-4 text-left shadow-xs transition-all hover:border-primary hover:shadow-md disabled:opacity-45"
                >
                  <div>
                    {item.photo ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img src={menuPhotoUrl(item.photo)} alt="" loading="lazy" className="mb-3 h-28 w-full rounded-lg object-cover" />
                    ) : null}
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] font-semibold text-muted-foreground">{item.sku}</span>
                      <Badge tone={item.station_code === "BAR" ? "info" : "warning"}>{item.station_code}</Badge>
                    </div>
                    <p className="khmer-safe mt-1.5 text-sm font-bold text-foreground group-hover:text-primary">
                      {locale === "km" && item.label_km ? item.label_km : item.label_en}
                    </p>
                    <p className="khmer-safe text-xs text-muted-foreground">
                      {locale === "km" ? item.label_en : item.label_km}
                    </p>
                  </div>
                  <div className="mt-3 flex items-center justify-between border-t border-border pt-2">
                    <span className="tabular-nums text-sm font-bold text-foreground">{formatUSD(price)}</span>
                    <span className="tabular-nums text-[11px] text-muted-foreground">
                      {formatKHR(price * fxRate)}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        {/* Right 5 Cols: Running Check, Line Items, Settlement & Station Fire */}
        <div className="xl:col-span-5">
          <Section
            title={
              activeOrder
                ? `Order ${activeOrder.pickup_no || activeOrder.doc_no}`
                : "Current Guest Check"
            }
            description={
              activeOrder
                ? `Trading Date: ${activeOrder.business_date} · Policy: ${activeOrder.service_policy.toUpperCase()}`
                : "Select items on the left to open an order"
            }
            actions={
              activeCheck ? (
                <Badge tone={statusToTone(activeCheck.status)} dot>
                  {trStatus(activeCheck.status)}
                </Badge>
              ) : null
            }
          >
            <div className="space-y-4">
              {orderLines.length === 0 ? (
                <div className="khmer-safe rounded-lg border border-dashed border-border py-10 text-center text-sm text-muted-foreground">
                  {tr("Basket is empty — tap any menu item or scan a barcode")}
                </div>
              ) : (
                <div className="divide-y divide-border rounded-lg border border-border">
                  {orderLines.map((line) => {
                    const catItem = catalog.find((i) =>
                      (i.variants || []).some((v: any) => v.id === line.variant_id)
                    );
                    const varObj = catItem?.variants?.find((v: any) => v.id === line.variant_id);
                    const opts = line.option_snapshot?.options || [];
                    const optDelta = opts.reduce((s: number, o: any) => s + Number(o.price_delta || 0), 0);
                    const lineTotal = (Number(line.unit_price) + optDelta) * Number(line.billable_qty);
                    return (
                      <div key={line.id} className="flex items-start justify-between gap-3 p-3">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="tabular-nums text-xs font-bold text-primary">
                              {Number(line.billable_qty)}×
                            </span>
                            <span className="khmer-safe text-sm font-semibold text-foreground">
                              {locale === "km" && catItem?.label_km
                                ? catItem.label_km
                                : catItem?.label_en || "Menu Item"}
                            </span>
                            {varObj ? <Badge tone="neutral">{varObj.size_code}</Badge> : null}
                            {line.sent_revision > 0 ? <Badge tone="info">Sent r{line.sent_revision}</Badge> : null}
                          </div>
                          {opts.length > 0 ? (
                            <p className="khmer-safe mt-0.5 text-xs text-muted-foreground">
                              {opts.map((o: any) => o.label_en).join(" · ")}
                            </p>
                          ) : null}
                          {line.note ? (
                            <p className="khmer-safe mt-0.5 text-xs font-medium text-warning">
                              {tr("Note")}: {line.note} {line.dietary_flagged ? `(${tr("Dietary Ack Required")})` : ""}
                            </p>
                          ) : null}
                        </div>

                        <div className="flex items-center gap-2 shrink-0">
                          <span className="tabular-nums text-sm font-bold text-foreground">
                            {formatUSD(lineTotal)}
                          </span>
                          {activeCheck?.status !== "settled" ? (
                            <button
                              type="button"
                              onClick={() => handleVoidLine(line.id)}
                              aria-label={tr("Remove this item")}
                              className="rounded-lg p-1 text-muted-foreground hover:bg-danger-soft hover:text-danger"
                            >
                              <Trash2 className="h-4 w-4" />
                            </button>
                          ) : null}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}

              {/* Totals Summary */}
              <div className="space-y-1.5 rounded-lg border border-border bg-muted/30 p-3.5 text-sm">
                <div className="flex justify-between text-muted-foreground">
                  <span className="khmer-safe">{tr("Menu Subtotal")}</span>
                  <span className="tabular-nums">{formatUSD(activeCheck?.subtotal || 0)}</span>
                </div>
                {Number(activeCheck?.discount || 0) > 0 ? (
                  <div className="flex justify-between text-success">
                    <span className="khmer-safe">
                      {tr("Promotions & Overrides")}{" "}
                      {activeCheck?.pricing_snapshot?.applied_offers?.length
                        ? `(${activeCheck.pricing_snapshot.applied_offers.join(", ")})`
                        : ""}
                    </span>
                    <span className="tabular-nums">- {formatUSD(activeCheck.discount)}</span>
                  </div>
                ) : null}
                <div className="flex justify-between text-muted-foreground">
                  <span className="khmer-safe">{tr("Service & Tax")}</span>
                  <span className="tabular-nums">
                    {formatUSD(Number(activeCheck?.service || 0) + Number(activeCheck?.tax || 0))}
                  </span>
                </div>
                <div className="flex justify-between border-t border-border pt-2 text-base font-bold text-foreground">
                  <span className="khmer-safe">{tr("Total Due")}</span>
                  <span className="tabular-nums">{formatDualCurrency(activeCheck?.total || 0, fxRate)}</span>
                </div>
                {Number(activeCheck?.paid_total || 0) > 0 ? (
                  <div className="flex justify-between text-xs font-semibold text-primary">
                    <span className="khmer-safe">{tr("Applied / Remaining Balance")}</span>
                    <span className="tabular-nums">
                      {formatUSD(activeCheck.paid_total)} / {formatUSD(activeCheck.balance_due)}
                    </span>
                  </div>
                ) : null}
              </div>

              {/* Action Buttons: Take Payment, Fire Stations, Print Receipt */}
              <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                <Button
                  size="lg"
                  variant={activeCheck?.status === "settled" ? "success" : "primary"}
                  disabled={!activeCheck || Number(activeCheck.balance_due) <= 0 || busy}
                  onClick={() => {
                    setPayCurrency("USD");
                    setPayAmount(String(activeCheck?.balance_due || 0));
                    setPayOpen(true);
                  }}
                >
                  <CreditCard className="h-4 w-4" />
                  {activeCheck?.status === "settled" ? tr("Check Settled") : tr("Take Payment")}
                </Button>

                <Button
                  size="lg"
                  variant="secondary"
                  disabled={!activeOrder || orderLines.length === 0 || busy}
                  onClick={handleFireToStations}
                >
                  <Flame className="h-4 w-4" />
                  {tr("Send to Stations")}
                </Button>
              </div>

              {receipt ? (
                <div className="flex items-center justify-between rounded-lg border border-success/25 bg-success-soft p-3 text-xs text-success">
                  <div className="flex items-center gap-2 font-semibold">
                    <CheckCircle2 className="h-4 w-4" />
                    <span>{receipt.receipt_no}</span>
                  </div>
                  <Button
                    size="xs"
                    variant="outline"
                    onClick={() => downloadFile(`/receipts/${receipt.id}/pdf`, `${receipt.receipt_no}.pdf`)}
                  >
                    <Printer className="h-3.5 w-3.5" />
                    {tr("80mm Receipt PDF")}
                  </Button>
                </div>
              ) : null}
            </div>
          </Section>
        </div>
      </div>

      {/* Modifier & Size Configuration Modal */}
      <Modal
        open={Boolean(configItem)}
        onClose={() => setConfigItem(null)}
        title={configItem ? (locale === "km" && configItem.label_km ? configItem.label_km : configItem.label_en) : "Configure Item"}
        subtitle="Select size variant, required modifier choices, and preparation notes"
      >
        {configItem ? (
          <form onSubmit={handleAddLine} className="space-y-4">
            <div>
              <FieldLabel required>Size</FieldLabel>
              <div className="grid grid-cols-2 gap-2">
                {(configItem.variants || []).map((v: any) => (
                  <button
                    key={v.id}
                    type="button"
                    disabled={!v.available}
                    onClick={() => setSelectedVariantId(v.id)}
                    className={`flex items-center justify-between rounded-lg border p-3 text-left text-xs transition-colors ${
                      selectedVariantId === v.id
                        ? "border-primary bg-accent font-bold text-primary"
                        : "border-border bg-card text-foreground hover:bg-muted"
                    } disabled:opacity-40`}
                  >
                    <span className="khmer-safe">
                      {v.size_code} · {locale === "km" ? v.label_km : v.label_en}
                      {!v.available ? " (Sold Out)" : ""}
                    </span>
                    <span className="tabular-nums font-bold">{formatUSD(v.effective_price ?? v.price)}</span>
                  </button>
                ))}
              </div>
            </div>

            {(configItem.modifier_groups || []).map((grp: any) => (
              <div key={grp.id}>
                <FieldLabel required={grp.min_choices > 0}>
                  {`${locale === "km" && grp.group_name_km ? grp.group_name_km : grp.group_name} (${grp.min_choices}–${grp.max_choices})`}
                </FieldLabel>
                <div className="grid grid-cols-2 gap-2">
                  {(grp.options || []).map((opt: any) => {
                    const active = selectedOptionIds.includes(opt.id);
                    return (
                      <button
                        key={opt.id}
                        type="button"
                        onClick={() => toggleModifierOption(grp, opt.id)}
                        className={`flex items-center justify-between rounded-lg border px-3 py-2 text-left text-xs transition-colors ${
                          active
                            ? "border-primary bg-accent font-semibold text-primary"
                            : "border-border bg-card text-foreground hover:bg-muted"
                        }`}
                      >
                        <span className="khmer-safe truncate">
                          {locale === "km" && opt.label_km ? opt.label_km : opt.label_en}
                        </span>
                        <span className="tabular-nums ml-2 font-semibold">
                          {Number(opt.price_delta) > 0 ? `+${formatUSD(opt.price_delta)}` : tr("Included")}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>
            ))}

            <div className="grid grid-cols-3 gap-3">
              <div>
                <FieldLabel required>Quantity</FieldLabel>
                <Input
                  type="number"
                  min="1"
                  step="1"
                  value={qty}
                  onChange={(e) => setQty(e.target.value)}
                  required
                />
              </div>
              <div className="col-span-2">
                <FieldLabel>Preparation Note</FieldLabel>
                <Input
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  placeholder="e.g. No ice, less sweet, allergy note..."
                />
              </div>
            </div>

            <PillToggle
              checked={dietaryFlagged}
              onChange={setDietaryFlagged}
              label="Allergy or Dietary Alert"
              description="Requires explicit station confirmation on the kitchen or bar display before preparation starts"
            />

            <div className="flex justify-end gap-2 pt-2">
              <Button variant="outline" onClick={() => setConfigItem(null)}>
                {tr("Cancel")}
              </Button>
              <Button type="submit" disabled={busy}>
                <Utensils className="h-4 w-4" />
                {tr("Add to Order")}
              </Button>
            </div>
          </form>
        ) : null}
      </Modal>

      {/* Split Tender Payment Modal (FR-065..FR-072) */}
      <Modal
        open={payOpen}
        onClose={() => setPayOpen(false)}
        title="Collect Payment"
        subtitle="Accept cash (USD or KHR) or KHQR electronic payment toward the remaining balance"
      >
        <form onSubmit={handlePostTender} className="space-y-4">
          <div className="rounded-lg border border-border bg-muted/40 p-3 text-sm">
            <div className="flex justify-between font-bold text-foreground">
              <span className="khmer-safe">{tr("Remaining Balance Due")}</span>
              <span className="tabular-nums">{formatDualCurrency(activeCheck?.balance_due || 0, fxRate)}</span>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <FieldLabel>Payment Method</FieldLabel>
              <Select
                value={payMethod}
                onChange={setPayMethod}
                options={[
                  { value: "cash", label: "Cash Drawer" },
                  { value: "qr", label: "KHQR Payment" },
                ]}
              />
            </div>
            <div>
              <FieldLabel>Payment Currency</FieldLabel>
              <Select
                value={payCurrency}
                onChange={(cur) => {
                  setPayCurrency(cur);
                  const bal = Number(activeCheck?.balance_due || 0);
                  setPayAmount(cur === "KHR" ? String(Math.round(bal * fxRate)) : String(bal));
                }}
                options={[
                  { value: "USD", label: "USD ($)" },
                  { value: "KHR", label: `KHR (៛ @ ${fxRate})` },
                ]}
              />
            </div>
          </div>

          <div>
            <FieldLabel required>Amount Received</FieldLabel>
            <Input
              type="number"
              step={payCurrency === "KHR" ? "100" : "0.01"}
              min="0.01"
              value={payAmount}
              onChange={(e) => setPayAmount(e.target.value)}
              required
            />
          </div>

          {payMethod === "qr" ? (
            <div>
              <FieldLabel>KHQR Provider Reference</FieldLabel>
              <Input
                value={qrProviderRef}
                onChange={(e) => setQrProviderRef(e.target.value)}
                placeholder="Auto-generated ABA/KHQR reference if blank"
              />
            </div>
          ) : null}

          <div className="flex justify-end gap-2 pt-2">
            <Button variant="outline" onClick={() => setPayOpen(false)}>
              {tr("Cancel")}
            </Button>
            <Button type="submit" disabled={busy}>
              {payMethod === "qr" ? <QrCode className="h-4 w-4" /> : <CreditCard className="h-4 w-4" />}
              {tr("Post Tender")}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
