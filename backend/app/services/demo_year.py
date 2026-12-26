"""
Sample history: one year of realistic trading for the two seeded outlets, so dashboards, lists and reports have something to show.

    python -m app.services.demo_year              # show what would be loaded, change nothing
    python -m app.services.demo_year --load       # load it (one transaction, only once per database)

The history ends the day before the first order already in the database. Existing records are not changed, except that the
document counters move on, so numbers stay unique. Every record follows the same rules as the live screens: receipts equal
their tenders, lots equal the sum of their movements, drawers equal float plus cash entries, and every journal balances.
"""
import argparse
import asyncio
from collections import defaultdict, deque
from collections.abc import Callable
from datetime import date, datetime, time, timedelta, timezone
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
import random
from typing import Any
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import bindparam, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.models.bil_pay_fin import (
    CashEntry, Check, CheckLine, Closing, FxRate, Journal, PaymentEvent, Receipt, Refund, Shift, Tender,
)
from app.models.flr_ord_kds import (
    DiningTable, Handoff, LineOption, Order, OrderLine, Remake, Station, TableSession, Ticket, TicketItem,
)
from app.models.iam_mnu_prc import (
    DocumentSequence, MenuItem, ModifierGroup, Offer, Option, Outlet, Override, Terminal, User, Variant,
)
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import (
    Adjustment, AuditEvent, ChannelOrder, Consent, Count, CountLine, Customer, Dispatch, GoodsReceipt, Ingredient, Location, Lot,
    LoyaltyRule, Movement, PartnerSettlement, PickupQueue, PointEvent, PurchaseOrder, Recipe, Supplier, Transfer, UsageEvent,
    Waste,
)
from app.services.common import CONTROL_ACCOUNTS, q_money
from app.services.pos_engine import distribute_exact_minor_units

D = Decimal
ZERO, ONE, CENT = D("0"), D("1"), D("0.01")
MARKER = "SAMPLE_HISTORY_LOADED"
METADATA = Order.metadata

# Guests per hour of the day, 07:00 to 20:59
HOURS = {7: 9, 8: 13, 9: 10, 10: 7, 11: 8, 12: 12, 13: 9, 14: 6, 15: 7, 16: 7, 17: 6, 18: 5, 19: 4, 20: 2}

# (first day, last day, factor PP01, factor SR01): the capital empties at family holidays while Siem Reap fills up
EVENTS = [
    ((12, 24), (12, 25), 1.30, 1.25), ((12, 31), (12, 31), 1.25, 1.35), ((1, 1), (1, 1), 1.15, 1.40), ((2, 16), (2, 18), 0.85, 1.25),
    ((3, 8), (3, 8), 1.20, 1.10), ((4, 13), (4, 16), 0.50, 1.60), ((5, 1), (5, 1), 1.10, 1.15), ((10, 10), (10, 12), 0.60, 1.30),
    ((11, 9), (11, 9), 1.15, 1.10), ((11, 23), (11, 25), 1.45, 1.15),
]
SEASON = {
    "PP01": {1: 1.02, 2: 1.04, 3: 1.06, 4: 1.04, 5: 1.02, 6: 0.95, 7: 0.93, 8: 0.94, 9: 0.92, 10: 0.97, 11: 1.05, 12: 1.08},
    "SR01": {1: 1.22, 2: 1.18, 3: 1.05, 4: 0.95, 5: 0.82, 6: 0.78, 7: 0.88, 8: 0.90, 9: 0.75, 10: 0.90, 11: 1.15, 12: 1.25},
}
WEEKDAY = {"PP01": [0.95, 0.93, 0.96, 1.0, 1.10, 1.18, 1.05], "SR01": [0.93, 0.93, 0.95, 0.98, 1.05, 1.15, 1.12]}
ORDERS_PER_DAY = {"PP01": (38, 54), "SR01": (18, 31)}  # first and last day; the business grows in between

MENU = {"PP01": {("MNU-LATTE", "LRG"): 30, ("MNU-LATTE", "REG"): 17, ("MNU-AMER", "LRG"): 20, ("MNU-MATCHA", "LRG"): 12, ("MNU-SAND", "STD"): 11, ("MNU-CAKE", "SLICE"): 7, ("MNU-COMBO-01", "SET"): 5}}
# Siem Reap has no kitchen, so it sells drinks and cake only.
MENU["SR01"] = {("MNU-LATTE", "LRG"): 33, ("MNU-LATTE", "REG"): 18, ("MNU-AMER", "LRG"): 22, ("MNU-MATCHA", "LRG"): 16, ("MNU-CAKE", "SLICE"): 11}

# sku: (supplier code, days of stock at which to order, days to order up to, delivery days, shelf life, first and last pack price)
SUPPLY = {
    "ING-BEANS": ("SUP-MKR-01", 5, 14, 2, 120, 11.40, 12.60), "ING-SYRUP": ("SUP-MKR-01", 7, 30, 2, 180, 4.40, 4.60),
    "ING-DAIRY": ("SUP-KHM-02", 2.5, 7, 1, 12, 1.74, 1.86), "ING-OAT": ("SUP-KHM-02", 5, 20, 1, 60, 3.10, 3.30),
    "ING-BREAD": ("SUP-AFF-03", 2, 3.5, 1, 5, 4.40, 4.60), "ING-CHICKEN": ("SUP-AFF-03", 2, 4, 1, 6, 8.30, 8.90),
}
STOCKED = {"PP01": list(SUPPLY), "SR01": ["ING-BEANS", "ING-SYRUP", "ING-DAIRY", "ING-OAT"]}
FIRST_GUESS = {"ING-BEANS": 700, "ING-SYRUP": 60, "ING-DAIRY": 5000, "ING-OAT": 1300, "ING-BREAD": 8, "ING-CHICKEN": 1000}

PARTNERS = [("FoodPanda", "FP", D("0.18")), ("GrabFood", "GF", D("0.15"))]
ADDRESSES = ["St. 63, BKK1", "St. 310, Toul Svay Prey", "St. 271, Toul Tumpung", "Norodom Blvd, Daun Penh", "St. 598, Toul Kork", "Koh Pich, Chamkarmon"]
SR_ADDRESSES = ["Sivutha Blvd, Svay Dangkum", "Charles de Gaulle Ave", "Wat Bo Road, Sala Kamreuk", "Pub Street area"]
FAMILY = ["Chan", "Chea", "Heng", "Keo", "Kim", "Lim", "Ly", "Mao", "Meas", "Nhem", "Ouk", "Pich", "Prak", "Ros", "Sam", "Sok", "Sin", "Tep", "Touch", "Yim"]
GIVEN = ["Bopha", "Chanthou", "Dara", "Kunthea", "Leakena", "Makara", "Nary", "Phalla", "Pisey", "Rachana", "Ratana", "Samnang", "Seyha", "Sophea", "Sreymom", "Sovann", "Thida", "Vanna", "Vibol", "Vichea"]
NOTES = ["Less ice", "No ice", "Less sweet", "Extra hot", "No onion", "Cut in half"]
VOID_REASONS = ["Guest changed the order", "Entered twice", "Wrong size selected", "Guest left before preparation"]
REMAKE_REASONS = ["Wrong milk used", "Drink spilled at pickup", "Served cold", "Guest allergy, prepared again"]
REFUND_REASONS = ["Item not as ordered", "Waited too long", "Item returned", "Charged for a missing item"]


class SampleHistoryError(RuntimeError):
    """The history cannot be loaded into this database."""


def _weighted(rng: random.Random, options: dict[Any, float]) -> Any:
    return rng.choices(list(options), weights=list(options.values()))[0]


class YearBuilder:
    def __init__(self, db: AsyncSession, first: date, last: date, scale: float, seed: int) -> None:
        self.db, self.first, self.last, self.scale = db, first, last, scale
        self.rng = random.Random(seed)
        self.span = max(1, (last - first).days)
        self.pending: dict[str, list[dict[str, Any]]] = defaultdict(list)
        self.written: dict[str, int] = defaultdict(int)
        self.numbers: dict[tuple[str, str, str], int] = {}
        self.used_numbers: set[tuple[str, str, str]] = set()
        self.templates: dict[str, tuple[dict[str, Any], dict[str, Callable[[Any], Any]]]] = {}
        self.shelf: dict[tuple[uuid.UUID, uuid.UUID], list[dict[str, Any]]] = defaultdict(list)
        self.all_lots: list[dict[str, Any]] = []
        self.usage: dict[tuple[str, str], deque[float]] = {}
        self.today_usage: dict[tuple[str, str], float] = defaultdict(float)
        self.supply: list[dict[str, Any]] = []
        self.transfers: list[dict[str, Any]] = []
        self.unpaid_partner: list[tuple[dict[str, Any], date]] = []
        self.members: list[dict[str, Any]] = []

    # ─── Rows ──────────────────────────────────────────────────────────────

    def new_id(self) -> uuid.UUID:
        return uuid.UUID(int=self.rng.getrandbits(128), version=4)

    def _template(self, model: Any) -> tuple[dict[str, Any], dict[str, Callable[[Any], Any]]]:
        name = model.__tablename__
        if name not in self.templates:
            fixed, made = {}, {}
            for column in model.__table__.columns:
                if column.default is None:
                    fixed[column.name] = None
                elif column.default.is_callable:
                    made[column.name] = column.default.arg
                else:
                    fixed[column.name] = column.default.arg
            self.templates[name] = (fixed, made)
        return self.templates[name]

    def add(self, model: Any, at: datetime, by: uuid.UUID | None, **values: Any) -> dict[str, Any]:
        row = self.make(model, at, by, **values)
        self.pending[model.__tablename__].append(row)
        return row

    def make(self, model: Any, at: datetime, by: uuid.UUID | None, **values: Any) -> dict[str, Any]:
        fixed, made = self._template(model)
        unknown = values.keys() - fixed.keys() - made.keys()
        if unknown:
            raise TypeError(f"{model.__tablename__} has no column {sorted(unknown)}")
        row = dict(fixed)
        row |= {"id": self.new_id(), "tenant_id": self.tenant_id, "created_at": at, "created_by": by}
        if "updated_at" in made:
            row["updated_at"] = at
        row |= values
        for key, factory in made.items():
            if key not in row:
                row[key] = factory(None)
        return row

    def number(self, outlet: str, kind: str, day: date, width: int = 4) -> str:
        key = (outlet, kind, str(day.year))
        self.numbers[key] = self.numbers.get(key, 0) + 1
        self.used_numbers.add(key)
        return f"{outlet}-{kind}-{day.year}-{self.numbers[key]:0{width}d}"

    def audit(self, at: datetime, outlet: Outlet, actor: User, action: str, ref: Any, detail: dict[str, Any]) -> None:
        self.add(AuditEvent, at, actor.id, outlet_id=outlet.id, actor_ref=actor.login_name, action_code=action, source_ref=str(ref), occurred_at=at, before_after=detail)

    def journal(self, at: datetime, day: date, outlet: Outlet, by: uuid.UUID, ref: str, text: str, lines: list[tuple[str, Decimal, Decimal]]) -> None:
        kept = [line for line in lines if line[1] or line[2]]
        if sum((x[1] for x in kept), ZERO) != sum((x[2] for x in kept), ZERO):
            raise AssertionError(f"Journal {ref} does not balance")
        for code, debit, credit in kept:
            self.add(
                Journal, at, by, outlet_id=outlet.id, event_ref=ref, account_code=code, account_name=CONTROL_ACCOUNTS[code], debit=debit,
                credit=credit, currency=outlet.base_currency, posting_date=day, description=text,
            )

    async def flush(self) -> None:
        for table in METADATA.sorted_tables:
            rows = self.pending.pop(table.name, [])
            for start in range(0, len(rows), 2000):
                await self.db.execute(insert(table), rows[start:start + 2000])
            self.written[table.name] += len(rows)

    # ─── Set-up ────────────────────────────────────────────────────────────

    async def load_master_data(self) -> None:
        async def everything(model: Any) -> list[Any]:
            return list((await self.db.execute(select(model))).scalars().all())

        self.outlets = {o.code: o for o in await everything(Outlet) if o.code in ORDERS_PER_DAY}
        if set(self.outlets) != set(ORDERS_PER_DAY):
            raise SampleHistoryError("The demo outlets PP01 and SR01 are missing. Load the initial data first.")
        self.tenant_id = self.outlets["PP01"].tenant_id
        self.zone = ZoneInfo(self.outlets["PP01"].zone)
        users = {u.login_name: u for u in await everything(User)}
        self.staff = {
            "PP01": {k: users[k] for k in ("cashier", "server", "barista", "supervisor", "stock", "buyer", "finance")},
            # Only the administrator has grants for Siem Reap; approvals stay with a second person.
            "SR01": {k: users["admin"] for k in ("cashier", "server", "barista", "stock", "buyer")} | {"supervisor": users["supervisor"], "finance": users["finance"]},
        }
        code_of = {o.id: c for c, o in self.outlets.items()}
        self.terminal = {}
        for t in sorted(await everything(Terminal), key=lambda x: x.terminal_code):
            if t.outlet_id in code_of:
                self.terminal.setdefault(code_of[t.outlet_id], t)
        stations = await everything(Station)
        self.station = {(code_of[s.outlet_id], s.code): s for s in stations if s.outlet_id in code_of}
        self.location = {x.location_code: x for x in await everything(Location)}
        self.store = {"PP01": self.location["PP01-STORE"], "SR01": self.location["SR01-STORE"]}
        self.tables = await everything(DiningTable)
        self.items = {i.id: i for i in await everything(MenuItem)}
        self.variants = {(self.items[v.item_id].sku, v.size_code): v for v in await everything(Variant)}
        group_item = {g.id: self.items[g.item_id].sku for g in await everything(ModifierGroup)}
        self.options = {o.option_code: o for o in await everything(Option) if group_item[o.group_id] == "MNU-LATTE"}
        self.recipes = {r.variant_id: r for r in await everything(Recipe) if r.variant_id and r.status == "published"}
        self.ingredients = {i.sku: i for i in await everything(Ingredient)}
        self.sku_of = {i.id: s for s, i in self.ingredients.items()}
        self.fx = next(f for f in await everything(FxRate) if f.from_currency == "USD" and f.to_currency == "KHR" and f.published)
        self.rule = next(r for r in await everything(LoyaltyRule) if r.published)
        self.offers = list(await everything(Offer))
        self.suppliers = {s.supplier_code: s.id for s in await everything(Supplier)}
        for s in (await self.db.execute(select(DocumentSequence).with_for_update())).scalars():
            self.numbers[(s.outlet_code, s.doc_type, s.period_key)] = s.current_value

    def instant(self, day: date, hour: int, minute: int = 0, second: int = 0) -> datetime:
        return datetime.combine(day, time(hour, minute, second), tzinfo=self.zone).astimezone(timezone.utc)

    def opening_records(self) -> None:
        """A third supplier, past promotions, and the stock on the shelves before the first day."""
        at = self.instant(self.first, 5)
        if "SUP-AFF-03" not in self.suppliers:
            row = self.add(
                Supplier, at, self.staff["PP01"]["buyer"].id, supplier_code="SUP-AFF-03", name="Angkor Fresh Foods (Bakery & Poultry)",
                contact_phone="+855 00 000 003", currency="USD",
            )
            self.suppliers["SUP-AFF-03"] = row["id"]
        have = {o.code for o in self.offers}
        for code, name, name_km, start, end, amount in [
            ("KNY-2DRINK", "Khmer New Year: USD 1.00 off two drinks", "ចូលឆ្នាំខ្មែរ៖ បញ្ចុះ $1.00 ពេលទិញភេសជ្ជៈ ២", (4, 8), (4, 19), "1.00"),
            ("RAINY-2DRINK", "Rainy season: USD 0.75 off two drinks", "រដូវវស្សា៖ បញ្ចុះ $0.75 ពេលទិញភេសជ្ជៈ ២", (7, 1), (8, 31), "0.75"),
            ("WATERFEST-2DRINK", "Water Festival: USD 1.00 off two drinks", "បុណ្យអុំទូក៖ បញ្ចុះ $1.00 ពេលទិញភេសជ្ជៈ ២", (11, 20), (11, 27), "1.00"),
        ]:
            for year in range(self.first.year, self.last.year + 1):
                if code not in have and date(year, *start) >= self.first and date(year, *end) <= self.last:
                    row = self.make(
                        Offer, at, self.staff["PP01"]["supervisor"].id, code=code, name=name, name_km=name_km, starts_at=self.instant(date(year, *start), 0),
                        ends_at=self.instant(date(year, *end), 0), eligibility={"min_qty": 2, "categories": ["Coffee", "Beverage"]}, amount=D(amount),
                        stacking_code="EXCLUSIVE", active=True,
                    )
                    self.pending[Offer.__tablename__].append(row)
                    self.offers.append(Offer(**{k: row[k] for k in ("code", "starts_at", "ends_at", "eligibility", "amount", "active")}))
        for code, outlet in self.outlets.items():
            value = ZERO
            for sku in STOCKED[code]:
                guess = FIRST_GUESS[sku] * (1.0 if code == "PP01" else 0.55) * self.scale
                self.usage[(code, sku)] = deque([guess] * 7, maxlen=7)
                qty, cost = self._packs(sku, guess * SUPPLY[sku][2]) * D(self.ingredients[sku].purchase_pack), self._pack_price(sku, self.first)
                unit = (cost / D(self.ingredients[sku].purchase_pack)).quantize(D("0.000001"))
                self._new_lot(code, self.store[code], sku, qty, unit, f"OPEN-{code}-{sku[4:]}", self.first, at, "opening", f"OPEN-{code}")
                value += qty * unit
            value = q_money(value, "0.0001")
            self.journal(at, self.first, outlet, self.staff[code]["finance"].id, f"OPENING:{code}:{self.first}", "Opening stock", [("130", value, ZERO), ("301", ZERO, value)])

    # ─── Stock ─────────────────────────────────────────────────────────────

    def _packs(self, sku: str, quantity: float) -> Decimal:
        return max(D(2), (D(str(round(quantity, 3))) / D(self.ingredients[sku].purchase_pack)).to_integral_value(rounding=ROUND_CEILING))

    def _pack_price(self, sku: str, day: date) -> Decimal:
        low, high = SUPPLY[sku][5:7]
        return D(str(round((low + (high - low) * (day - self.first).days / self.span) * 20) / 20)).quantize(CENT)

    def _new_lot(
        self, code: str, place: Location, sku: str, qty: Decimal, unit_cost: Decimal, lot_code: str, day: date, at: datetime, event: str, ref: str,
        expiry: date | None = None,
    ) -> dict[str, Any]:
        by = self.staff[code]["stock"].id
        lot = self.add(
            Lot, at, by, ingredient_id=self.ingredients[sku].id, location_id=place.id, lot_code=lot_code[:64], expiry=expiry or day + timedelta(days=SUPPLY[sku][4]),
            received_at=at, state_code="eligible", unit_cost=unit_cost, eligible_from=at, current_qty=qty,
        )
        self.all_lots.append(lot)
        self.shelf[(place.id, lot["ingredient_id"])].append(lot)
        self.shelf[(place.id, lot["ingredient_id"])].sort(key=lambda x: x["expiry"])
        self._move(lot, qty, code, at, event, ref, by)
        return lot

    def _move(self, lot: dict[str, Any], qty: Decimal, code: str, at: datetime, event: str, ref: str, by: uuid.UUID) -> uuid.UUID:
        return self.add(Movement, at, by, outlet_id=self.outlets[code].id, lot_id=lot["id"], signed_qty=qty, source_ref=ref[:64], event_type=event, occurred_at=at)["id"]

    def on_hand(self, place: Location, sku: str, day: date) -> Decimal:
        return sum((x["current_qty"] for x in self.shelf[(place.id, self.ingredients[sku].id)] if x["expiry"] >= day), ZERO)

    def take(self, code: str, place: Location, sku: str, qty: Decimal, day: date, at: datetime, event: str, ref: str, by: uuid.UUID) -> list[tuple[dict, Decimal, uuid.UUID]]:
        """First expiring lots first. The caller has checked that enough is on hand."""
        key, taken = (place.id, self.ingredients[sku].id), []
        for lot in self.shelf[key]:
            if qty <= ZERO:
                break
            part = min(lot["current_qty"], qty) if lot["expiry"] >= day else ZERO
            if part > ZERO:
                lot["current_qty"] -= part
                qty -= part
                taken.append((lot, part, self._move(lot, -part, code, at, event, ref, by)))
        if qty > ZERO:
            raise AssertionError(f"Not enough {sku} at {code} on {day}")
        self.shelf[key] = [x for x in self.shelf[key] if x["current_qty"] > ZERO]
        return taken

    def record_waste(self, code: str, lot: dict[str, Any], qty: Decimal, day: date, at: datetime, reason: str) -> None:
        by, sku = self.staff[code]["barista"].id, self.sku_of[lot["ingredient_id"]]
        cost = q_money(qty * lot["unit_cost"], "0.0001")
        row = self.add(
            Waste, at, by, outlet_id=self.outlets[code].id, lot_id=lot["id"], quantity=qty, unit_code=self.ingredients[sku].base_unit, reason_code=reason,
            already_issued=False, approved_by=self.staff[code]["supervisor"].id, cost_amount=cost,
        )
        self.journal(at, day, self.outlets[code], by, f"WASTE:{row['id'].hex[:10]}", f"Stock spoilage {reason}, lot {lot['lot_code']}", [("503", cost, ZERO), ("130", ZERO, cost)])

    def morning_stock(self, code: str, day: date) -> None:
        """Deliveries arrive, and what expired overnight is thrown away."""
        place = self.store[code]
        for po in [p for p in self.supply if p["code"] == code and p["due"] <= day]:
            self._receive(po, day)
        at = self.instant(day, 6, 40)
        for sku in STOCKED[code]:
            for lot in [x for x in self.shelf[(place.id, self.ingredients[sku].id)] if x["expiry"] < day]:
                qty, lot["current_qty"] = lot["current_qty"], ZERO
                self._move(lot, -qty, code, at, "waste", "WASTE:EXPIRED", self.staff[code]["barista"].id)
                self.record_waste(code, lot, qty, day, at, "EXPIRED")
            self.shelf[(place.id, self.ingredients[sku].id)] = [x for x in self.shelf[(place.id, self.ingredients[sku].id)] if x["current_qty"] > ZERO]

    def _receive(self, po: dict[str, Any], day: date) -> None:
        code, row, outlet = po["code"], po["row"], self.outlets[po["code"]]
        at, by = self.instant(day, 6, self.rng.randint(5, 35)), self.staff[code]["stock"].id
        first_delivery = not po["receipts"]
        lines, total, ref = [], ZERO, f"DN-{code}-{day:%y%m%d}-{row['doc_no'][-4:]}"
        for n, line in enumerate(row["ordered_lines"], start=1):
            packs = D(str(line["packs_outstanding"]))
            if first_delivery and po["short"] and n == 1 and packs > 2:
                packs -= 1
            if packs <= ZERO:
                continue
            pack, price = D(str(line["pack_size"])), D(str(line["unit_price"]))
            qty, cost = packs * pack, q_money(packs * price)
            total += cost
            lot_code = f"LOT-{ref}-{n}"
            self._new_lot(code, self.store[code], line["sku"], qty, (cost / qty).quantize(D("0.000001")), lot_code, day, at, "receipt", ref)
            line["packs_received"] = float(D(str(line["packs_received"])) + packs)
            line["packs_outstanding"] = float(D(str(line["packs_outstanding"])) - packs)
            lines.append({"ingredient_id": line["ingredient_id"], "packs_accepted": float(packs), "base_qty": float(qty), "line_total": float(cost), "lot_code": lot_code})
        po["receipts"].append(
            self.make(
                GoodsReceipt, at, by, outlet_id=outlet.id, purchase_id=row["id"], location_id=self.store[code].id, supplier_ref=ref, accepted_lines=lines, total=total,
                doc_no=self.number(code, "GRN", day), status="posted",
            )
        )
        self.journal(at, day, outlet, by, f"GRN:{ref}", f"Goods receipt {ref}", [("130", total, ZERO), ("201", ZERO, total)])
        if any(line["packs_outstanding"] for line in row["ordered_lines"]):
            po["due"] = day + timedelta(days=2)
            return
        row["status"], row["updated_at"] = "received", at
        self.supply.remove(po)
        self._emit_purchase(po)

    def _emit_purchase(self, po: dict[str, Any]) -> None:
        self.pending[PurchaseOrder.__tablename__].append(po["row"])
        self.pending[GoodsReceipt.__tablename__].extend(po["receipts"])

    def evening_orders(self, code: str, day: date) -> None:
        """Buy what runs low, one order per supplier."""
        wanted: dict[str, list[tuple[str, Decimal]]] = defaultdict(list)
        for sku in STOCKED[code]:
            supplier, low, high = SUPPLY[sku][:3]
            seen = self.usage[(code, sku)]
            daily = max(sum(seen) / len(seen), FIRST_GUESS[sku] * 0.15 * self.scale)
            if code == "SR01" and sku in {"ING-BEANS", "ING-SYRUP"}:
                low, high = 2.2, 6  # normally sent from Phnom Penh; bought locally only in need
            ready = float(self.on_hand(self.store[code], sku, day + timedelta(days=1)))
            coming = sum(line["packs_outstanding"] * line["pack_size"] for p in self.supply if p["code"] == code for line in p["row"]["ordered_lines"] if line["sku"] == sku)
            if ready + coming < daily * low:
                wanted[supplier].append((sku, self._packs(sku, daily * high - ready - coming)))
        for supplier, lines in wanted.items():
            at = self.instant(day, 21, 45)
            due = day + timedelta(days=max(SUPPLY[sku][3] for sku, _ in lines))
            ordered = [
                {
                    "ingredient_id": str(self.ingredients[sku].id), "sku": sku, "packs_ordered": float(packs), "pack_size": float(self.ingredients[sku].purchase_pack),
                    "unit_price": float(self._pack_price(sku, day)), "packs_received": 0.0, "packs_outstanding": float(packs),
                }
                for sku, packs in lines
            ]
            row = self.make(
                PurchaseOrder, at, self.staff[code]["buyer"].id, supplier_id=self.suppliers[supplier], outlet_id=self.outlets[code].id, expected_at=self.instant(due, 6),
                ordered_lines=ordered, currency="USD", total_amount=q_money(sum((D(str(x["packs_ordered"])) * D(str(x["unit_price"])) for x in ordered), ZERO)),
                approved_by=self.staff[code]["supervisor"].id, doc_no=self.number(code, "PO", day), status="approved",
            )
            self.supply.append({"code": code, "row": row, "due": due, "short": self.rng.random() < 0.04, "receipts": []})

    def move_between_outlets(self, day: date) -> None:
        """Every second Monday beans and syrup go to Siem Reap; they arrive the next day, now and then short."""
        origin, target, transit = self.store["PP01"], self.store["SR01"], self.location["PP01-TRANSIT"]
        sender, receiver = self.staff["PP01"]["stock"].id, self.staff["SR01"]["stock"].id
        for tr in [t for t in self.transfers if t["due"] <= day]:
            self.transfers.remove(tr)
            row = tr["row"]
            if tr["stage"] == "loss":
                at, loss = self.instant(day, 11), ZERO
                supervisor = self.staff["PP01"]["supervisor"]
                for lot in tr["lots"].values():
                    missing = lot["current_qty"]
                    if missing > ZERO:
                        lot["current_qty"] = ZERO
                        self._move(lot, -missing, "PP01", at, "waste", row["doc_no"], supervisor.id)
                        cost = q_money(missing * lot["unit_cost"], "0.0001")
                        loss += cost
                        self.add(
                            Waste, at, supervisor.id, outlet_id=self.outlets["PP01"].id, lot_id=lot["id"], quantity=missing,
                            unit_code=self.ingredients[self.sku_of[lot["ingredient_id"]]].base_unit, reason_code="TRANSFER_LOSS", approved_by=supervisor.id, cost_amount=cost,
                        )
                self.journal(at, day, self.outlets["PP01"], supervisor.id, f"TRF-LOSS:{row['doc_no']}", f"Transfer loss {row['doc_no']}", [("503", loss, ZERO), ("130", ZERO, loss)])
                row["discrepancy_summary"] = row["discrepancy_summary"] | {"resolution": "Bag torn on the road, confirmed by the driver"}
                row["status"], row["updated_at"] = "received", at
                self.audit(at, self.outlets["PP01"], supervisor, "TRANSFER_DIFFERENCE_SETTLED", row["id"], {"reason": "Bag torn on the road", "loss": str(loss)})
                self.pending[Transfer.__tablename__].append(row)
                continue
            at, received, differences = self.instant(day, 14, 20), [], {}
            for line in row["lines"]:
                lot, sent = tr["lots"][line["sku"]], D(str(line["quantity"]))
                got = sent - (D("250") if tr["short"] and line["sku"] == "ING-BEANS" else ZERO)
                lot["current_qty"] -= got
                self._move(lot, -got, "SR01", at, "transfer_transit_clear", row["doc_no"], receiver)
                self._new_lot("SR01", target, line["sku"], got, lot["unit_cost"], f"RCV-{row['doc_no']}-{line['sku']}", day, at, "transfer_in", row["doc_no"], lot["expiry"])
                received.append({"ingredient_id": line["ingredient_id"], "sent_qty": float(sent), "received_qty": float(got), "discrepancy": float(sent - got)})
                if sent != got:
                    differences[line["ingredient_id"]] = float(sent - got)
            row |= {"received_by": receiver, "received_lines": received, "discrepancy_summary": differences, "status": "disputed" if differences else "received", "updated_at": at}
            if differences:
                tr["stage"], tr["due"] = "loss", day + timedelta(days=3)
                self.transfers.append(tr)
            else:
                self.pending[Transfer.__tablename__].append(row)
        if day.weekday() != 0 or (day - self.first).days // 7 % 2 or day >= self.last - timedelta(days=5):
            return
        at, row_id, lines, lots, doc = self.instant(day, 9, 30), self.new_id(), [], {}, None
        for sku in ("ING-BEANS", "ING-SYRUP"):
            pack, seen = D(self.ingredients[sku].purchase_pack), self.usage[("SR01", sku)]
            need = max(0.0, sum(seen) / 7 * 16 - float(self.on_hand(target, sku, day)))
            spare = float(self.on_hand(origin, sku, day)) - sum(self.usage[("PP01", sku)]) / 7 * 3
            qty = (D(str(round(max(0.0, min(need, spare)), 3))) / pack).to_integral_value(rounding=ROUND_FLOOR) * pack
            if qty <= ZERO:
                continue
            doc = doc or self.number("PP01", "TRF", day)
            taken = self.take("PP01", origin, sku, qty, day, at, "transfer_out", doc, sender)
            unit = (sum((part * lot["unit_cost"] for lot, part, _ in taken), ZERO) / qty).quantize(D("0.000001"))
            expiry = min(lot["expiry"] for lot, _, _ in taken)
            lots[sku] = self._new_lot("PP01", transit, sku, qty, unit, f"TRN-{doc}-{sku}", day, at, "transfer_in_transit", doc, expiry)
            self.today_usage[("PP01", sku)] += float(qty)
            lines.append(
                {"ingredient_id": str(self.ingredients[sku].id), "sku": sku, "quantity": float(qty), "transit_lot_id": str(lots[sku]["id"]), "unit_cost": float(unit), "expiry": expiry.isoformat()}
            )
        if doc:
            row = self.make(
                Transfer, at, sender, id=row_id, from_id=origin.id, to_id=target.id, transit_location_id=transit.id, dispatched_by=sender, lines=lines, doc_no=doc, status="dispatched"
            )
            self.transfers.append({"row": row, "lots": lots, "due": day + timedelta(days=1), "stage": "arrive", "short": self.rng.random() < 0.14 and "ING-BEANS" in lots})

    def small_losses(self, code: str, day: date) -> None:
        if self.rng.random() > 0.22:
            return
        sku, reason, low, high = self.rng.choice([
            ("ING-DAIRY", "STEAMER_SPILL", 150, 700), ("ING-DAIRY", "STEAMER_SPILL", 150, 700), ("ING-BEANS", "GRINDER_CALIBRATION", 36, 120), ("ING-OAT", "DAMAGED_PACK", 300, 1000),
        ])
        at, qty = self.instant(day, 21, 15), D(self.rng.randrange(low, high, 2))
        if self.on_hand(self.store[code], sku, day) > qty * 3:
            for lot, part, _ in self.take(code, self.store[code], sku, qty, day, at, "waste", f"WASTE:{reason}", self.staff[code]["barista"].id):
                self.record_waste(code, lot, part, day, at, reason)

    def month_end_count(self, code: str, day: date) -> None:
        outlet, staff, place = self.outlets[code], self.staff[code], self.store[code]
        at, done = self.instant(day, 22, 20), self.instant(day, 23, 10)
        book = {sku: self.on_hand(place, sku, day) for sku in STOCKED[code]}
        row = self.add(
            Count, at, staff["stock"].id, outlet_id=outlet.id, location_id=place.id, cutoff_at=at, counted_by=staff["stock"].id, scope_code="FULL_LOCATION", blind_mode=True,
            snapshot_balances={str(self.ingredients[s].id): str(q) for s, q in book.items()}, doc_no=self.number(code, "CNT", day), status="closed", updated_at=done,
        )
        for sku, expected in book.items():
            pieces = self.ingredients[sku].base_unit == "pcs"
            off = ZERO
            if self.rng.random() < 0.45 and expected > 50:
                off = (expected * D(str(round(self.rng.uniform(-0.018, 0.005), 4)))).quantize(ONE)
            elif pieces and self.rng.random() < 0.25 and expected > 3:
                off = D(-1)
            line = self.add(
                CountLine, at, staff["stock"].id, count_id=row["id"], ingredient_id=self.ingredients[sku].id, counted_qty=expected + off, expected_qty=expected, variance_qty=off,
                observer_id=staff["stock"].id,
            )
            if off == ZERO:
                continue
            doc, by = self.number(code, "ADJ", day), staff["supervisor"].id
            if off < ZERO:
                taken = self.take(code, place, sku, -off, day, done, "adjustment", doc, by)
                value, movement = -sum((p * lot["unit_cost"] for lot, p, _ in taken), ZERO), taken[0][2]
            else:
                lot = self.shelf[(place.id, self.ingredients[sku].id)][0]
                lot["current_qty"] += off
                value, movement = off * lot["unit_cost"], self._move(lot, off, code, done, "adjustment", doc, by)
            adj = self.add(
                Adjustment, done, staff["stock"].id, outlet_id=outlet.id, line_id=line["id"], requested_by=staff["stock"].id, approved_by=by, delta=off,
                reason_code="COUNT_VARIANCE", movement_ref=str(movement), doc_no=doc, status="posted",
            )
            self.audit(done, outlet, staff["supervisor"], "ADJUSTMENT_APPROVED", adj["id"], {"doc_no": doc, "delta": str(off), "sku": sku})
            amount = q_money(abs(value), "0.0001")
            debit, credit = ("503", "130") if value < 0 else ("130", "503")
            self.journal(done, day, outlet, by, f"ADJ:{doc}", f"Count difference {doc}", [(debit, amount, ZERO), (credit, ZERO, amount)])

    # ─── Guests ────────────────────────────────────────────────────────────

    def member(self, code: str, day: date, at: datetime) -> dict[str, Any] | None:
        if self.rng.random() > 0.24:
            return None
        if len(self.members) < 20 or self.rng.random() < 6 / (len(self.members) * 0.5 + 10):
            by, n = self.staff[code]["cashier"].id, len(self.members) + 1
            guest = self.add(
                Customer, at, by, customer_no=self.number("CRM", "CUST", day), name=f"{self.rng.choice(GIVEN)} {self.rng.choice(FAMILY)}",
                phone=f"+855 00 {n // 1000:03d} {n % 1000:03d}", locale="km" if self.rng.random() < 0.7 else "en",
            )
            for purpose, share in (("pickup_notice", 0.85), ("promotional", 0.4)):
                self.add(Consent, at, by, customer_id=guest["id"], purpose=purpose, channel="sms", allowed=self.rng.random() < share, changed_at=at, recorded_by=by)
            self.members.append(guest)
            return guest
        # Early members are the regulars
        return self.members[int(len(self.members) * self.rng.random() ** 1.8)]

    def needs(self, sku: str, size: str, options: list[Option]) -> list[tuple[str, Decimal]]:
        """Ingredients of one unit, as the recipes say."""
        if sku == "MNU-SAND":
            return [("ING-BREAD", ONE), ("ING-CHICKEN", D(120))]
        if sku != "MNU-LATTE":
            return []
        codes = {o.option_code for o in options}
        milk = ("ING-OAT", D(180)) if "OAT_MILK" in codes else ("ING-DAIRY", D(180 if size == "LRG" else 150))
        result = [("ING-BEANS", D(27 if "EXTRA_SHOT" in codes else 18)), milk]
        return result + ([("ING-SYRUP", D(20))] if "VANILLA_SYRUP" in codes else [])

    def choose_lines(self, code: str, day: date, hour: int, channel: str, reserved: dict[str, Decimal]) -> list[dict[str, Any]]:
        weights = dict(MENU[code])
        if ("MNU-SAND", "STD") in weights:
            weights[("MNU-SAND", "STD")] *= 2 if 11 <= hour <= 13 else 1
            weights[("MNU-COMBO-01", "SET")] *= 3 if 11 <= hour <= 13 else 0.3
        if hour < 10:
            weights[("MNU-AMER", "LRG")] *= 1.4
        if channel == "delivery":
            weights = {k: v for k, v in weights.items() if k[0] not in {"MNU-CAKE", "MNU-COMBO-01"}}
        count = _weighted(self.rng, {1: 52, 2: 30, 3: 13, 4: 5} if channel != "delivery" else {1: 25, 2: 42, 3: 23, 4: 10})
        lines = []
        for _ in range(count):
            sku, size = _weighted(self.rng, weights)
            quantity = 2 if self.rng.random() < 0.07 else 1
            options: list[Option] = []
            if sku == "MNU-LATTE":
                options.append(self.options["OAT_MILK" if self.rng.random() < 0.16 else "DAIRY_MILK"])
                options += [self.options[c] for c, share in (("EXTRA_SHOT", 0.14), ("VANILLA_SYRUP", 0.10)) if self.rng.random() < share]
            parts = [("MNU-LATTE", "LRG", []), ("MNU-SAND", "STD", [])] if sku == "MNU-COMBO-01" else [(sku, size, options)]
            wanted: dict[str, Decimal] = defaultdict(lambda: ZERO)
            for part in parts:
                for ing, qty in self.needs(*part):
                    wanted[ing] += qty * quantity
            if any(self.on_hand(self.store[code], ing, day) < reserved[ing] + qty for ing, qty in wanted.items()):
                # Sold out: the guest takes an Americano instead.
                sku, size, options, wanted, parts = "MNU-AMER", "LRG", [], {}, [("MNU-AMER", "LRG", [])]
            for ing, qty in wanted.items():
                reserved[ing] += qty
            price = D(self.variants[(sku, size)].price)
            lines.append(
                {
                    "sku": sku, "size": size, "qty": D(quantity), "options": options, "parts": parts, "price": price,
                    "gross": q_money((price + sum((D(o.price_delta) for o in options), ZERO)) * quantity), "id": self.new_id(),
                    "note": self.rng.choice(NOTES[:4] if sku != "MNU-SAND" else NOTES[4:]) if self.rng.random() < 0.08 else None,
                }
            )
        return lines

    def discounts(self, lines: list[dict[str, Any]], at: datetime) -> list[str]:
        """Manager discount first, then the best offer in force, spread over the lines to the cent."""
        for line in lines:
            line["override"] = q_money(line["gross"] * D("0.20")) if self.rng.random() < 0.004 else ZERO
        drinks = sum((x["qty"] for x in lines if self.items[self.variants[(x["sku"], x["size"])].item_id].category in {"Coffee", "Beverage"}), ZERO)
        running = [o for o in self.offers if o.active and o.starts_at.replace(tzinfo=o.starts_at.tzinfo or timezone.utc) <= at < o.ends_at.replace(tzinfo=o.ends_at.tzinfo or timezone.utc)]
        best = max(running, key=lambda o: o.amount, default=None) if drinks >= 2 else None
        rest = [x["gross"] - x["override"] for x in lines]
        shares = distribute_exact_minor_units(min(q_money(best.amount), sum(rest, ZERO)), rest) if best else [ZERO] * len(lines)
        for line, share in zip(lines, shares):
            line["discount"] = line["override"] + share
            line["net"] = line["gross"] - line["discount"]
        return [best.code] if best else []

    def pay_split(self, total: Decimal, day: date, channel: str) -> list[tuple[str, str, Decimal]]:
        grown = (day - self.first).days / self.span
        ways = {("cash", "USD"): 36 - 8 * grown, ("cash", "KHR"): 18 - 2 * grown, ("qr", "USD"): 39 + 10 * grown, ("card", "USD"): 7}
        if channel == "delivery":
            return [("qr", "USD", total)]
        if total >= 8 and self.rng.random() < 0.04:
            part = D(int(total) // 2)
            return [("cash", "USD", part), ("qr", "USD", total - part)]
        method, currency = _weighted(self.rng, ways)
        return [(method, currency, total)]

    # ─── One order ─────────────────────────────────────────────────────────

    def order(self, code: str, day: date, at: datetime, hour: int, shifts: dict[str, dict[str, Any]]) -> None:
        rng, outlet, staff = self.rng, self.outlets[code], self.staff[code]
        cashier, barista = staff["cashier"], staff["barista"]
        channel = _weighted(rng, {"takeaway": 60, "dine_in": 24, "delivery": 16} if code == "PP01" else {"takeaway": 84, "delivery": 16})
        table = None
        if channel == "dine_in":
            free = [t for t in self.tables if self.table_free.get(t.id, at) <= at]
            table = rng.choice(free) if free and hour < 20 else None
            channel = "dine_in" if table else "takeaway"
        partner = _weighted(rng, {PARTNERS[0]: 55, PARTNERS[1]: 45}) if channel == "delivery" and rng.random() < 0.68 else None
        guest = None if partner else self.member(code, day, at)
        lines = self.choose_lines(code, day, hour, channel, defaultdict(lambda: ZERO))
        server = staff["server"] if channel == "dine_in" else cashier
        policy = "postpay" if channel == "dine_in" or partner else "prepay"
        seconds = lambda low, high: timedelta(seconds=rng.randint(low, high))  # noqa: E731

        external = f"{partner[1]}-{day:%y%m%d}-{rng.randrange(16**5):05X}" if partner else None
        order_id, doc = self.new_id(), self.number(code, "ORD", day)
        session = None
        if table is not None:
            guests = _weighted(rng, {1: 25, 2: 45, 3: 18, 4: 12})
            seated = at - seconds(120, 420)
            leaves = at + seconds(1500, 4800)
            self.table_free[table.id] = leaves + timedelta(minutes=4)
            session = self.add(
                TableSession, seated, server.id, outlet_id=outlet.id, table_id=table.id, server_id=server.id, guests=guests, opened_at=seated, closed_at=leaves,
                origin_area_id=table.area_id, doc_no=self.number(code, "SES", day), status="closed", updated_at=leaves,
            )
        cancelled = not partner and rng.random() < 0.006
        pickup = f"D-{external}"[:32] if partner else None
        if channel != "dine_in" and not partner:
            key = (code, "PICKUP", day.isoformat())
            self.numbers[key] = self.numbers.get(key, 0) + 1
            self.used_numbers.add(key)
            pickup = f"A{self.numbers[key]:03d}"
        meta = {}
        if channel == "delivery" and not partner:
            meta = {"address": rng.choice(ADDRESSES if code == "PP01" else SR_ADDRESSES), "phone": guest["phone"] if guest else "+855 00 000 000"}
        order = self.add(
            Order, at, server.id, id=order_id, outlet_id=outlet.id, terminal_id=self.terminal[code].id, session_id=session["id"] if session else None, channel=channel,
            pickup_no=pickup, business_date=day, customer_id=guest["id"] if guest else None, service_policy=policy, send_revision=0 if cancelled else 1,
            delivery_meta=meta, doc_no=doc, status="cancelled" if cancelled else "fulfilled" if partner else "closed",
        )
        for line in lines:
            self._order_line(code, order_id, line, at, server.id, sent=not cancelled)
        if cancelled:
            self.audit(at + seconds(60, 300), outlet, server, "ORDER_CANCELLED", order_id, {"reason": "Guest left before paying"})
            return

        applied_offers = [] if partner else self.discounts(lines, at)
        paid_at = at + seconds(20, 90)
        sent = at + seconds(10, 40) if policy == "postpay" else paid_at + seconds(1, 5)
        voided = None
        if policy == "postpay" and not partner and rng.random() < 0.05:
            sku, size = "MNU-AMER", "LRG"
            voided = {
                "sku": sku, "size": size, "qty": ONE, "options": [], "parts": [(sku, size, [])], "price": D(self.variants[(sku, size)].price), "id": self.new_id(), "note": None, "voided": True,
            }
            self._order_line(code, order_id, voided, at, server.id, sent=True)
            self.audit(sent + seconds(20, 50), outlet, staff["supervisor"], "ORDER_LINE_VOIDED", voided["id"], {"reason": rng.choice(VOID_REASONS), "revision": 1})
        ready = self._prepare(code, day, order, lines + ([voided] if voided else []), sent, barista)
        handed = ready + seconds(20, 240)
        order["updated_at"] = handed
        for ticket in self.order_tickets:
            ticket["status"], ticket["updated_at"] = "handed_over", handed

        if partner:
            self._partner(code, day, order, partner, external, lines, at, handed)
            return
        if policy == "postpay":
            paid_at = max(handed, session["closed_at"] - seconds(60, 300))
            session["closed_at"] = max(session["closed_at"], paid_at)
            self.table_free[table.id] = session["closed_at"] + timedelta(minutes=4)
            order["updated_at"] = paid_at
        self._bill(code, day, order, lines, guest, applied_offers, at, paid_at, shifts, cashier)
        kind = {"dine_in": "table_service", "takeaway": "counter_pickup", "delivery": "courier"}[channel]
        self.add(Handoff, handed, server.id, order_id=order_id, actor_id=server.id, handoff_type=kind, confirmed_at=handed, recipient_ref=pickup, completed=True)
        if channel == "takeaway":
            self.add(PickupQueue, sent, cashier.id, outlet_id=outlet.id, order_id=order_id, public_code=pickup, state="collected", ready_at=ready, collected_at=handed, updated_at=handed)
        if channel == "delivery":
            self._dispatch(code, day, order, meta["address"], meta["phone"], handed)

    def _order_line(self, code: str, order_id: uuid.UUID, line: dict[str, Any], at: datetime, by: uuid.UUID, sent: bool) -> None:
        variant, void = self.variants[(line["sku"], line["size"])], bool(line.get("voided"))
        item, recipe = self.items[variant.item_id], self.recipes.get(variant.id)
        line["station"] = self.station[(code, "KITCHEN" if (code, line["sku"]) == ("PP01", "MNU-SAND") else "BAR")]
        line["snapshot"] = [
            {"option_id": str(o.id), "option_code": o.option_code, "label_en": o.label_en, "label_km": o.label_km, "price_delta": float(o.price_delta), "quantity": 1}
            for o in line["options"]
        ]
        line["label"], line["label_km"] = item.label_en, item.label_km
        self.add(
            OrderLine, at, by, id=line["id"], order_id=order_id, variant_id=variant.id, quantity=line["qty"], unit_price=line["price"], recipe_id=recipe.id if recipe else None,
            note=line["note"], sent_revision=1 if sent else 0, option_snapshot={"options": line["snapshot"]}, billable_qty=ZERO if void else line["qty"],
            route_snapshot={"station_id": str(line["station"].id), "station_code": line["station"].code, "station_name": line["station"].name},
            line_state="voided" if void else "sent" if sent else "draft",
        )
        for o in line["options"]:
            self.add(LineOption, at, by, line_id=line["id"], option_id=o.id, quantity=ONE, price_delta=o.price_delta, preparation_text=o.label_en)

    def _prepare(self, code: str, day: date, order: dict[str, Any], lines: list[dict[str, Any]], sent: datetime, barista: User) -> datetime:
        """Tickets per station, preparation times and the ingredients issued at the start."""
        rng, buckets = self.rng, defaultdict(list)
        for line in lines:
            for n, (sku, size, options) in enumerate(line["parts"]):
                combo = len(line["parts"]) > 1
                station = self.station[(code, "KITCHEN" if (code, sku) == ("PP01", "MNU-SAND") else "BAR")]
                variant = self.variants[(sku, size)]
                item = self.items[variant.item_id]
                display = {
                    "label_en": f"{item.label_en} (Combo: {line['label']})" if combo else item.label_en, "label_km": item.label_km, "size_code": size,
                    "options": [] if combo else line["snapshot"], "note": line["note"],
                }
                buckets[station.id].append((line, sku, size, options, f"{line['id']}:r1" + (f":combo{n}" if combo else ""), display))
        self.order_tickets, latest = [], sent
        for station_id, entries in buckets.items():
            ticket_id, doc = self.new_id(), self.number(code, "TKT", day)
            seen, clock, first_start = sent + timedelta(seconds=rng.randint(5, 45)), None, None
            clock = seen + timedelta(seconds=rng.randint(5, 100))
            ready = clock
            for line, sku, size, options, attempt, display in entries:
                if line.get("voided"):
                    self.add(TicketItem, sent, barista.id, ticket_id=ticket_id, line_id=line["id"], quantity=line["qty"], state_code="cancelled", attempt_key=attempt, item_display=display)
                    continue
                low, high = {"MNU-SAND": (230, 520), "MNU-CAKE": (25, 70), "MNU-AMER": (60, 150)}.get(sku, (85, 230))
                started, done = clock, clock + timedelta(seconds=int(rng.triangular(low, high * 1.4, low * 1.25)))
                first_start = first_start or started
                item_id = self.new_id()
                ticket_item = self.add(
                    TicketItem, sent, barista.id, id=item_id, ticket_id=ticket_id, line_id=line["id"], quantity=line["qty"], state_code="ready", attempt_key=attempt,
                    started_at=started, ready_at=done, item_display=display, updated_at=done,
                )
                need = [(ing, qty * line["qty"]) for ing, qty in self.needs(sku, size, options)]
                used = self._issue(code, day, item_id, attempt, doc, need, started, barista)
                if need and rng.random() < 0.007 and all(self.on_hand(self.store[code], ing, day) > qty * 4 for ing, qty in need):
                    done = self._remake(code, day, ticket_item, need, used, doc, done, barista)
                clock, ready = started + (done - started) * 0.6, max(ready, done)
            self.order_tickets.append(
                self.add(
                    Ticket, sent, order["created_by"], id=ticket_id, outlet_id=self.outlets[code].id, station_id=station_id, order_id=order["id"], send_key=f"{order['id']}:rev:1", sent_at=sent,
                    acknowledged_at=seen, started_at=first_start, ready_at=ready, doc_no=doc, status="handed_over",
                )
            )
            latest = max(latest, ready)
        return latest

    def _issue(self, code: str, day: date, item_id: uuid.UUID, attempt: str, ticket_no: str, need: list[tuple[str, Decimal]], at: datetime, by: User) -> list[tuple[dict, Decimal]]:
        used, cost, n = [], ZERO, 0
        for sku, qty in need:
            self.today_usage[(code, sku)] += float(qty)
            for lot, part, movement in self.take(code, self.store[code], sku, qty, day, at, "usage", str(item_id), by.id):
                self.add(
                    UsageEvent, at, by.id, outlet_id=self.outlets[code].id, ticket_item_id=item_id, ingredient_id=lot["ingredient_id"], lot_id=lot["id"], quantity=part,
                    unit_cost=lot["unit_cost"], event_key=f"usage:{attempt}:{lot['ingredient_id']}:{lot['id']}:{n}", movement_id=movement,
                )
                used.append((lot, part))
                cost += part * lot["unit_cost"]
                n += 1
        cost = q_money(cost, "0.0001")
        self.journal(at, day, self.outlets[code], by.id, f"COGS:{attempt}", f"Recipe issue {ticket_no}", [("501", cost, ZERO), ("130", ZERO, cost)])
        return used

    def _remake(self, code: str, day: date, original: dict[str, Any], need: list, used: list, ticket_no: str, at: datetime, barista: User) -> datetime:
        outlet, supervisor, reason = self.outlets[code], self.staff[code]["supervisor"], self.rng.choice(REMAKE_REASONS)
        asked, start = at + timedelta(seconds=self.rng.randint(30, 120)), at + timedelta(seconds=self.rng.randint(150, 260))
        done, remake_id = start + timedelta(seconds=self.rng.randint(80, 220)), self.new_id()
        original["state_code"], original["updated_at"] = "disposed", asked
        for lot, qty in used:
            self.add(
                Waste, asked, supervisor.id, outlet_id=outlet.id, lot_id=lot["id"], ticket_item_id=original["id"], quantity=qty,
                unit_code=self.ingredients[self.sku_of[lot["ingredient_id"]]].base_unit, reason_code=reason, already_issued=True, approved_by=supervisor.id,
                cost_amount=q_money(qty * lot["unit_cost"], "0.0001"),
            )
        attempt = f"remake:{remake_id}"
        new = self.add(
            TicketItem, asked, supervisor.id, ticket_id=original["ticket_id"], line_id=original["line_id"], quantity=original["quantity"], state_code="ready", attempt_key=attempt,
            started_at=start, ready_at=done, is_remake=True, item_display=original["item_display"] | {"remake_of": str(original["id"])}, updated_at=done,
        )
        self._issue(code, day, new["id"], attempt, ticket_no, need, start, barista)
        self.add(
            Remake, asked, barista.id, id=remake_id, ticket_item_id=original["id"], reason=reason, approved_by=supervisor.id, replacement_id=new["id"], requested_by=barista.id, status="authorized",
        )
        self.audit(asked, outlet, supervisor, "REMAKE_AUTHORIZED", remake_id, {"reason": reason, "replacement_id": str(new["id"])})
        return done

    def _bill(
        self, code: str, day: date, order: dict, lines: list[dict], guest: dict | None, offers: list[str], at: datetime, paid_at: datetime, shifts: dict[str, dict], cashier: User,
    ) -> None:
        rng, outlet, supervisor = self.rng, self.outlets[code], self.staff[code]["supervisor"]
        subtotal, discount = sum((x["gross"] for x in lines), ZERO), sum((x["discount"] for x in lines), ZERO)
        total = subtotal - discount
        check = self.add(
            Check, at, cashier.id, outlet_id=outlet.id, order_id=order["id"], currency="USD", subtotal=subtotal, discount=discount, total=total, paid_total=total,
            pricing_snapshot={
                "calculated_at": at.isoformat(), "applied_offers": offers, "discounted_net": str(total), "inclusive_tax": "0.00", "exclusive_tax": "0.00", "service_charge": "0.00", "apply_offers": True,
            },
            doc_no=self.number(code, "CHK", day), status="settled", updated_at=paid_at,
        )
        for line in lines:
            self.add(CheckLine, at, cashier.id, check_id=check["id"], line_id=line["id"], quantity=line["qty"], gross=line["gross"], net=line["net"], allocated_discount=line["discount"])
            if line["override"]:
                ov = self.add(
                    Override, at, cashier.id, line_id=line["id"], requested_by=cashier.id, approved_by=supervisor.id, override_type="discount", reason="Regular guest, slow service",
                    before_amount=line["gross"], after_amount=line["gross"] - line["override"], amount=line["override"], status="approved",
                )
                self.audit(at, outlet, supervisor, "OVERRIDE_APPROVED", ov["id"], {"override_type": "discount", "amount": str(line["override"]), "reason": ov["reason"]})
        tenders, cash_total = [], ZERO
        for method, currency, applied in self.pay_split(total, day, order["channel"]):
            tenders.append(self._tender(code, day, check, method, currency, applied, paid_at, shifts, cashier))
            cash_total += applied if method == "cash" else ZERO
        number = self.number(code, "RCP", day, 6)
        self.add(
            Receipt, paid_at, cashier.id, outlet_id=outlet.id, check_id=check["id"], receipt_no=number, locale="km" if rng.random() < 0.4 else "en", issued_at=paid_at,
            snapshot={
                "outlet_code": code, "outlet_name": outlet.name, "outlet_name_km": outlet.name_km, "business_date": day.isoformat(), "order_no": order["doc_no"],
                "pickup_no": order["pickup_no"], "channel": order["channel"], "currency": "USD", "subtotal": str(q_money(subtotal)), "discount": str(q_money(discount)),
                "service": "0.00", "tax": "0.00", "total": str(q_money(total)),
                "tenders": [
                    {
                        "method": t["method"], "currency": t["currency"], "received": str(q_money(t["received"])), "applied": str(q_money(t["applied"])),
                        "change": str(q_money(t["change_amount"])), "fx_rate": str(t["fx_rate_snapshot"]), "provider_ref": t["provider_ref"],
                    }
                    for t in tenders
                ],
                "lines": [
                    {
                        "label_en": x["label"], "label_km": x["label_km"], "size_code": x["size"], "quantity": str(x["qty"]), "options": [o["label_en"] for o in x["snapshot"]],
                        "gross": str(q_money(x["gross"])), "discount": str(q_money(x["discount"])), "net": str(q_money(x["net"])),
                    }
                    for x in lines
                ],
            },
        )
        self.journal(paid_at, day, outlet, cashier.id, f"SALE:{check['doc_no']}", f"Menu sales {number}", [("101", cash_total, ZERO), ("102", total - cash_total, ZERO), ("400", ZERO, total)])

        points = int(total) if guest else 0
        if guest and points:
            guest["points_balance"] += points
            self.add(PointEvent, paid_at, cashier.id, customer_id=guest["id"], check_id=check["id"], points=points, event_type="award", event_key=f"loyalty:award:{check['id']}", rule_id=self.rule.id)
            if guest["points_balance"] >= 60 and rng.random() < 0.2:
                guest["points_balance"] -= 50
                self.add(PointEvent, paid_at, cashier.id, customer_id=guest["id"], check_id=check["id"], points=-50, event_type="redeem", event_key=f"loyalty:redeem:{check['id']}", rule_id=self.rule.id)
        if rng.random() < 0.007 and order["channel"] != "delivery":
            self._refund(code, day, check, tenders[-1], min(rng.choice(lines)["net"], tenders[-1]["applied"]), guest, points, paid_at, shifts, cashier)

    def _tender(self, code: str, day: date, check: dict, method: str, currency: str, applied: Decimal, at: datetime, shifts: dict[str, dict], cashier: User) -> dict[str, Any]:
        rng, outlet = self.rng, self.outlets[code]
        rate = D(self.fx.rate) if currency == "KHR" else ONE
        due = q_money(applied * rate)
        received = due
        if method == "cash" and rng.random() < 0.75:
            notes = [D(1), D(5), D(10), D(20)] if currency == "USD" else [D(1000), D(5000), D(10000), D(20000), D(50000)]
            note = rng.choice(notes)
            received = (due / note).to_integral_value(rounding=ROUND_CEILING) * note
        shift, key = shifts[currency], self.new_id()
        ref = {"qr": f"KHQR-ABA-{key.hex[:10].upper()}", "card": f"CARD-{key.hex[:10].upper()}"}.get(method)
        tender = self.add(
            Tender, at, cashier.id, outlet_id=outlet.id, check_id=check["id"], shift_id=shift["id"], method=method, currency=currency, received=received, applied=applied,
            tender_currency_applied=due, change_amount=received - due, operation_key=f"sample:{key}", fx_id=self.fx.id if currency == "KHR" else None, fx_rate_snapshot=rate,
            provider_ref=ref, doc_no=self.number(code, "TND", day), status="applied",
        )
        if method == "cash":
            self.add(CashEntry, at, cashier.id, outlet_id=outlet.id, shift_id=shift["id"], tender_id=tender["id"], signed_amount=due, reason_code="sale", event_ref=f"TND:{tender['doc_no']}")
            shift["_moved"] += due
        else:
            self.add(
                PaymentEvent, at, cashier.id, outlet_id=outlet.id, tender_id=tender["id"], provider_ref=ref, event_key=f"evt:{key}", amount=due, currency=currency, outcome="applied",
                received_at=at, resolution_code="MATCHED_ONCE",
            )
        return tender

    def _refund(
        self, code: str, day: date, check: dict, tender: dict, amount: Decimal, guest: dict | None, points: int, paid_at: datetime, shifts: dict[str, dict], cashier: User,
    ) -> None:
        if amount <= ZERO:
            return
        rng, outlet, supervisor = self.rng, self.outlets[code], self.staff[code]["supervisor"]
        at, row_id = paid_at + timedelta(seconds=rng.randint(200, 900)), self.new_id()
        reason, doc = rng.choice(REFUND_REASONS), self.number(code, "RFD", day)
        cash = tender["method"] == "cash"
        self.add(
            Refund, at, cashier.id, id=row_id, outlet_id=outlet.id, tender_id=tender["id"], check_id=check["id"], requested_by=cashier.id, approved_by=supervisor.id, amount=amount, reason=reason,
            operation_key=f"sample:refund:{row_id}", provider_ref=None if cash else f"RFND-{row_id.hex[:10].upper()}", doc_no=doc, status="confirmed",
        )
        if cash:
            shift, back = shifts[tender["currency"]], q_money(amount * tender["fx_rate_snapshot"])
            self.add(CashEntry, at, cashier.id, outlet_id=outlet.id, shift_id=shift["id"], tender_id=tender["id"], signed_amount=-back, reason_code="refund", event_ref=f"RFD:{doc}")
            shift["_moved"] -= back
        self.journal(at, day, outlet, cashier.id, f"REFUND:{doc}", f"Refund payout {doc}", [("400", amount, ZERO), ("101" if cash else "102", ZERO, amount)])
        for action in ("REFUND_APPROVED", "REFUND_CONFIRMED"):
            self.audit(at, outlet, supervisor if action == "REFUND_APPROVED" else cashier, action, row_id, {"doc_no": doc, "amount": str(amount), "reason": reason, "source_tender": tender["doc_no"]})
        back_points = points - int(check["total"] - amount)
        if guest and points and back_points > 0:
            guest["points_balance"] -= back_points
            self.add(
                PointEvent, at, cashier.id, customer_id=guest["id"], check_id=check["id"], points=-back_points, event_type="reverse", event_key=f"loyalty:reverse:{row_id}", rule_id=self.rule.id,
            )

    def _dispatch(self, code: str, day: date, order: dict, address: str, phone: str, left: datetime) -> None:
        arrived = left + timedelta(minutes=self.rng.randint(9, 32))
        self.add(
            Dispatch, order["created_at"], order["created_by"], outlet_id=self.outlets[code].id, order_id=order["id"], courier_ref=f"C-{self.rng.randint(1, 9):02d}", delivery_address=address,
            recipient_phone=phone, promised_at=order["created_at"] + timedelta(minutes=40), dispatched_at=left, delivered_at=arrived, proof_ref=f"SIGN-{order['doc_no'][-6:]}",
            doc_no=self.number(code, "DSP", day), status="delivered", updated_at=arrived,
        )

    def _partner(self, code: str, day: date, order: dict, partner: tuple, external: str, lines: list[dict], at: datetime, handed: datetime) -> None:
        outlet, finance = self.outlets[code], self.staff[code]["finance"]
        gross = sum((x["gross"] for x in lines), ZERO)
        fee = q_money(gross * partner[2])
        channel_order = self.add(
            ChannelOrder, at, order["created_by"], outlet_id=outlet.id, order_id=order["id"], partner_code=partner[0], external_ref=external, promised_at=at + timedelta(minutes=35), status="accepted",
            payload={
                "partner": partner[0], "external_ref": external, "gross_usd": float(gross), "fee_usd": float(fee),
                "items": [{"sku": x["sku"], "size_code": x["size"], "quantity": float(x["qty"]), "options": [o["option_code"] for o in x["snapshot"]]} for x in lines],
            },
        )
        self._dispatch(code, day, order, self.rng.choice(ADDRESSES if code == "PP01" else SR_ADDRESSES), "+855 00 000 000", handed)
        posted = max(handed, self.instant(day, 21, 50))
        row = self.make(
            PartnerSettlement, posted, finance.id, outlet_id=outlet.id, channel_order_id=channel_order["id"], gross=gross, fee=fee, net=gross - fee, currency="USD", status="pending",
        )
        self.journal(
            posted, day, outlet, finance.id, f"PARTNER:{external}:{row['id']}", f"Partner sale {external}", [("103", gross - fee, ZERO), ("502", fee, ZERO), ("400", ZERO, gross)],
        )
        self.unpaid_partner.append((row, day))

    def partner_remittances(self, day: date) -> None:
        """Partners pay on Mondays for the week before; a few payments arrive short."""
        if day.weekday() != 0:
            return
        due = [(row, sold) for row, sold in self.unpaid_partner if sold < day]
        self.unpaid_partner = [x for x in self.unpaid_partner if x[1] >= day]
        by_id = {o.id: o for o in self.outlets.values()}
        for row, _ in due:
            at, outlet = self.instant(day, 10, 15), by_id[row["outlet_id"]]
            short = min(row["net"], D(self.rng.choice(["0.50", "1.00", "1.50"]))) if self.rng.random() < 0.02 else ZERO
            received = row["net"] - short
            row |= {"received": received, "shortage": short, "status": "exception" if short else "reconciled", "updated_at": at}
            self.pending[PartnerSettlement.__tablename__].append(row)
            self.journal(at, day, outlet, row["created_by"], f"PARTNER_RECEIVED:{row['id']}:{received}", "Partner remittance", [("102", received, ZERO), ("103", ZERO, received)])

    # ─── One day ───────────────────────────────────────────────────────────

    def demand(self, code: str, day: date) -> int:
        start, end = ORDERS_PER_DAY[code]
        value = (start + (end - start) * (day - self.first).days / self.span) * SEASON[code][day.month] * WEEKDAY[code][day.weekday()] * self.scale
        for low, high, pp, sr in EVENTS:
            if date(day.year, *low) <= day <= date(day.year, *high):
                value *= pp if code == "PP01" else sr
        if day.month in {6, 7, 8, 9, 10} and self.rng.random() < 0.22:
            value *= 0.75  # heavy rain
        return max(3, round(value * self.rng.gauss(1, 0.08)))

    def trading_day(self, code: str, day: date) -> None:
        outlet, cashier, supervisor = self.outlets[code], self.staff[code]["cashier"], self.staff[code]["supervisor"]
        self.table_free: dict[uuid.UUID, datetime] = {}
        self.morning_stock(code, day)
        shifts = {}
        opened, closed = self.instant(day, 6, 45), self.instant(day, 22, 5)
        for currency, amount in (("USD", D(50)), ("KHR", D(200000))):
            shifts[currency] = self.add(
                Shift, opened, cashier.id, outlet_id=outlet.id, terminal_id=self.terminal[code].id, cashier_id=cashier.id, opened_at=opened, closed_at=closed, currency=currency, float_amount=amount,
                business_date=day, doc_no=self.number(code, "SHF", day), status="closed", updated_at=closed,
            )
            shifts[currency]["_moved"] = ZERO
        moments = []
        for _ in range(self.demand(code, day)):
            hour = _weighted(self.rng, HOURS)
            moments.append((self.instant(day, hour, self.rng.randrange(60), self.rng.randrange(60)), hour))
        for at, hour in sorted(moments):
            self.order(code, day, at, hour, shifts)
        self.small_losses(code, day)
        for currency, shift in shifts.items():
            expected = shift["float_amount"] + shift.pop("_moved")
            difference = ZERO
            if self.rng.random() < (0.10 if currency == "USD" else 0.16):
                difference = D(self.rng.choice(["-5", "-2", "-1", "-1", "-0.5", "0.5", "1"])) if currency == "USD" else D(self.rng.choice([-4000, -2000, -1000, -500, 500, 1000]))
            note = "Checked with the cashier, giving change by hand" if difference else None
            closing = self.add(
                Closing, closed, cashier.id, outlet_id=outlet.id, shift_id=shift["id"], expected=expected, counted=expected + difference, difference=difference, disposition_note=note,
                reviewed_by=supervisor.id if difference else None,
            )
            detail = {"shift_no": shift["doc_no"], "currency": currency, "expected": str(expected), "counted": str(expected + difference), "difference": str(difference)}
            if difference:
                self.audit(closed, outlet, supervisor, "CLOSING_REVIEWED", closing["id"], detail)
            self.audit(closed, outlet, cashier, "SHIFT_CLOSED", shift["id"], detail)
        if self.rng.random() < 0.05:
            # Money without a matching bill: finance resolves it, the last ones are still open.
            old = day < self.last - timedelta(days=12)
            at, ref = self.instant(day, 18, 30), f"KHQR-ABA-X{self.new_id().hex[:9].upper()}"
            self.add(
                PaymentEvent, at, self.staff[code]["finance"].id, outlet_id=outlet.id, provider_ref=ref, event_key=f"evt:{ref}", amount=D(self.rng.choice(["2.50", "3.00", "5.50"])),
                currency="USD", outcome="reconciled" if old else "unmatched", received_at=at, resolution_code="RETURNED_TO_PAYER" if old else "UNMATCHED_REFERENCE",
            )
        if (day + timedelta(days=1)).day == 1:
            self.month_end_count(code, day)
        self.evening_orders(code, day)
        for sku in STOCKED[code]:
            self.usage[(code, sku)].append(self.today_usage.pop((code, sku), 0.0))

    async def run(self, progress: Callable[[str], None]) -> dict[str, int]:
        await self.load_master_data()
        self.opening_records()
        for n in range((self.last - self.first).days + 1):
            day = self.first + timedelta(days=n)
            self.move_between_outlets(day)
            self.partner_remittances(day)
            for code in self.outlets:
                self.trading_day(code, day)
            if (day + timedelta(days=1)).day == 1:
                progress(f"{day:%B %Y}: {self.written['orders'] + len(self.pending['orders']):,} orders so far")
                await self.flush()
        await self.finish()
        return dict(self.written)

    async def finish(self) -> None:
        """Orders still on their way, balances, counters and the marker that stops a second load."""
        for po in self.supply:
            self._emit_purchase(po)
        self.pending[Transfer.__tablename__].extend(t["row"] for t in self.transfers)
        self.pending[PartnerSettlement.__tablename__].extend(row for row, _ in self.unpaid_partner)
        at = datetime.now(timezone.utc)
        self.add(
            AuditEvent, at, None, outlet_id=self.outlets["PP01"].id, actor_ref="SYSTEM_SEED", action_code=MARKER, source_ref=f"{self.first}..{self.last}", occurred_at=at,
            before_after={"first_day": self.first.isoformat(), "last_day": self.last.isoformat()},
        )
        await self.flush()
        for table, column, rows in ((Lot.__table__, "current_qty", self.all_lots), (Customer.__table__, "points_balance", self.members)):
            changes = [{"row_id": x["id"], "value": x[column]} for x in rows]
            if changes:
                await self.db.execute(update(table).where(table.c.id == bindparam("row_id")).values({column: bindparam("value")}), changes)
        known = {(s.outlet_code, s.doc_type, s.period_key): s for s in (await self.db.execute(select(DocumentSequence))).scalars()}
        for key in self.used_numbers:
            if key in known:
                known[key].current_value = self.numbers[key]
            else:
                self.db.add(DocumentSequence(tenant_id=self.tenant_id, outlet_code=key[0], doc_type=key[1], period_key=key[2], current_value=self.numbers[key]))
        await self.db.flush()


async def history_period(db: AsyncSession, days: int) -> tuple[date, date]:
    """The days to fill: they end before the first order that is already there."""
    if (await db.execute(select(AuditEvent.id).where(AuditEvent.action_code == MARKER).limit(1))).first():
        raise SampleHistoryError("The sample history is already in this database.")
    earliest = (await db.execute(select(func.min(Order.business_date)))).scalar_one_or_none()
    zone = (await db.execute(select(Outlet.zone).where(Outlet.code == "PP01"))).scalar_one_or_none()
    if zone is None:
        raise SampleHistoryError("The demo outlets PP01 and SR01 are missing. Load the initial data first.")
    today = datetime.now(ZoneInfo(zone)).date()
    last = min(earliest or today, today) - timedelta(days=1)
    return last - timedelta(days=days - 1), last


async def build_history(db: AsyncSession, days: int = 365, scale: float = 1.0, seed: int = 2026, progress: Callable[[str], None] = lambda text: None) -> dict[str, int]:
    """Create the history in the caller's transaction and return the number of rows per table."""
    first, last = await history_period(db, days)
    return await YearBuilder(db, first, last, scale, seed).run(progress)


async def _main() -> None:
    parser = argparse.ArgumentParser(description="Load one year of sample trading history.")
    parser.add_argument("--load", action="store_true", help="write the history; without it nothing changes")
    parser.add_argument("--days", type=int, default=365)
    args = parser.parse_args()
    async with AsyncSessionLocal() as db:
        try:
            first, last = await history_period(db, args.days)
            print(f"Database {settings.DATABASE_URL.rsplit('@', 1)[-1]}: sample history from {first} to {last}.")
            if not args.load:
                print("Nothing was changed. Make a backup, then add --load to write it.")
                return
            written = await build_history(db, args.days, progress=lambda text: print(text, flush=True))
        except SampleHistoryError as exc:
            raise SystemExit(str(exc)) from exc
        await db.commit()
        print(f"Loaded {sum(written.values()):,} records, {written['orders']:,} orders.")


if __name__ == "__main__":
    asyncio.run(_main())
