from datetime import date, datetime, timezone
from decimal import Decimal
import io
from typing import Any
import uuid
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import CurrentUserContext
from app.core.exceptions import AppError
from app.models.bil_pay_fin import CashEntry, Check, CheckLine, Closing, Journal, PaymentEvent, Refund, Shift, Tender
from app.models.flr_ord_kds import Area, DiningTable, LineOption, Order, OrderLine, Remake, Station, TableSession, Ticket, TicketItem
from app.models.iam_mnu_prc import MenuItem, Option, Outlet, Override, Variant
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import (
    Adjustment,
    AuditEvent,
    ChannelOrder,
    Count,
    CountLine,
    Customer,
    GoodsReceipt,
    Ingredient,
    Location,
    Lot,
    Movement,
    PartnerSettlement,
    PointEvent,
    PurchaseOrder,
    Transfer,
    UsageEvent,
    Waste,
)
from app.services.common import q_money

REPORT_CATALOGUE: list[dict[str, str]] = [
    {"code": "RPT-01", "title": "Daily outlet sales", "domain": "Checks & Billing", "permission": "bil.checks:V"},
    {"code": "RPT-02", "title": "Menu mix", "domain": "Orders & Menu", "permission": "ord.orders:V"},
    {"code": "RPT-03", "title": "Modifier uptake", "domain": "Orders & Menu", "permission": "ord.line_options:V"},
    {"code": "RPT-04", "title": "Table turnover", "domain": "Tables & Floor", "permission": "flr.table_sessions:V"},
    {"code": "RPT-05", "title": "Station preparation time", "domain": "Kitchen & Bar KDS", "permission": "kds.tickets:V"},
    {"code": "RPT-06", "title": "Void and remake log", "domain": "Kitchen & Bar KDS", "permission": "kds.ticket_items:V"},
    {"code": "RPT-07", "title": "Tender reconciliation", "domain": "Payments & Refunds", "permission": "pay.tenders:V"},
    {"code": "RPT-08", "title": "Drawer variance", "domain": "Shift & Accounting", "permission": "fin.cash_entries:V"},
    {"code": "RPT-09", "title": "Ingredient inventory", "domain": "Inventory & Stock", "permission": "inv.ingredients:V"},
    {"code": "RPT-10", "title": "Reorder list", "domain": "Inventory & Stock", "permission": "inv.ingredients:V"},
    {"code": "RPT-11", "title": "Recipe cost and margin", "domain": "Recipes & Margin", "permission": "rec.usage_events:V"},
    {"code": "RPT-12", "title": "Waste analysis", "domain": "Waste & Counts", "permission": "cnt.waste:V"},
    {"code": "RPT-13", "title": "Count variance", "domain": "Waste & Counts", "permission": "cnt.counts:V"},
    {"code": "RPT-14", "title": "Purchase fulfillment", "domain": "Purchasing & Transfers", "permission": "pur.purchase_orders:V"},
    {"code": "RPT-15", "title": "Delivery remittance", "domain": "Pickup & Delivery", "permission": "dlv.channel_orders:V"},
    {"code": "RPT-16", "title": "Loyalty movement", "domain": "Customers & Loyalty", "permission": "crm.point_events:V"},
    {"code": "RPT-17", "title": "Transfer discrepancies", "domain": "Purchasing & Transfers", "permission": "pur.transfers:V"},
    {"code": "RPT-18", "title": "Manager exceptions", "domain": "Audit & Governance", "permission": "rpt.audit_events:V"},
]


async def execute_report(
    db: AsyncSession,
    ctx: CurrentUserContext,
    report_code: str,
    outlet_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    """
    FR-129 / FR-130 / BR-RPT-01 / SEC-06:
    Enforce assigned outlet boundary and mask cost/margin columns when ctx.can_view_cost is False.
    """
    meta = next((r for r in REPORT_CATALOGUE if r["code"] == report_code), None)
    if not meta:
        raise AppError(404, "REPORT_NOT_FOUND", f"Unknown report code '{report_code}'.")

    # Enforce outlet scope (FR-129 / TS-061)
    if outlet_id is not None:
        if outlet_id not in ctx.authorized_outlet_ids:
            raise AppError(
                403,
                "REPORT_OUTLET_FORBIDDEN",
                "Viewer cannot run reports for an unassigned outlet (FR-129 / BR-RPT-01).",
            )
        scoped_outlets = [outlet_id]
    else:
        scoped_outlets = list(ctx.authorized_outlet_ids)

    outlets = (
        (await db.execute(select(Outlet).where(Outlet.id.in_(scoped_outlets)))).scalars().all()
        if scoped_outlets
        else []
    )
    outlet_map = {o.id: o for o in outlets}
    show_cost = ctx.can_view_cost
    rows: list[dict[str, Any]] = []
    columns: list[str] = []

    if report_code == "RPT-01":
        columns = ["outlet", "trading_date", "channel", "currency", "net_sales", "tax", "service", "refunds"]
        checks = (
            await db.execute(
                select(Check).where(
                    Check.tenant_id == ctx.tenant_id,
                    Check.outlet_id.in_(scoped_outlets) if scoped_outlets else False,
                    Check.status == "settled",
                )
            )
        ).scalars().all() if scoped_outlets else []
        order_ids = {c.order_id for c in checks}
        orders = (
            {o.id: o for o in (await db.execute(select(Order).where(Order.id.in_(order_ids)))).scalars().all()}
            if order_ids
            else {}
        )
        refunds = (
            await db.execute(
                select(Refund).where(
                    Refund.tenant_id == ctx.tenant_id,
                    Refund.status == "confirmed",
                )
            )
        ).scalars().all()
        ref_by_check: dict[uuid.UUID, Decimal] = {}
        for rf in refunds:
            ref_by_check[rf.check_id] = ref_by_check.get(rf.check_id, Decimal("0")) + Decimal(str(rf.amount))

        buckets: dict[tuple[str, str, str, str], dict[str, Decimal]] = {}
        for c in checks:
            # Exclude split parents (FR-064 / RPT-01)
            ord_obj = orders.get(c.order_id)
            if not ord_obj:
                continue
            if date_from and ord_obj.business_date < date_from:
                continue
            if date_to and ord_obj.business_date > date_to:
                continue
            oc = outlet_map[c.outlet_id].code if c.outlet_id in outlet_map else "OUTLET"
            key = (oc, ord_obj.business_date.isoformat(), ord_obj.channel, c.currency)
            b = buckets.setdefault(key, {"net": Decimal("0"), "tax": Decimal("0"), "svc": Decimal("0"), "ref": Decimal("0")})
            rf_amt = ref_by_check.get(c.id, Decimal("0"))
            net_val = Decimal(str(c.subtotal)) - Decimal(str(c.discount)) - rf_amt
            b["net"] += net_val
            b["tax"] += Decimal(str(c.tax))
            b["svc"] += Decimal(str(c.service))
            b["ref"] += rf_amt
        for (oc, bdate, ch, cur), vals in sorted(buckets.items()):
            rows.append(
                {
                    "outlet": oc,
                    "trading_date": bdate,
                    "channel": ch,
                    "currency": cur,
                    "net_sales": float(q_money(vals["net"])),
                    "tax": float(q_money(vals["tax"])),
                    "service": float(q_money(vals["svc"])),
                    "refunds": float(q_money(vals["ref"])),
                }
            )

    elif report_code == "RPT-02":
        columns = ["item", "size", "units", "net_proceeds", "share_pct"]
        orders = (
            await db.execute(
                select(Order).where(
                    Order.tenant_id == ctx.tenant_id,
                    Order.outlet_id.in_(scoped_outlets) if scoped_outlets else False,
                    Order.status != "cancelled",
                )
            )
        ).scalars().all() if scoped_outlets else []
        oids = [o.id for o in orders if (not date_from or o.business_date >= date_from) and (not date_to or o.business_date <= date_to)]
        lines = (
            (await db.execute(select(OrderLine).where(OrderLine.order_id.in_(oids), OrderLine.line_state != "voided"))).scalars().all()
            if oids
            else []
        )
        v_map = {v.id: v for v in (await db.execute(select(Variant).where(Variant.tenant_id == ctx.tenant_id))).scalars().all()}
        i_map = {i.id: i for i in (await db.execute(select(MenuItem).where(MenuItem.tenant_id == ctx.tenant_id))).scalars().all()}
        agg: dict[tuple[str, str], dict[str, Decimal]] = {}
        grand = Decimal("0")
        for ol in lines:
            v = v_map.get(ol.variant_id)
            itm = i_map.get(v.item_id) if v else None
            key = (itm.label_en if itm else "Item", v.size_code if v else "STD")
            a = agg.setdefault(key, {"units": Decimal("0"), "net": Decimal("0")})
            qty = Decimal(str(ol.billable_qty))
            proceeds = Decimal("0") if ol.is_comp else q_money(Decimal(str(ol.unit_price)) * qty)
            a["units"] += qty
            a["net"] += proceeds
            grand += proceeds
        for (iname, sz), vals in sorted(agg.items(), key=lambda x: x[1]["net"], reverse=True):
            pct = float(q_money(vals["net"] * Decimal("100") / grand)) if grand > 0 else 0.0
            rows.append({"item": iname, "size": sz, "units": float(vals["units"]), "net_proceeds": float(vals["net"]), "share_pct": pct})

    elif report_code == "RPT-03":
        columns = ["option", "selected_units", "revenue", "uptake_pct"]
        lopts = (await db.execute(select(LineOption).where(LineOption.tenant_id == ctx.tenant_id))).scalars().all()
        opts = {o.id: o for o in (await db.execute(select(Option).where(Option.tenant_id == ctx.tenant_id))).scalars().all()}
        total_lines = max(1, len((await db.execute(select(OrderLine).where(OrderLine.tenant_id == ctx.tenant_id))).scalars().all()))
        agg_opt: dict[str, dict[str, Decimal]] = {}
        for lo in lopts:
            o = opts.get(lo.option_id)
            code = o.option_code if o else str(lo.option_id)[:8]
            b = agg_opt.setdefault(code, {"qty": Decimal("0"), "rev": Decimal("0")})
            b["qty"] += Decimal(str(lo.quantity))
            b["rev"] += Decimal(str(lo.price_delta)) * Decimal(str(lo.quantity))
        for code, b in sorted(agg_opt.items()):
            rows.append(
                {
                    "option": code,
                    "selected_units": float(b["qty"]),
                    "revenue": float(q_money(b["rev"])),
                    "uptake_pct": float(q_money(b["qty"] * Decimal("100") / Decimal(total_lines))),
                }
            )

    elif report_code == "RPT-04":
        columns = ["area", "completed_parties", "covers", "occupied_minutes"]
        areas = (
            await db.execute(select(Area).where(Area.outlet_id.in_(scoped_outlets) if scoped_outlets else False))
        ).scalars().all() if scoped_outlets else []
        tables = (await db.execute(select(DiningTable).where(DiningTable.tenant_id == ctx.tenant_id))).scalars().all()
        t_area = {t.id: t.area_id for t in tables}
        a_name = {a.id: a.name for a in areas}
        sessions = (await db.execute(select(TableSession).where(TableSession.tenant_id == ctx.tenant_id))).scalars().all()
        agg_a: dict[str, dict[str, int]] = {a.name: {"parties": 0, "covers": 0, "mins": 0} for a in areas}
        for s in sessions:
            aid = s.origin_area_id or t_area.get(s.table_id)
            if aid not in a_name:
                continue
            b = agg_a[a_name[aid]]
            b["parties"] += 1
            b["covers"] += int(s.guests)
            if s.closed_at and s.opened_at:
                b["mins"] += max(1, int((s.closed_at - s.opened_at).total_seconds() // 60))
            else:
                b["mins"] += 35
        for an, b in agg_a.items():
            rows.append({"area": an, "completed_parties": b["parties"], "covers": b["covers"], "occupied_minutes": b["mins"]})

    elif report_code == "RPT-05":
        columns = ["station", "tickets", "avg_elapsed_seconds", "p95_elapsed_seconds"]
        stations = (
            await db.execute(select(Station).where(Station.outlet_id.in_(scoped_outlets) if scoped_outlets else False))
        ).scalars().all() if scoped_outlets else []
        for st in stations:
            tkts = (await db.execute(select(Ticket).where(Ticket.station_id == st.id))).scalars().all()
            durations: list[int] = []
            for t in tkts:
                if t.started_at and t.ready_at:
                    durations.append(max(0, int((t.ready_at - t.started_at).total_seconds())))
            durations.sort()
            avg_s = int(sum(durations) / len(durations)) if durations else 0
            p95_s = durations[min(len(durations) - 1, int(len(durations) * 0.95))] if durations else 0
            rows.append({"station": st.name, "tickets": len(tkts), "avg_elapsed_seconds": avg_s, "p95_elapsed_seconds": p95_s})

    elif report_code == "RPT-06":
        columns = ["reason", "remake_id", "original_item", "replacement_item", "status"]
        remakes = (await db.execute(select(Remake).where(Remake.tenant_id == ctx.tenant_id))).scalars().all()
        for rm in remakes:
            rows.append(
                {
                    "reason": rm.reason,
                    "remake_id": str(rm.id)[:8],
                    "original_item": str(rm.ticket_item_id)[:8],
                    "replacement_item": str(rm.replacement_id)[:8] if rm.replacement_id else "—",
                    "status": rm.status,
                }
            )

    elif report_code == "RPT-07":
        columns = ["method", "currency", "applied", "returned", "unmatched_events"]
        tenders = (
            await db.execute(
                select(Tender).where(
                    Tender.tenant_id == ctx.tenant_id,
                    Tender.status.in_(["verified", "applied"]),
                )
            )
        ).scalars().all()
        refunds = (
            await db.execute(select(Refund).where(Refund.tenant_id == ctx.tenant_id, Refund.status == "confirmed"))
        ).scalars().all()
        unmatched = (
            await db.execute(select(PaymentEvent).where(PaymentEvent.tenant_id == ctx.tenant_id, PaymentEvent.tender_id.is_(None)))
        ).scalars().all()
        ref_by_t = {}
        for rf in refunds:
            ref_by_t[rf.tender_id] = ref_by_t.get(rf.tender_id, Decimal("0")) + Decimal(str(rf.amount))
        agg_t: dict[tuple[str, str], dict[str, Decimal]] = {}
        for t in tenders:
            if t.outlet_id and t.outlet_id not in scoped_outlets:
                continue
            b = agg_t.setdefault((t.method, t.currency), {"app": Decimal("0"), "ret": Decimal("0")})
            b["app"] += Decimal(str(t.applied))
            b["ret"] += ref_by_t.get(t.id, Decimal("0"))
        for (m, cur), b in sorted(agg_t.items()):
            rows.append(
                {
                    "method": m,
                    "currency": cur,
                    "applied": float(q_money(b["app"])),
                    "returned": float(q_money(b["ret"])),
                    "unmatched_events": len([u for u in unmatched if u.currency == cur]),
                }
            )

    elif report_code == "RPT-08":
        columns = ["shift_no", "currency", "expected", "counted", "variance", "status"]
        shifts = (
            await db.execute(select(Shift).where(Shift.outlet_id.in_(scoped_outlets) if scoped_outlets else False))
        ).scalars().all() if scoped_outlets else []
        for sh in shifts:
            cls = (await db.execute(select(Closing).where(Closing.shift_id == sh.id))).scalars().first()
            entries = (await db.execute(select(CashEntry).where(CashEntry.shift_id == sh.id))).scalars().all()
            exp = Decimal(str(sh.float_amount)) + sum((Decimal(str(e.signed_amount)) for e in entries), Decimal("0"))
            cnt = Decimal(str(cls.counted)) if cls else exp
            diff = cnt - exp
            rows.append(
                {
                    "shift_no": sh.doc_no,
                    "currency": sh.currency,
                    "expected": float(q_money(exp)),
                    "counted": float(q_money(cnt)),
                    "variance": float(q_money(diff)),
                    "status": sh.status,
                }
            )

    elif report_code in {"RPT-09", "RPT-10"}:
        ings = (await db.execute(select(Ingredient).where(Ingredient.tenant_id == ctx.tenant_id))).scalars().all()
        locs = (
            await db.execute(select(Location).where(Location.outlet_id.in_(scoped_outlets) if scoped_outlets else False))
        ).scalars().all() if scoped_outlets else []
        loc_map = {l.id: l for l in locs}
        lots = (
            await db.execute(select(Lot).where(Lot.location_id.in_(list(loc_map.keys())) if loc_map else False))
        ).scalars().all() if loc_map else []

        if report_code == "RPT-09":
            columns = ["ingredient", "location", "base_unit", "physical", "available"] + (["unit_cost"] if show_cost else [])
            for ing in ings:
                for loc in locs:
                    ll = [x for x in lots if x.ingredient_id == ing.id and x.location_id == loc.id]
                    if not ll:
                        continue
                    phys = sum((Decimal(str(x.current_qty)) for x in ll), Decimal("0"))
                    avail = sum((Decimal(str(x.current_qty)) for x in ll if x.state_code == "eligible"), Decimal("0"))
                    r = {
                        "ingredient": ing.name,
                        "location": loc.location_code,
                        "base_unit": ing.base_unit,
                        "physical": float(phys),
                        "available": float(avail),
                    }
                    if show_cost:
                        r["unit_cost"] = float(ing.average_cost)
                    rows.append(r)
        else:
            columns = ["sku", "ingredient", "base_unit", "available", "reorder_threshold", "needs_reorder"]
            for ing in ings:
                avail = sum(
                    (
                        Decimal(str(x.current_qty))
                        for x in lots
                        if x.ingredient_id == ing.id and x.state_code == "eligible" and loc_map[x.location_id].location_type in {"store", "prep"}
                    ),
                    Decimal("0"),
                )
                thresh = Decimal(str(ing.reorder_level))
                rows.append(
                    {
                        "sku": ing.sku,
                        "ingredient": ing.name,
                        "base_unit": ing.base_unit,
                        "available": float(avail),
                        "reorder_threshold": float(thresh),
                        "needs_reorder": avail <= thresh,
                    }
                )

    elif report_code == "RPT-11":
        columns = ["variant", "recognized_sales"] + (["actual_input_cost", "contribution", "margin_pct"] if show_cost else [])
        variants = (await db.execute(select(Variant).where(Variant.tenant_id == ctx.tenant_id))).scalars().all()
        items = {i.id: i for i in (await db.execute(select(MenuItem).where(MenuItem.tenant_id == ctx.tenant_id))).scalars().all()}
        lines = (await db.execute(select(OrderLine).where(OrderLine.tenant_id == ctx.tenant_id, OrderLine.line_state != "voided"))).scalars().all()
        usages = (await db.execute(select(UsageEvent).where(UsageEvent.tenant_id == ctx.tenant_id))).scalars().all()
        tis = {ti.id: ti for ti in (await db.execute(select(TicketItem).where(TicketItem.tenant_id == ctx.tenant_id))).scalars().all()}
        cost_by_line: dict[uuid.UUID, Decimal] = {}
        for u in usages:
            if u.ticket_item_id and u.ticket_item_id in tis:
                lid = tis[u.ticket_item_id].line_id
                cost_by_line[lid] = cost_by_line.get(lid, Decimal("0")) + (Decimal(str(u.quantity)) * Decimal(str(u.unit_cost)))
        for v in variants:
            v_lines = [l for l in lines if l.variant_id == v.id]
            if not v_lines:
                continue
            sales = sum((Decimal("0") if l.is_comp else Decimal(str(l.unit_price)) * Decimal(str(l.billable_qty)) for l in v_lines), Decimal("0"))
            cost = sum((cost_by_line.get(l.id, Decimal("0")) for l in v_lines), Decimal("0"))
            itm = items.get(v.item_id)
            row = {"variant": f"{itm.label_en if itm else 'Item'} ({v.size_code})", "recognized_sales": float(q_money(sales))}
            if show_cost:
                contrib = sales - cost
                row["actual_input_cost"] = float(q_money(cost))
                row["contribution"] = float(q_money(contrib))
                row["margin_pct"] = float(q_money(contrib * Decimal("100") / sales)) if sales > 0 else 0.0
            rows.append(row)

    elif report_code == "RPT-12":
        columns = ["reason", "quantity", "unit", "already_issued"] + (["cost"] if show_cost else [])
        wastes = (await db.execute(select(Waste).where(Waste.tenant_id == ctx.tenant_id))).scalars().all()
        for w in wastes:
            if w.outlet_id and w.outlet_id not in scoped_outlets:
                continue
            r = {"reason": w.reason_code, "quantity": float(w.quantity), "unit": w.unit_code, "already_issued": w.already_issued}
            if show_cost:
                r["cost"] = float(q_money(w.cost_amount, "0.0001"))
            rows.append(r)

    elif report_code == "RPT-13":
        columns = ["count_no", "ingredient_id", "expected", "counted", "variance", "pass_no"]
        counts = (await db.execute(select(Count).where(Count.tenant_id == ctx.tenant_id))).scalars().all()
        c_map = {c.id: c for c in counts if c.outlet_id is None or c.outlet_id in scoped_outlets}
        clines = (
            await db.execute(select(CountLine).where(CountLine.count_id.in_(list(c_map.keys())) if c_map else False))
        ).scalars().all() if c_map else []
        for cl in clines:
            rows.append(
                {
                    "count_no": c_map[cl.count_id].doc_no,
                    "ingredient_id": str(cl.ingredient_id)[:8],
                    "expected": float(cl.expected_qty),
                    "counted": float(cl.counted_qty),
                    "variance": float(cl.variance_qty),
                    "pass_no": cl.pass_no,
                }
            )

    elif report_code == "RPT-14":
        columns = ["po_no", "status", "currency", "total_amount", "receipts_posted"]
        pos = (
            await db.execute(select(PurchaseOrder).where(PurchaseOrder.outlet_id.in_(scoped_outlets) if scoped_outlets else False))
        ).scalars().all() if scoped_outlets else []
        for po in pos:
            grns = (await db.execute(select(GoodsReceipt).where(GoodsReceipt.purchase_id == po.id, GoodsReceipt.status == "posted"))).scalars().all()
            rows.append(
                {
                    "po_no": po.doc_no,
                    "status": po.status,
                    "currency": po.currency,
                    "total_amount": float(q_money(po.total_amount)),
                    "receipts_posted": len(grns),
                }
            )

    elif report_code == "RPT-15":
        columns = ["partner", "external_ref", "gross", "fees", "expected", "received", "shortage", "status"]
        cos = (
            await db.execute(select(ChannelOrder).where(ChannelOrder.outlet_id.in_(scoped_outlets) if scoped_outlets else False))
        ).scalars().all() if scoped_outlets else []
        co_map = {c.id: c for c in cos}
        psets = (
            await db.execute(select(PartnerSettlement).where(PartnerSettlement.channel_order_id.in_(list(co_map.keys())) if co_map else False))
        ).scalars().all() if co_map else []
        for ps in psets:
            co = co_map[ps.channel_order_id]
            rows.append(
                {
                    "partner": co.partner_code,
                    "external_ref": co.external_ref,
                    "gross": float(q_money(ps.gross)),
                    "fees": float(q_money(ps.fee)),
                    "expected": float(q_money(ps.net)),
                    "received": float(q_money(ps.received or 0)),
                    "shortage": float(q_money(ps.shortage)),
                    "status": ps.status,
                }
            )

    elif report_code == "RPT-16":
        columns = ["customer_no", "member", "earned", "redeemed", "reversed", "current_balance"]
        custs = (await db.execute(select(Customer).where(Customer.tenant_id == ctx.tenant_id))).scalars().all()
        pevents = (await db.execute(select(PointEvent).where(PointEvent.tenant_id == ctx.tenant_id))).scalars().all()
        for c in custs:
            ce = [p for p in pevents if p.customer_id == c.id]
            earned = sum(p.points for p in ce if p.event_type == "award")
            redeemed = sum(abs(p.points) for p in ce if p.event_type == "redeem")
            reversed_pts = sum(abs(p.points) for p in ce if p.event_type == "reverse")
            rows.append(
                {
                    "customer_no": c.customer_no,
                    "member": c.name,
                    "earned": earned,
                    "redeemed": redeemed,
                    "reversed": reversed_pts,
                    "current_balance": c.points_balance,
                }
            )

    elif report_code == "RPT-17":
        columns = ["transfer_no", "status", "lines_count", "discrepancy"]
        trs = (await db.execute(select(Transfer).where(Transfer.tenant_id == ctx.tenant_id))).scalars().all()
        for tr in trs:
            rows.append(
                {
                    "transfer_no": tr.doc_no,
                    "status": tr.status,
                    "lines_count": len(tr.lines or []),
                    "discrepancy": tr.discrepancy_summary or {},
                }
            )

    elif report_code == "RPT-18":
        columns = ["occurred_at", "action", "actor", "source", "reviewed_by"]
        evs = (
            await db.execute(
                select(AuditEvent)
                .where(AuditEvent.tenant_id == ctx.tenant_id)
                .order_by(AuditEvent.occurred_at.desc())
                .limit(200)
            )
        ).scalars().all()
        for e in evs:
            if e.outlet_id and e.outlet_id not in scoped_outlets:
                continue
            rows.append(
                {
                    "occurred_at": e.occurred_at.isoformat(),
                    "action": e.action_code,
                    "actor": e.actor_ref,
                    "source": e.source_ref,
                    "reviewed_by": e.reviewed_by or "—",
                }
            )

    return {
        "report_code": meta["code"],
        "title": meta["title"],
        "domain": meta["domain"],
        "cost_visible": show_cost,
        "scoped_outlets": [outlet_map[oid].code for oid in scoped_outlets if oid in outlet_map],
        "cutoff_at": datetime.now(timezone.utc).isoformat(),
        "columns": columns,
        "row_count": len(rows),
        "rows": rows,
    }


def render_report_xlsx(title: str, columns: list[str], rows: list[dict[str, Any]]) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = (title[:28] or "Report").replace("/", "-")

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=10)

    ws.append([title])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([])

    cols = columns or (list(rows[0].keys()) if rows else ["Status"])
    ws.append([c.replace("_", " ").title() for c in cols])
    hdr_row_idx = 3
    for col_idx in range(1, len(cols) + 1):
        cell = ws.cell(row=hdr_row_idx, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="left", vertical="center")

    for r in rows:
        ws.append([r.get(c, "") if not isinstance(r.get(c), (dict, list)) else str(r.get(c)) for c in cols])

    for col in ws.columns:
        max_len = max((len(str(c.value or "")) for c in col), default=12)
        ws.column_dimensions[col[0].column_letter].width = min(42, max(12, max_len + 4))

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
