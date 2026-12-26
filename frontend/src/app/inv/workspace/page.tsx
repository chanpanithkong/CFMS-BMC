"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Barcode, Package, Plus, RefreshCw, Truck } from "lucide-react";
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
import { apiFetch, formatUSD } from "@/lib/api";
import { useBarcodeScanner } from "@/lib/use-barcode-scanner";

export default function ReplenishmentWorkspacePage() {
  const { user, activeOutlet, locale, canViewCost, can, tr, trStatus } = useAuth();

  const [ingredients, setIngredients] = useState<any[]>([]);
  const [suppliers, setSuppliers] = useState<any[]>([]);
  const [pos, setPos] = useState<any[]>([]);
  const [lowOnly, setLowOnly] = useState(false);

  // PO Modal
  const [poModal, setPoModal] = useState(false);
  const [supplierId, setSupplierId] = useState("");
  const [ingId, setIngId] = useState("");
  const [packs, setPacks] = useState("2");
  const [packPrice, setPackPrice] = useState("12.00");

  // GRN Modal
  const [grnPo, setGrnPo] = useState<any | null>(null);
  const [supplierRef, setSupplierRef] = useState("");
  const [banner, setBanner] = useState<{ tone: "success" | "danger" | "info"; text: string } | null>(null);

  const loadData = useCallback(async () => {
    const [ingRes, supRes, poRes] = await Promise.all([
      apiFetch(`/ingredients?low_stock_only=${lowOnly}`),
      can("PUR") ? apiFetch("/suppliers?approved=true").catch(() => ({ items: [] })) : { items: [] },
      can("PUR") ? apiFetch("/purchase-orders").catch(() => ({ items: [] })) : { items: [] },
    ]);
    setIngredients(ingRes?.items || []);
    setSuppliers(supRes?.items || []);
    setPos(poRes?.items || []);
  }, [lowOnly, can]);

  useEffect(() => {
    if (user) loadData();
  }, [user, activeOutlet?.id, loadData]);

  useBarcodeScanner((barcode) => {
    const found = ingredients.find((i) => i.barcode === barcode || i.sku === barcode);
    if (found) {
      setIngId(found.id);
      setSupplierId(suppliers[0]?.id || "");
      setPoModal(true);
      setBanner({ tone: "info", text: `Scanned ingredient ${found.sku} (${found.name})` });
    }
  });

  const handleSubmitPo = async (e: React.FormEvent) => {
    e.preventDefault();
    setBanner(null);
    try {
      const poRes = await apiFetch("/purchase-orders", {
        method: "POST",
        body: JSON.stringify({
          supplier_id: supplierId,
          ordered_lines: [
            {
              ingredient_id: ingId,
              packs_ordered: Number(packs),
              unit_price: Number(packPrice),
            },
          ],
        }),
      });
      await apiFetch(`/purchase-orders/${poRes.data.id}/submit`, { method: "POST", body: JSON.stringify({}) });
      setPoModal(false);
      setBanner({ tone: "success", text: `${poRes.data.doc_no}: ${tr("sent for approval. Another person has to approve it before stock can be received.")}` });
      await loadData();
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Could not create PO" });
    }
  };

  const handleApprovePo = async (po: any) => {
    setBanner(null);
    try {
      await apiFetch(`/purchase-orders/${po.id}/approve`, { method: "POST", body: JSON.stringify({}) });
      setBanner({ tone: "success", text: `${po.doc_no}: ${tr("approved")}` });
      await loadData();
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || tr("The action could not be completed.") });
    }
  };

  const handlePostGrn = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!grnPo) return;
    setBanner(null);
    try {
      const accepted = (grnPo.ordered_lines || []).map((l: any) => ({
        ingredient_id: l.ingredient_id,
        packs_accepted: l.packs_outstanding ?? l.packs_ordered,
        unit_price: l.unit_price,
      }));
      const grnRes = await apiFetch("/goods-receipts", {
        method: "POST",
        body: JSON.stringify({
          purchase_id: grnPo.id,
          supplier_ref: supplierRef || `DN-${Date.now().toString().slice(-5)}`,
          accepted_lines: accepted,
        }),
      });
      await apiFetch(`/goods-receipts/${grnRes.data.id}/post`, { method: "POST", body: JSON.stringify({}) });
      setGrnPo(null);
      setBanner({ tone: "success", text: "Goods Receipt posted: stock converted to base units & GL balanced." });
      await loadData();
    } catch (err: any) {
      setBanner({ tone: "danger", text: err?.message || "Goods receipt failed" });
    }
  };

  return (
    <div className="space-y-6">
      <PageHeader
        icon={Package}
        title="Stock & Purchasing"
        subtitle="Monitor outlet ingredient balances, issue purchase orders, and receive supplier deliveries"
        badge={
          <Badge tone="neutral">
            <Barcode className="mr-1 h-3.5 w-3.5" />
            {tr("Scanner Ready")}
          </Badge>
        }
        action={
          <>
            <Button variant={lowOnly ? "secondary" : "outline"} size="sm" onClick={() => setLowOnly((v) => !v)}>
              {lowOnly ? tr("Showing Low Stock Only") : tr("Filter Low Stock")}
            </Button>
            <Button variant="outline" size="sm" onClick={loadData}>
              <RefreshCw className="h-3.5 w-3.5" />
              {tr("Refresh")}
            </Button>
            <Button
              size="sm"
              onClick={() => {
                setSupplierId(suppliers[0]?.id || "");
                setIngId(ingredients[0]?.id || "");
                setPoModal(true);
              }}
            >
              <Plus className="h-4 w-4" />
              {tr("New Purchase Order")}
            </Button>
          </>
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

      <div className="grid grid-cols-1 gap-6 2xl:grid-cols-12">
        <Section title="Outlet Ingredient Balances" flush className="2xl:col-span-7">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr>
                  <Th>SKU</Th>
                  <Th>Ingredient</Th>
                  <Th align="right">Available</Th>
                  <Th align="right">Reorder Point</Th>
                  {canViewCost ? <Th align="right">Unit Cost</Th> : null}
                  <Th>Status</Th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {ingredients.length === 0 ? (
                  <TableEmpty message="No ingredients match current filter" colSpan={canViewCost ? 6 : 5} />
                ) : (
                  ingredients.map((ing) => (
                    <tr key={ing.id} className="hover:bg-muted/40">
                      <td className="px-4 py-3 font-mono text-xs font-semibold text-primary">{ing.sku}</td>
                      <td className="khmer-safe px-4 py-3 font-medium">
                        {locale === "km" && ing.name_km ? ing.name_km : ing.name}
                      </td>
                      <td className="tabular-nums px-4 py-3 text-right font-bold">
                        {Number(ing.available_qty || 0).toLocaleString()} {ing.base_unit}
                      </td>
                      <td className="tabular-nums px-4 py-3 text-right text-muted-foreground">
                        {Number(ing.reorder_level || 0).toLocaleString()} {ing.base_unit}
                      </td>
                      {canViewCost ? (
                        <td className="tabular-nums px-4 py-3 text-right text-xs">
                          ${Number(ing.average_cost || 0).toFixed(4)}/{ing.base_unit}
                        </td>
                      ) : null}
                      <td className="px-4 py-3">
                        <Badge tone={ing.needs_reorder ? "warning" : "success"} dot>
                          {ing.needs_reorder ? "Reorder Due" : "Healthy"}
                        </Badge>
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </Section>

        <Section title="Purchase Orders & Receiving" flush className="2xl:col-span-5">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr>
                  <Th>PO Number</Th>
                  <Th align="right">Total</Th>
                  <Th>Status</Th>
                  <Th>Actions</Th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {pos.length === 0 ? (
                  <TableEmpty message="No purchase orders yet" colSpan={4} />
                ) : (
                  pos.map((po) => (
                    <tr key={po.id} className="hover:bg-muted/40">
                      <td className="px-4 py-3 font-mono text-xs font-semibold">{po.doc_no}</td>
                      <td className="tabular-nums px-4 py-3 text-right font-semibold">{formatUSD(po.total_amount)}</td>
                      <td className="px-4 py-3">
                        <Badge tone={statusToTone(po.status)} dot>
                          {trStatus(po.status)}
                        </Badge>
                      </td>
                      <td className="px-4 py-3">
                        {po.status === "submitted" && can("PUR", "approve") ? (
                          <Button size="xs" variant="success" onClick={() => handleApprovePo(po)}>
                            {tr("Approve")}
                          </Button>
                        ) : null}
                        {po.status === "approved" ? (
                          <Button
                            size="xs"
                            variant="secondary"
                            onClick={() => {
                              setSupplierRef(`DN-${Date.now().toString().slice(-5)}`);
                              setGrnPo(po);
                            }}
                          >
                            <Truck className="h-3.5 w-3.5" />
                            {tr("Receive Stock")}
                          </Button>
                        ) : null}
                      </td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </Section>
      </div>

      <Modal open={poModal} onClose={() => setPoModal(false)} title="New Purchase Order">
        <form onSubmit={handleSubmitPo} className="space-y-4">
          <div>
            <FieldLabel required>Supplier</FieldLabel>
            <Select
              value={supplierId}
              onChange={setSupplierId}
              options={suppliers.map((s) => ({ value: s.id, label: `${s.supplier_code} — ${s.name}` }))}
            />
          </div>
          <div>
            <FieldLabel required>Ingredient</FieldLabel>
            <Select
              value={ingId}
              onChange={setIngId}
              options={ingredients.map((i) => ({
                value: i.id,
                label: `${i.sku} — ${i.name} (Pack: ${Number(i.purchase_pack)} ${i.base_unit})`,
              }))}
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <FieldLabel required>Packs Ordered</FieldLabel>
              <Input type="number" min="1" step="1" value={packs} onChange={(e) => setPacks(e.target.value)} required />
            </div>
            <div>
              <FieldLabel required>Cost per Pack (USD)</FieldLabel>
              <Input type="number" min="0.01" step="0.01" value={packPrice} onChange={(e) => setPackPrice(e.target.value)} required />
            </div>
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setPoModal(false)}>
              {tr("Cancel")}
            </Button>
            <Button type="submit">{tr("Submit for Approval")}</Button>
          </div>
        </form>
      </Modal>

      <Modal open={Boolean(grnPo)} onClose={() => setGrnPo(null)} title="Receive Supplier Delivery">
        <form onSubmit={handlePostGrn} className="space-y-4">
          <div>
            <FieldLabel required>Delivery Note / Invoice Reference</FieldLabel>
            <Input
              value={supplierRef}
              onChange={(e) => setSupplierRef(e.target.value)}
              placeholder="e.g. DN-018"
              required
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setGrnPo(null)}>
              {tr("Cancel")}
            </Button>
            <Button type="submit">{tr("Post Receipt & Create Lot")}</Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
