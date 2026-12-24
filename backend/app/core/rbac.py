from typing import Any

PERMISSION_ACTIONS = [
    "view",     # V: Read / list / history
    "create",   # C: Create new record / draft
    "update",   # U: Edit mutable fields
    "delete",   # D: Retire / archive
    "approve",  # A: Independent approval (overrides, refunds, adjustments, closings)
    "execute",  # X / M: Operational command (fire, start, post, split, settle, dispatch)
    "export",   # E: PDF / XLSX / GL export
    "manage",   # M: Module configuration & lifecycle administration
]

MODULES: list[dict[str, str]] = [
    {"code": "IAM", "name": "Outlet Administration", "domain": "Administration", "srs_id": "M01"},
    {"code": "MNU", "name": "Menu & Modifiers", "domain": "Catalog & Pricing", "srs_id": "M02"},
    {"code": "PRC", "name": "Prices, Deals & Charges", "domain": "Catalog & Pricing", "srs_id": "M03"},
    {"code": "FLR", "name": "Tables & Guest Service", "domain": "Front of House", "srs_id": "M04"},
    {"code": "ORD", "name": "Order Entry & Fulfillment", "domain": "Front of House", "srs_id": "M05"},
    {"code": "KDS", "name": "Kitchen & Barista Display", "domain": "Production", "srs_id": "M06"},
    {"code": "BIL", "name": "Checks, Splitting & Receipts", "domain": "Billing & Tender", "srs_id": "M07"},
    {"code": "PAY", "name": "Payments & Refunds", "domain": "Billing & Tender", "srs_id": "M08"},
    {"code": "REC", "name": "Recipes & Batch Prep", "domain": "Inventory & Kitchen", "srs_id": "M09"},
    {"code": "INV", "name": "Ingredients & Outlet Stock", "domain": "Inventory & Kitchen", "srs_id": "M10"},
    {"code": "PUR", "name": "Purchasing & Transfers", "domain": "Supply Chain", "srs_id": "M11"},
    {"code": "CNT", "name": "Waste & Stock Counts", "domain": "Supply Chain", "srs_id": "M12"},
    {"code": "CRM", "name": "Customers & Loyalty", "domain": "Growth & Channels", "srs_id": "M13"},
    {"code": "DLV", "name": "Pickup & Delivery", "domain": "Growth & Channels", "srs_id": "M14"},
    {"code": "FIN", "name": "Shift Close & Accounting", "domain": "Finance & Audit", "srs_id": "M15"},
    {"code": "RPT", "name": "Reporting & Audit", "domain": "Finance & Audit", "srs_id": "M16"},
]

ROLE_DEFINITIONS: list[dict[str, Any]] = [
    {"code": "ADM", "name": "Administrator", "description": "Outlet administration, terminals, users, and grants.", "cost_visible": True, "delivery_pii": True, "requires_2fa_for_admin": True},
    {"code": "MENU", "name": "Menu Manager", "description": "Menu items, variants, modifiers, price books, offers, and charges.", "cost_visible": True, "delivery_pii": False, "requires_2fa_for_admin": False},
    {"code": "WAIT", "name": "Server", "description": "Dining areas, table sessions, seat allocations, orders, and pickup/delivery.", "cost_visible": False, "delivery_pii": True, "requires_2fa_for_admin": False},
    {"code": "CASH", "name": "Cashier", "description": "Counter orders, checks, splitting, tenders, loyalty, and drawer operations.", "cost_visible": False, "delivery_pii": True, "requires_2fa_for_admin": False},
    {"code": "COOK", "name": "Station Operator", "description": "Barista and kitchen KDS queues, prep starts, remakes, and station waste.", "cost_visible": False, "delivery_pii": False, "requires_2fa_for_admin": False},
    {"code": "FIN", "name": "Finance Officer", "description": "Tenders, provider callbacks, refunds, shift close review, and accounting journals.", "cost_visible": True, "delivery_pii": True, "requires_2fa_for_admin": True},
    {"code": "CHEF", "name": "Recipe Manager", "description": "Versioned recipes, components, batch prep yields, and kitchen stock.", "cost_visible": True, "delivery_pii": False, "requires_2fa_for_admin": False},
    {"code": "STOCK", "name": "Stock Controller", "description": "Ingredients, FEFO lots, stock movements, blind counts, and adjustments.", "cost_visible": True, "delivery_pii": False, "requires_2fa_for_admin": False},
    {"code": "BUY", "name": "Purchasing Officer", "description": "Approved suppliers, purchase orders, goods receipts, and branch transfers.", "cost_visible": True, "delivery_pii": False, "requires_2fa_for_admin": False},
    {"code": "LEAD", "name": "Outlet Supervisor", "description": "Independent approvals for discounts, comps, refunds, counts, shifts, and loyalty.", "cost_visible": True, "delivery_pii": True, "requires_2fa_for_admin": False},
    {"code": "AUD", "name": "Business Auditor", "description": "Read-only financial/stock inspection, report runs, audit trail, and imports.", "cost_visible": True, "delivery_pii": False, "requires_2fa_for_admin": False},
    {"code": "SYS", "name": "Service Worker", "description": "Background device bridge, payment webhook adapter, and cross-module automation.", "cost_visible": True, "delivery_pii": True, "requires_2fa_for_admin": False},
]

# Exact SRS Section 16.2 Role-by-Module Permission Matrix (V, C, U, M)
SRS_RAW_MATRIX: dict[str, dict[str, str]] = {
    "ADM":   {"IAM": "VCUM"},
    "MENU":  {"MNU": "VCUM", "PRC": "VCUM"},
    "WAIT":  {"MNU": "V", "FLR": "VCUM", "ORD": "VCUM", "KDS": "V", "BIL": "VM", "DLV": "VCUM"},
    "CASH":  {"MNU": "V", "FLR": "VM", "ORD": "VCUM", "KDS": "V", "BIL": "VCUM", "PAY": "VCM", "CRM": "VM", "DLV": "VM", "FIN": "VM", "RPT": "VM"},
    "COOK":  {"ORD": "V", "KDS": "VCUM", "REC": "VM", "CNT": "VM"},
    "FIN":   {"BIL": "V", "PAY": "VCUM", "DLV": "V", "FIN": "VCUM", "RPT": "VM"},
    "CHEF":  {"MNU": "V", "KDS": "VM", "REC": "VCUM", "INV": "VM", "CNT": "VM"},
    "STOCK": {"REC": "V", "INV": "VCUM", "PUR": "VM", "CNT": "VCUM"},
    "BUY":   {"INV": "V", "PUR": "VCUM"},
    "LEAD":  {"PRC": "VM", "ORD": "VM", "KDS": "VM", "BIL": "VM", "PAY": "VM", "PUR": "VM", "CNT": "VM", "CRM": "VCUM", "FIN": "VM", "RPT": "VM"},
    "AUD":   {"KDS": "V", "BIL": "V", "PAY": "V", "INV": "V", "FIN": "V", "RPT": "VCUM"},
    "SYS":   {"IAM": "V", "MNU": "V", "PRC": "V", "FLR": "V", "ORD": "V", "KDS": "VM", "BIL": "V", "PAY": "VM", "REC": "VM", "INV": "V", "PUR": "V", "CNT": "V", "CRM": "VM", "DLV": "V", "FIN": "V", "RPT": "VM"},
}


def flags_from_srs_letters(letters: str, role_code: str, module_code: str) -> dict[str, bool]:
    has_v = "V" in letters
    has_c = "C" in letters
    has_u = "U" in letters
    has_m = "M" in letters
    can_approve = has_m and role_code in {"ADM", "LEAD", "FIN", "MENU", "CHEF", "STOCK", "BUY"}
    can_export = has_v and (module_code in {"RPT", "FIN", "BIL"} or role_code in {"ADM", "FIN", "LEAD", "AUD"})
    can_manage = has_v and has_c and has_u and has_m
    return {
        "view": has_v,
        "create": has_c,
        "update": has_u,
        "delete": has_u and has_m,
        "approve": can_approve,
        "execute": has_m,
        "export": can_export,
        "manage": can_manage,
    }


def build_default_rbac_matrix() -> dict[str, dict[str, dict[str, bool]]]:
    matrix: dict[str, dict[str, dict[str, bool]]] = {}
    for role in ROLE_DEFINITIONS:
        rc = role["code"]
        matrix[rc] = {}
        raw_for_role = SRS_RAW_MATRIX.get(rc, {})
        for mod in MODULES:
            mc = mod["code"]
            letters = raw_for_role.get(mc, "")
            matrix[rc][mc] = flags_from_srs_letters(letters, rc, mc)
    return matrix


DEFAULT_RBAC_MATRIX = build_default_rbac_matrix()

# Map SRS resource prefix (e.g. iam.outlets:V) to module code + 8-flag action
LETTER_TO_ACTION = {
    "V": "view",
    "C": "create",
    "U": "update",
    "D": "delete",
    "A": "approve",
    "X": "execute",
    "E": "export",
    "M": "execute",
}

SRS_RESOURCES = [
    ("iam", ["outlets", "terminals", "users", "grants"]),
    ("mnu", ["menu_items", "variants", "modifier_groups", "options"]),
    ("prc", ["price_books", "offers", "charges", "overrides"]),
    ("flr", ["areas", "dining_tables", "table_sessions", "seat_allocations"]),
    ("ord", ["orders", "order_lines", "line_options", "handoffs"]),
    ("kds", ["stations", "tickets", "ticket_items", "remakes"]),
    ("bil", ["checks", "check_lines", "splits", "receipts"]),
    ("pay", ["tenders", "payment_events", "refunds", "fx_rates"]),
    ("rec", ["recipes", "components", "prep_batches", "usage_events"]),
    ("inv", ["ingredients", "lots", "movements", "locations"]),
    ("pur", ["suppliers", "purchase_orders", "goods_receipts", "transfers"]),
    ("cnt", ["waste", "counts", "count_lines", "adjustments"]),
    ("crm", ["customers", "loyalty_rules", "point_events", "consents"]),
    ("dlv", ["channel_orders", "pickup_queue", "dispatches", "partner_settlements"]),
    ("fin", ["shifts", "cash_entries", "closings", "journals"]),
    ("rpt", ["report_runs", "audit_events", "imports", "device_jobs"]),
]


def generate_224_permission_codes() -> list[str]:
    """Generate the SRS permission catalogue across all 64 resources x V/C/U/M."""
    codes: list[str] = []
    for mod_prefix, resources in SRS_RESOURCES:
        for res in resources:
            for letter in ("V", "C", "U", "M"):
                codes.append(f"{mod_prefix}.{res}:{letter}")
    return codes


PERMISSION_CATALOGUE = generate_224_permission_codes()


def role_can_see_cost(role_codes: list[str]) -> bool:
    allowed = {r["code"] for r in ROLE_DEFINITIONS if r["cost_visible"]}
    return any(rc in allowed for rc in role_codes)


def role_can_see_delivery_pii(role_codes: list[str]) -> bool:
    allowed = {r["code"] for r in ROLE_DEFINITIONS if r["delivery_pii"]}
    return any(rc in allowed for rc in role_codes)
