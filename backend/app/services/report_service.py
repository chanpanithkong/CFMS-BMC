"""
M16 reports RPT-01..RPT-18, computed as defined in the SRS report catalogue.

Every report works on the outlets the viewer is assigned to, honours the trading-date filter, keeps currencies apart and
leaves out cost columns for roles without cost visibility (FR-129, SEC-06).
"""
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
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
from app.models.bil_pay_fin import CashEntry, Check, CheckLine, Closing, PaymentEvent, Refund, Shift, Tender
from app.models.flr_ord_kds import Area, DiningTable, LineOption, Order, OrderLine, Remake, Station, TableSession, Ticket, TicketItem
from app.models.iam_mnu_prc import MenuItem, ModifierGroup, Option, Outlet, Variant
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
from app.services.common import compute_trading_date, q_money

ZERO = Decimal("0")
# PostgreSQL takes at most 32,767 parameters in one statement, so long id lists are read in parts.
IDS_PER_QUERY = 10_000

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


@dataclass
class Scope:
    """What one report run may look at."""

    db: AsyncSession
    ctx: CurrentUserContext
    outlets: dict[uuid.UUID, Outlet]
    date_from: date | None
    date_to: date | None
    show_cost: bool
    columns: list[str] = field(default_factory=list)

    def code(self, outlet_id: uuid.UUID | None) -> str:
        return self.outlets[outlet_id].code if outlet_id in self.outlets else "—"

    def covers(self, day: date) -> bool:
        return (self.date_from is None or day >= self.date_from) and (self.date_to is None or day <= self.date_to)

    def trading_day(self, instant: datetime, outlet_id: uuid.UUID | None) -> date:
        outlet = self.outlets.get(outlet_id)
        return compute_trading_date(instant, outlet.zone, outlet.trading_cutoff) if outlet else compute_trading_date(instant)

    def covers_time(self, instant: datetime | None, outlet_id: uuid.UUID | None) -> bool:
        return instant is not None and self.covers(self.trading_day(instant, outlet_id))

    async def rows(self, model: Any, *criteria: Any) -> list[Any]:
        """All rows of the report's outlets; models without an outlet are limited by the criteria given."""
        stmt = select(model).where(model.tenant_id == self.ctx.tenant_id, *criteria)
        if hasattr(model, "outlet_id"):
            stmt = stmt.where(model.outlet_id.in_(list(self.outlets)))
        return list((await self.db.execute(stmt)).scalars().all())

    async def by_id(self, model: Any, ids: Iterable[uuid.UUID] | None = None) -> dict[uuid.UUID, Any]:
        if ids is not None:
            return {x.id: x for x in await self.linked(model, model.id, ids)}
        stmt = select(model).where(model.tenant_id == self.ctx.tenant_id)
        return {x.id: x for x in (await self.db.execute(stmt)).scalars().all()}

    async def linked(self, model: Any, column: Any, ids: Iterable[uuid.UUID]) -> list[Any]:
        """All rows whose column holds one of the ids, however many ids there are."""
        wanted, found = list(ids), []
        for start in range(0, len(wanted), IDS_PER_QUERY):
            stmt = select(model).where(model.tenant_id == self.ctx.tenant_id, column.in_(wanted[start:start + IDS_PER_QUERY]))
            found.extend((await self.db.execute(stmt)).scalars().all())
        return found

    async def orders(self) -> dict[uuid.UUID, Order]:
        period = []
        if self.date_from is not None:
            period.append(Order.business_date >= self.date_from)
        if self.date_to is not None:
            period.append(Order.business_date <= self.date_to)
        return {o.id: o for o in await self.rows(Order, *period)}


def _dec(value: Any) -> Decimal:
    return Decimal(str(value or 0))


def _money(value: Decimal) -> float:
    return float(q_money(value))


def _share(part: Decimal, whole: Decimal) -> float:
    return _money(part * 100 / whole) if whole > ZERO else 0.0


def _food_net(check: Check) -> Decimal:
    """Food and drink value without service and without tax, also when the tax is inside the prices."""
    inclusive = _dec((check.pricing_snapshot or {}).get("inclusive_tax"))
    return _dec(check.subtotal) - _dec(check.discount) - inclusive


async def _paid_lines(s: Scope) -> list[tuple[Order, OrderLine, Decimal]]:
    """Paid order lines with their net proceeds, taken from the original bill so that splits are not counted twice."""
    orders = await s.orders()
    checks = [c for c in await s.rows(Check) if c.order_id in orders]
    children: dict[uuid.UUID, list[Check]] = {}
    for c in checks:
        if c.parent_id:
            children.setdefault(c.parent_id, []).append(c)
    paid = {
        c.id: c
        for c in checks
        if c.parent_id is None and (c.status == "settled" or (c.status == "closed" and any(k.status == "settled" for k in children.get(c.id, []))))
    }
    if not paid:
        return []
    check_lines = await s.linked(CheckLine, CheckLine.check_id, paid)
    lines = await s.by_id(OrderLine, {cl.line_id for cl in check_lines})
    return [(orders[paid[cl.check_id].order_id], lines[cl.line_id], _dec(cl.net)) for cl in check_lines if cl.line_id in lines]


async def _menu_names(s: Scope) -> dict[uuid.UUID, tuple[str, str]]:
    items = await s.by_id(MenuItem)
    return {v.id: (items[v.item_id].label_en if v.item_id in items else "—", v.size_code) for v in (await s.by_id(Variant)).values()}


# ─── Sales and menu ────────────────────────────────────────────────────────

async def _daily_sales(s: Scope) -> list[dict[str, Any]]:
    """RPT-01: settled leaf checks less confirmed refunds; split parents are closed, never settled."""
    s.columns = ["outlet", "trading_date", "channel", "currency", "checks", "net_sales", "service", "tax", "total", "refunds", "after_refunds"]
    orders = await s.orders()
    refunds: dict[uuid.UUID, Decimal] = {}
    for r in await s.rows(Refund, Refund.status == "confirmed"):
        refunds[r.check_id] = refunds.get(r.check_id, ZERO) + _dec(r.amount)
    groups: dict[tuple, list[Decimal]] = {}
    for c in await s.rows(Check, Check.status == "settled"):
        order = orders.get(c.order_id)
        if order is None:
            continue
        g = groups.setdefault((s.code(c.outlet_id), order.business_date.isoformat(), order.channel, c.currency), [ZERO] * 6)
        for i, value in enumerate((Decimal(1), _food_net(c), _dec(c.service), _dec(c.tax), _dec(c.total), refunds.get(c.id, ZERO))):
            g[i] += value
    return [
        {
            "outlet": key[0], "trading_date": key[1], "channel": key[2], "currency": key[3], "checks": int(g[0]), "net_sales": _money(g[1]),
            "service": _money(g[2]), "tax": _money(g[3]), "total": _money(g[4]), "refunds": _money(g[5]), "after_refunds": _money(g[4] - g[5]),
        }
        for key, g in sorted(groups.items())
    ]


async def _menu_mix(s: Scope) -> list[dict[str, Any]]:
    """RPT-02: fulfilled, paid quantities by size and channel; free remakes are listed separately."""
    s.columns = ["item", "size", "channel", "currency", "units", "net_proceeds", "share_pct", "free_remakes"]
    names = await _menu_names(s)
    groups: dict[tuple, list[Decimal]] = {}
    for order, line, net in await _paid_lines(s):
        if order.status not in {"fulfilled", "closed"}:
            continue
        currency = s.outlets[order.outlet_id].base_currency
        g = groups.setdefault((*names[line.variant_id], order.channel, currency), [ZERO, ZERO, ZERO])
        g[0] += _dec(line.billable_qty)
        g[1] += net
    orders = await s.orders()
    remade = [r.replacement_id for r in (await s.by_id(Remake)).values() if r.replacement_id]
    remade_items = (await s.by_id(TicketItem, set(remade))).values()
    remade_lines = await s.by_id(OrderLine, {item.line_id for item in remade_items})
    for item in remade_items:
        line = remade_lines.get(item.line_id)
        if line is not None and line.order_id in orders:
            order = orders[line.order_id]
            g = groups.setdefault((*names[line.variant_id], order.channel, s.outlets[order.outlet_id].base_currency), [ZERO, ZERO, ZERO])
            g[2] += _dec(item.quantity)
    totals: dict[str, Decimal] = {}
    for key, g in groups.items():
        totals[key[3]] = totals.get(key[3], ZERO) + g[1]
    return [
        {
            "item": key[0], "size": key[1], "channel": key[2], "currency": key[3], "units": float(g[0]),
            "net_proceeds": _money(g[1]), "share_pct": _share(g[1], totals[key[3]]), "free_remakes": float(g[2]),
        }
        for key, g in sorted(groups.items(), key=lambda x: (-x[1][1], x[0]))
    ]


async def _modifier_uptake(s: Scope) -> list[dict[str, Any]]:
    """RPT-03: units with the option divided by the units on which it could be chosen."""
    s.columns = ["item", "option", "units_with_option", "eligible_units", "uptake_pct", "extra_revenue"]
    orders = await s.orders()
    lines = [x for x in await s.linked(OrderLine, OrderLine.order_id, orders) if x.line_state != "voided" and orders[x.order_id].status != "cancelled"]
    item_of = {v.id: v.item_id for v in (await s.by_id(Variant)).values()}
    units: dict[uuid.UUID, Decimal] = {}
    for x in lines:
        units[item_of[x.variant_id]] = units.get(item_of[x.variant_id], ZERO) + _dec(x.quantity)
    quantity = {x.id: _dec(x.quantity) for x in lines}
    chosen: dict[uuid.UUID, dict[uuid.UUID, Decimal]] = {}
    revenue: dict[uuid.UUID, Decimal] = {}
    for lo in await s.linked(LineOption, LineOption.line_id, quantity):
        chosen.setdefault(lo.option_id, {})[lo.line_id] = quantity[lo.line_id]
        revenue[lo.option_id] = revenue.get(lo.option_id, ZERO) + _dec(lo.price_delta) * _dec(lo.quantity) * quantity[lo.line_id]
    groups, items = await s.by_id(ModifierGroup), await s.by_id(MenuItem)
    rows = []
    for option in (await s.by_id(Option)).values():
        item_id = groups[option.group_id].item_id
        eligible, selected = units.get(item_id, ZERO), sum(chosen.get(option.id, {}).values(), ZERO)
        rows.append(
            {
                "item": items[item_id].label_en, "option": option.option_code, "units_with_option": float(selected), "eligible_units": float(eligible),
                "uptake_pct": _share(selected, eligible) if eligible > ZERO else "unavailable", "extra_revenue": _money(revenue.get(option.id, ZERO)),
            }
        )
    return sorted(rows, key=lambda r: (r["item"], r["option"]))


async def _table_turnover(s: Scope) -> list[dict[str, Any]]:
    """RPT-04: completed parties, counted in the area where the party was first seated."""
    s.columns = ["outlet", "area", "completed_parties", "covers", "avg_occupied_minutes"]
    areas = {a.id: a for a in await s.rows(Area)}
    table_area = {t.id: t.area_id for t in (await s.by_id(DiningTable)).values()}
    groups: dict[uuid.UUID, list[int]] = {}
    for session in await s.rows(TableSession, TableSession.status == "closed"):
        area_id = session.origin_area_id or table_area.get(session.table_id)
        if area_id not in areas or not s.covers_time(session.opened_at, session.outlet_id):
            continue
        g = groups.setdefault(area_id, [0, 0, 0])
        g[0] += 1
        g[1] += int(session.guests)
        g[2] += int((session.closed_at - session.opened_at).total_seconds() // 60) if session.closed_at else 0
    return [
        {"outlet": s.code(areas[a].outlet_id), "area": areas[a].name, "completed_parties": g[0], "covers": g[1], "avg_occupied_minutes": round(g[2] / g[0])}
        for a, g in groups.items()
    ]


# ─── Kitchen ───────────────────────────────────────────────────────────────

def _percentile(sorted_values: list[int], share: float) -> int:
    return sorted_values[max(0, -(-len(sorted_values) * int(share * 100) // 100) - 1)]


async def _preparation_time(s: Scope) -> list[dict[str, Any]]:
    """RPT-05: seconds from start to ready of completed items."""
    s.columns = ["outlet", "station", "completed_items", "p50_seconds", "p95_seconds"]
    stations = {x.id: x for x in await s.rows(Station)}
    tickets = {t.id: t for t in await s.rows(Ticket) if s.covers_time(t.sent_at, t.outlet_id)}
    seconds: dict[uuid.UUID, list[int]] = {}
    for item in await s.linked(TicketItem, TicketItem.ticket_id, tickets):
        if item.started_at and item.ready_at and item.state_code == "ready":
            seconds.setdefault(tickets[item.ticket_id].station_id, []).append(max(0, int((item.ready_at - item.started_at).total_seconds())))
    rows = []
    for station_id, values in seconds.items():
        values.sort()
        st = stations[station_id]
        rows.append(
            {
                "outlet": s.code(st.outlet_id), "station": st.name, "completed_items": len(values),
                "p50_seconds": _percentile(values, 0.5), "p95_seconds": _percentile(values, 0.95),
            }
        )
    return rows


async def _voids_and_remakes(s: Scope) -> list[dict[str, Any]]:
    """RPT-06: each original item with its chain of replacements, and voided lines; starts and charges are separate."""
    s.columns = ["kind", "item", "reason", "replacements", "preparation_starts", "charged_units"]
    orders, names = await s.orders(), await _menu_names(s)
    lines = {x.id: x for x in await s.linked(OrderLine, OrderLine.order_id, orders)}
    items = {i.id: i for i in await s.linked(TicketItem, TicketItem.line_id, lines)}
    starts: dict[uuid.UUID, int] = {}
    for i in items.values():
        starts[i.line_id] = starts.get(i.line_id, 0) + (1 if i.started_at else 0)
    remakes = [r for r in (await s.by_id(Remake)).values() if r.replacement_id and r.ticket_item_id in items]
    next_item = {r.ticket_item_id: r for r in remakes}
    replacements = {r.replacement_id for r in remakes}
    rows = []
    for first in (r for r in remakes if r.ticket_item_id not in replacements):
        chain, reasons, current = [items[first.ticket_item_id]], [], first
        while current is not None:
            reasons.append(current.reason)
            replacement = items.get(current.replacement_id)
            if replacement is None:
                break
            chain.append(replacement)
            current = next_item.get(replacement.id)
        line = lines[chain[0].line_id]
        rows.append(
            {
                "kind": "remake", "item": " ".join(names[line.variant_id]), "reason": "; ".join(reasons), "replacements": len(chain) - 1,
                "preparation_starts": sum(1 for i in chain if i.started_at), "charged_units": float(line.billable_qty),
            }
        )
    voids = {str(x.id): x for x in lines.values() if x.line_state == "voided"}
    reasons_by_line = {
        e.source_ref: (e.before_after or {}).get("reason", "—") for e in await s.rows(AuditEvent, AuditEvent.action_code == "ORDER_LINE_VOIDED")
    }
    for key, line in voids.items():
        rows.append(
            {
                "kind": "void", "item": " ".join(names[line.variant_id]), "reason": reasons_by_line.get(key, "—"), "replacements": 0,
                "preparation_starts": starts.get(line.id, 0), "charged_units": 0.0,
            }
        )
    return rows


# ─── Money ─────────────────────────────────────────────────────────────────

async def _tender_reconciliation(s: Scope) -> list[dict[str, Any]]:
    """RPT-07: captures and refunds are added up on their own per tender before they are put side by side."""
    s.columns = ["outlet", "method", "currency", "captured", "refunded", "net", "open_exceptions"]
    tenders = {t.id: t for t in await s.rows(Tender, Tender.status == "applied")}
    groups: dict[tuple, list[Decimal]] = {}
    for t in tenders.values():
        if s.covers_time(t.created_at, t.outlet_id):
            groups.setdefault((s.code(t.outlet_id), t.method, t.currency), [ZERO, ZERO])[0] += _dec(t.tender_currency_applied)
    for r in await s.rows(Refund, Refund.status == "confirmed"):
        t = tenders.get(r.tender_id)
        if t is not None and s.covers_time(r.created_at, r.outlet_id):
            groups.setdefault((s.code(t.outlet_id), t.method, t.currency), [ZERO, ZERO])[1] += _dec(r.amount) * _dec(t.fx_rate_snapshot)
    open_events: dict[tuple, int] = {}
    for e in await s.rows(PaymentEvent, PaymentEvent.outcome.in_(["unmatched", "mismatch", "unapplied_funds"])):
        if s.covers_time(e.received_at, e.outlet_id):
            open_events[(s.code(e.outlet_id), e.currency)] = open_events.get((s.code(e.outlet_id), e.currency), 0) + 1
    for outlet, currency in open_events:
        groups.setdefault((outlet, "qr", currency), [ZERO, ZERO])
    return [
        {
            "outlet": key[0], "method": key[1], "currency": key[2], "captured": _money(g[0]), "refunded": _money(g[1]), "net": _money(g[0] - g[1]),
            "open_exceptions": open_events.get((key[0], key[2]), 0) if key[1] == "qr" else 0,
        }
        for key, g in sorted(groups.items())
    ]


async def _drawer_variance(s: Scope) -> list[dict[str, Any]]:
    """RPT-08: opening float plus signed cash entries, compared with the counted cash once there is a count."""
    s.columns = ["outlet", "shift_no", "trading_date", "currency", "opening_float", "movements", "expected", "counted", "variance", "status"]
    entries: dict[uuid.UUID, Decimal] = {}
    for e in await s.rows(CashEntry):
        entries[e.shift_id] = entries.get(e.shift_id, ZERO) + _dec(e.signed_amount)
    closings = {c.shift_id: c for c in (await s.by_id(Closing)).values()}
    rows = []
    for sh in sorted(await s.rows(Shift), key=lambda x: x.doc_no):
        if not s.covers(sh.business_date):
            continue
        moved = entries.get(sh.id, ZERO)
        expected = _dec(sh.float_amount) + moved
        closing = closings.get(sh.id)
        rows.append(
            {
                "outlet": s.code(sh.outlet_id), "shift_no": sh.doc_no, "trading_date": sh.business_date.isoformat(), "currency": sh.currency,
                "opening_float": _money(_dec(sh.float_amount)), "movements": _money(moved), "expected": _money(expected),
                "counted": _money(_dec(closing.counted)) if closing else None, "variance": _money(_dec(closing.counted) - expected) if closing else None,
                "status": sh.status,
            }
        )
    return rows


async def _recipe_margin(s: Scope) -> list[dict[str, Any]]:
    """RPT-11: the lots actually issued per sold item, against the net proceeds of that item."""
    s.columns = ["item", "size", "currency", "net_proceeds"] + (["actual_input_cost", "contribution", "margin_pct"] if s.show_cost else [])
    paid = await _paid_lines(s)
    line_of_item = {i.id: i.line_id for i in await s.linked(TicketItem, TicketItem.line_id, {line.id for _, line, _ in paid})}
    cost: dict[uuid.UUID, Decimal] = {}
    for u in await s.linked(UsageEvent, UsageEvent.ticket_item_id, line_of_item):
        line_id = line_of_item[u.ticket_item_id]
        cost[line_id] = cost.get(line_id, ZERO) + _dec(u.quantity) * _dec(u.unit_cost)
    names = await _menu_names(s)
    groups: dict[tuple, list[Decimal]] = {}
    for order, line, net in paid:
        g = groups.setdefault((*names[line.variant_id], s.outlets[order.outlet_id].base_currency), [ZERO, ZERO])
        g[0] += net
        g[1] += cost.get(line.id, ZERO)
    rows = []
    for key, (net, spent) in sorted(groups.items()):
        row: dict[str, Any] = {"item": key[0], "size": key[1], "currency": key[2], "net_proceeds": _money(net)}
        if s.show_cost:
            row |= {"actual_input_cost": _money(spent), "contribution": _money(net - spent), "margin_pct": _share(net - spent, net) if net > ZERO else None}
        rows.append(row)
    return rows


# ─── Stock ─────────────────────────────────────────────────────────────────

async def _balances(s: Scope) -> list[tuple[Location, Lot, Decimal, bool]]:
    """Balance of every lot from its signed movements up to the end date, and whether it may be used."""
    locations = {loc.id: loc for loc in await s.rows(Location)}
    lots = [x for x in (await s.by_id(Lot)).values() if x.location_id in locations]
    totals: dict[uuid.UUID, Decimal] = {}
    for m in await s.rows(Movement):
        if s.date_to is None or s.trading_day(m.occurred_at, m.outlet_id) <= s.date_to:
            totals[m.lot_id] = totals.get(m.lot_id, ZERO) + _dec(m.signed_qty)
    result = []
    for lot in lots:
        loc = locations[lot.location_id]
        day = s.date_to or s.trading_day(datetime.now(timezone.utc), loc.outlet_id)
        usable = lot.state_code == "eligible" and (lot.expiry is None or lot.expiry >= day) and loc.location_type in {"store", "prep"}
        result.append((loc, lot, totals.get(lot.id, ZERO), usable))
    return result


async def _inventory(s: Scope) -> list[dict[str, Any]]:
    """RPT-09"""
    s.columns = ["outlet", "location", "sku", "ingredient", "base_unit", "physical", "available"] + (["stock_value"] if s.show_cost else [])
    ingredients = await s.by_id(Ingredient)
    groups: dict[tuple, list[Decimal]] = {}
    for loc, lot, balance, usable in await _balances(s):
        g = groups.setdefault((s.code(loc.outlet_id), loc.location_code, lot.ingredient_id), [ZERO, ZERO, ZERO])
        g[0] += balance
        g[1] += balance if usable else ZERO
        g[2] += balance * _dec(lot.unit_cost)
    rows = []
    for key, g in sorted(groups.items(), key=lambda x: (x[0][0], x[0][1], ingredients[x[0][2]].sku)):
        ing = ingredients[key[2]]
        row = {
            "outlet": key[0], "location": key[1], "sku": ing.sku, "ingredient": ing.name, "base_unit": ing.base_unit,
            "physical": float(g[0]), "available": float(g[1]),
        }
        if s.show_cost:
            row["stock_value"] = _money(g[2])
        rows.append(row)
    return rows


async def _reorder(s: Scope) -> list[dict[str, Any]]:
    """RPT-10: available stock against the minimum; ordered but undelivered supply is shown, not added."""
    s.columns = ["sku", "ingredient", "base_unit", "available", "reorder_level", "open_supply", "needs_reorder"]
    available: dict[uuid.UUID, Decimal] = {}
    for _, lot, balance, usable in await _balances(s):
        if usable:
            available[lot.ingredient_id] = available.get(lot.ingredient_id, ZERO) + balance
    packs: dict[str, Decimal] = {}
    for po in await s.rows(PurchaseOrder, PurchaseOrder.status == "approved"):
        for line in po.ordered_lines or []:
            packs[str(line["ingredient_id"])] = packs.get(str(line["ingredient_id"]), ZERO) + _dec(line.get("packs_outstanding"))
    rows = []
    for ing in sorted((await s.by_id(Ingredient)).values(), key=lambda x: x.sku):
        if not ing.active:
            continue
        have = available.get(ing.id, ZERO)
        rows.append(
            {
                "sku": ing.sku, "ingredient": ing.name, "base_unit": ing.base_unit, "available": float(have), "reorder_level": float(ing.reorder_level),
                "open_supply": float(packs.get(str(ing.id), ZERO) * _dec(ing.purchase_pack)), "needs_reorder": have <= _dec(ing.reorder_level),
            }
        )
    return rows


async def _waste(s: Scope) -> list[dict[str, Any]]:
    """RPT-12"""
    s.columns = ["outlet", "reason", "ingredient", "base_unit", "stock_deducted", "already_issued"] + (["cost"] if s.show_cost else [])
    lots, ingredients = await s.by_id(Lot), await s.by_id(Ingredient)
    groups: dict[tuple, list[Decimal]] = {}
    for w in await s.rows(Waste):
        if w.lot_id not in lots or not s.covers_time(w.created_at, w.outlet_id):
            continue
        g = groups.setdefault((s.code(w.outlet_id), w.reason_code, lots[w.lot_id].ingredient_id), [ZERO, ZERO, ZERO])
        g[1 if w.already_issued else 0] += _dec(w.quantity)
        g[2] += _dec(w.cost_amount)
    rows = []
    for key, g in groups.items():
        ing = ingredients[key[2]]
        row = {
            "outlet": key[0], "reason": key[1], "ingredient": ing.name, "base_unit": ing.base_unit,
            "stock_deducted": float(g[0]), "already_issued": float(g[1]),
        }
        if s.show_cost:
            row["cost"] = float(q_money(g[2], "0.0001"))
        rows.append(row)
    return sorted(rows, key=lambda r: (r["outlet"], r["reason"], r["ingredient"]))


async def _count_variance(s: Scope) -> list[dict[str, Any]]:
    """RPT-13: the last pass per ingredient against the book balance at the cutoff."""
    s.columns = ["count_no", "sku", "ingredient", "base_unit", "expected", "counted", "variance", "final_pass", "corrected", "pending_correction"]
    counts = {c.id: c for c in await s.rows(Count) if s.covers_time(c.cutoff_at, c.outlet_id)}
    # Expected quantities stay hidden while a blind count is still running (FR-100).
    counts = {k: c for k, c in counts.items() if not c.blind_mode or c.status not in {"planned", "frozen"}}
    ingredients = await s.by_id(Ingredient)
    final: dict[tuple, CountLine] = {}
    for line in sorted((await s.by_id(CountLine)).values(), key=lambda x: x.pass_no):
        if line.count_id in counts:
            final[(line.count_id, line.ingredient_id)] = line
    corrections: dict[uuid.UUID, list[Decimal]] = {}
    for a in await s.rows(Adjustment):
        corrections.setdefault(a.line_id, [ZERO, ZERO])[0 if a.status == "posted" else 1] += _dec(a.delta)
    rows = []
    for (count_id, ingredient_id), line in final.items():
        ing, (applied, pending) = ingredients[ingredient_id], corrections.get(line.id, [ZERO, ZERO])
        rows.append(
            {
                "count_no": counts[count_id].doc_no, "sku": ing.sku, "ingredient": ing.name, "base_unit": ing.base_unit, "expected": float(line.expected_qty),
                "counted": float(line.counted_qty), "variance": float(line.variance_qty), "final_pass": line.pass_no,
                "corrected": float(applied), "pending_correction": float(pending),
            }
        )
    return rows


async def _purchase_fulfilment(s: Scope) -> list[dict[str, Any]]:
    """RPT-14: ordered, accepted and reversed quantities, all in the ingredient's base unit."""
    s.columns = ["po_no", "status", "ingredient", "base_unit", "ordered", "accepted", "reversed", "outstanding"]
    ingredients = await s.by_id(Ingredient)
    received: dict[tuple, list[Decimal]] = {}
    for grn in await s.rows(GoodsReceipt, GoodsReceipt.status.in_(["posted", "reversed"])):
        for line in grn.accepted_lines or []:
            g = received.setdefault((grn.purchase_id, str(line["ingredient_id"])), [ZERO, ZERO])
            packs = _dec(line.get("packs_accepted", line.get("quantity")))
            g[0] += packs
            g[1] += packs if grn.status == "reversed" else ZERO
    rows = []
    for po in await s.rows(PurchaseOrder, PurchaseOrder.status.in_(["approved", "received", "closed"])):
        if not s.covers_time(po.created_at, po.outlet_id):
            continue
        for line in po.ordered_lines or []:
            ing = ingredients[uuid.UUID(str(line["ingredient_id"]))]
            pack = _dec(ing.purchase_pack)
            ordered = _dec(line.get("packs_ordered"))
            accepted, reversed_packs = received.get((po.id, str(ing.id)), [ZERO, ZERO])
            rows.append(
                {
                    "po_no": po.doc_no, "status": po.status, "ingredient": ing.name, "base_unit": ing.base_unit, "ordered": float(ordered * pack),
                    "accepted": float(accepted * pack), "reversed": float(reversed_packs * pack),
                    "outstanding": float(max(ZERO, ordered - accepted + reversed_packs) * pack),
                }
            )
    return rows


async def _transfer_differences(s: Scope) -> list[dict[str, Any]]:
    """RPT-17: each line sent, what arrived and what is still unresolved."""
    s.columns = ["transfer_no", "from", "to", "ingredient", "base_unit", "sent", "received", "unresolved", "status"]
    locations, ingredients = await s.by_id(Location), await s.by_id(Ingredient)
    rows = []
    for tr in await s.rows(Transfer, Transfer.status != "draft"):
        origin, target = locations[tr.from_id], locations[tr.to_id]
        if not {origin.outlet_id, target.outlet_id} & set(s.outlets) or not s.covers_time(tr.created_at, origin.outlet_id):
            continue
        arrived = {str(x["ingredient_id"]): _dec(x["received_qty"]) for x in tr.received_lines or []}
        for line in tr.lines or []:
            ing = ingredients[uuid.UUID(str(line["ingredient_id"]))]
            sent, got = _dec(line["quantity"]), arrived.get(str(line["ingredient_id"]), ZERO)
            rows.append(
                {
                    "transfer_no": tr.doc_no, "from": origin.location_code, "to": target.location_code, "ingredient": ing.name, "base_unit": ing.base_unit,
                    "sent": float(sent), "received": float(got), "unresolved": 0.0 if tr.status == "received" else float(sent - got), "status": tr.status,
                }
            )
    return rows


# ─── Delivery, loyalty, exceptions ─────────────────────────────────────────

async def _delivery_remittance(s: Scope) -> list[dict[str, Any]]:
    """RPT-15: expected remittance against money received; orders without a settlement are flagged."""
    s.columns = ["partner", "external_ref", "currency", "gross", "fees", "expected", "received", "shortage", "status"]
    settlements: dict[uuid.UUID, list[PartnerSettlement]] = {}
    for ps in await s.rows(PartnerSettlement):
        settlements.setdefault(ps.channel_order_id, []).append(ps)
    rows = []
    for co in await s.rows(ChannelOrder, ChannelOrder.status == "accepted"):
        if not s.covers_time(co.created_at, co.outlet_id):
            continue
        head = {"partner": co.partner_code, "external_ref": co.external_ref}
        if co.id not in settlements:
            rows.append(head | {"currency": None, "gross": None, "fees": None, "expected": None, "received": None, "shortage": None, "status": "no settlement"})
        for ps in settlements.get(co.id, []):
            rows.append(
                head
                | {
                    "currency": ps.currency, "gross": _money(_dec(ps.gross)), "fees": _money(_dec(ps.fee)), "expected": _money(_dec(ps.net)),
                    "received": _money(_dec(ps.received)) if ps.received is not None else None,
                    "shortage": _money(_dec(ps.net) - _dec(ps.received)), "status": ps.status,
                }
            )
    return rows


async def _loyalty(s: Scope) -> list[dict[str, Any]]:
    """RPT-16"""
    s.columns = ["customer_no", "member", "earned", "redeemed", "reversed", "net_points", "current_balance"]
    totals: dict[uuid.UUID, dict[str, int]] = {}
    for e in (await s.by_id(PointEvent)).values():
        if s.covers(compute_trading_date(e.created_at)):
            t = totals.setdefault(e.customer_id, {})
            t[e.event_type] = t.get(e.event_type, 0) + e.points
    customers = await s.by_id(Customer)
    return [
        {
            "customer_no": customers[c].customer_no, "member": customers[c].name, "earned": t.get("award", 0), "redeemed": -t.get("redeem", 0),
            "reversed": -t.get("reverse", 0), "net_points": sum(t.values()), "current_balance": customers[c].points_balance,
        }
        for c, t in totals.items()
    ]


DECISION_WORDS = ("APPROVED", "REJECTED", "VOIDED", "CANCELLED", "REVERSED", "REVIEWED", "VERIFIED_MANUALLY", "ACCEPTED", "REFUND_CONFIRMED", "SUSPENDED", "SETTLED")


async def _manager_exceptions(s: Scope) -> list[dict[str, Any]]:
    """RPT-18: decisions per source record and person, applied and rejected counted apart."""
    s.columns = ["last_at", "decision", "source", "actor", "applied", "rejected", "reviewed_by"]
    groups: dict[tuple, dict[str, Any]] = {}
    for e in sorted(await s.rows(AuditEvent), key=lambda x: str(x.occurred_at)):
        if not any(word in e.action_code for word in DECISION_WORDS) or not s.covers_time(e.occurred_at, e.outlet_id):
            continue
        g = groups.setdefault((e.action_code, e.source_ref, e.actor_ref), {"applied": 0, "rejected": 0})
        g["rejected" if "REJECTED" in e.action_code else "applied"] += 1
        g["last_at"], g["reviewed_by"] = e.occurred_at.isoformat(), e.reviewed_by
    rows = [{"decision": k[0], "source": k[1], "actor": k[2], **g} for k, g in groups.items()]
    return sorted(rows, key=lambda r: r["last_at"], reverse=True)


BUILDERS: dict[str, Callable[[Scope], Awaitable[list[dict[str, Any]]]]] = {
    "RPT-01": _daily_sales,
    "RPT-02": _menu_mix,
    "RPT-03": _modifier_uptake,
    "RPT-04": _table_turnover,
    "RPT-05": _preparation_time,
    "RPT-06": _voids_and_remakes,
    "RPT-07": _tender_reconciliation,
    "RPT-08": _drawer_variance,
    "RPT-09": _inventory,
    "RPT-10": _reorder,
    "RPT-11": _recipe_margin,
    "RPT-12": _waste,
    "RPT-13": _count_variance,
    "RPT-14": _purchase_fulfilment,
    "RPT-15": _delivery_remittance,
    "RPT-16": _loyalty,
    "RPT-17": _transfer_differences,
    "RPT-18": _manager_exceptions,
}


def visible_reports(ctx: CurrentUserContext) -> list[dict[str, str]]:
    """Reports whose source records the viewer may read."""
    return [r for r in REPORT_CATALOGUE if _may_read(ctx, r)]


def _may_read(ctx: CurrentUserContext, report: dict[str, str]) -> bool:
    return ctx.can(report["permission"].split(".")[0], "view")


async def execute_report(
    db: AsyncSession,
    ctx: CurrentUserContext,
    report_code: str,
    outlet_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    """Run one report for the viewer's outlets (FR-129) and return its rows with the filters that produced them."""
    meta = next((r for r in REPORT_CATALOGUE if r["code"] == report_code), None)
    if not meta:
        raise AppError(404, "REPORT_NOT_FOUND", f"Unknown report code '{report_code}'.")
    if not _may_read(ctx, meta):
        raise AppError(403, "PERMISSION_DENIED", f"This report needs the permission {meta['permission']}.")
    if date_from and date_to and date_from > date_to:
        raise AppError(422, "INVALID_PERIOD", "The start date must not be after the end date.")
    if outlet_id is not None and outlet_id not in ctx.scope_outlet_ids:
        raise AppError(403, "REPORT_OUTLET_FORBIDDEN", "Viewer cannot run reports for an unassigned outlet (FR-129 / BR-RPT-01).")
    ids = [outlet_id] if outlet_id is not None else list(ctx.scope_outlet_ids)
    outlets = {o.id: o for o in (await db.execute(select(Outlet).where(Outlet.id.in_(ids)))).scalars().all()}

    scope = Scope(db, ctx, outlets, date_from, date_to, ctx.can_view_cost)
    rows = await BUILDERS[report_code](scope)
    return {
        "report_code": meta["code"],
        "title": meta["title"],
        "domain": meta["domain"],
        "cost_visible": scope.show_cost,
        "scoped_outlets": sorted(o.code for o in outlets.values()),
        "date_from": date_from.isoformat() if date_from else None,
        "date_to": date_to.isoformat() if date_to else None,
        "cutoff_at": datetime.now(timezone.utc).isoformat(),
        "columns": scope.columns,
        "row_count": len(rows),
        "rows": rows,
    }


def _plain_cell(value: Any) -> Any:
    """Text that starts like a formula is stored as text, so a guest's name can never run in a spreadsheet."""
    if isinstance(value, (dict, list)):
        value = str(value)
    if isinstance(value, str) and value[:1] in {"=", "+", "-", "@"}:
        return "'" + value
    return value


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
        ws.append([_plain_cell(r.get(c)) for c in cols])

    for col in ws.columns:
        max_len = max((len(str(c.value or "")) for c in col), default=12)
        ws.column_dimensions[col[0].column_letter].width = min(42, max(12, max_len + 4))

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
