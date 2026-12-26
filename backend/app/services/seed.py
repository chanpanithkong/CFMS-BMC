from datetime import datetime, timedelta, timezone
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rbac import DEFAULT_RBAC_MATRIX, MODULES, ROLE_DEFINITIONS
from app.core.security import DEMO_PASSWORD, hash_password
from app.models.bil_pay_fin import CashEntry, Check, CheckLine, FxRate, Receipt, Shift, Tender
from app.models.flr_ord_kds import Area, DiningTable, LineOption, Order, OrderLine, Station, TableSession, Ticket, TicketItem
from app.models.iam_mnu_prc import (
    DocumentSequence,
    Grant,
    MenuItem,
    ModifierGroup,
    Notification,
    Offer,
    Option,
    Outlet,
    PriceBook,
    RolePermission,
    Tenant,
    Terminal,
    User,
    Variant,
)
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import (
    ChannelOrder,
    Component,
    Consent,
    Customer,
    DeviceJob,
    Dispatch,
    GoodsReceipt,
    Ingredient,
    Location,
    Lot,
    LoyaltyRule,
    Movement,
    PartnerSettlement,
    PickupQueue,
    PointEvent,
    PurchaseOrder,
    Recipe,
    Supplier,
    UsageEvent,
)
from app.services.common import compute_trading_date, post_balanced_journal, record_audit_event


async def seed_initial_data(db: AsyncSession) -> dict[str, str]:
    existing_tenant = (await db.execute(select(Tenant).where(Tenant.code == "ICTBMC"))).scalar_one_or_none()
    if existing_tenant is not None:
        return {"status": "already_seeded", "tenant_id": str(existing_tenant.id)}

    now = datetime.now(timezone.utc)
    pw_hash = hash_password(DEMO_PASSWORD)

    # 1. Tenant
    tenant = Tenant(
        code="ICTBMC",
        name="ICT BMC Café & Restaurant Group",
        name_km="ក្រុមហ៊ុន ICT BMC កាហ្វេ និងភោជនីយដ្ឋាន",
        tax_id="K001-202600889",
        phone="+855 23 999 888",
        email="ops@ictbmc-cafe.com.kh",
        address="No. 42, St. 310, BKK1, Phnom Penh, Cambodia",
        default_zone="Asia/Phnom_Penh",
        trading_cutoff="04:00",
        base_currency="USD",
        secondary_currency="KHR",
        usd_to_khr_rate=Decimal("4000.0000"),
        cashier_discount_ceiling=Decimal("1.0000"),
    )
    db.add(tenant)
    await db.flush()

    # 2. Role Permissions (all 12 SRS roles x 16 modules)
    for role in ROLE_DEFINITIONS:
        rc = role["code"]
        for mod in MODULES:
            mc = mod["code"]
            flags = DEFAULT_RBAC_MATRIX[rc][mc]
            db.add(
                RolePermission(
                    tenant_id=tenant.id,
                    role_code=rc,
                    module_code=mc,
                    can_view=flags["view"],
                    can_create=flags["create"],
                    can_update=flags["update"],
                    can_delete=flags["delete"],
                    can_approve=flags["approve"],
                    can_execute=flags["execute"],
                    can_export=flags["export"],
                    can_manage=flags["manage"],
                )
            )

    # 3. Outlets (PP01 BKK1 Flagship & SR01 Siem Reap Pub Street)
    pp01 = Outlet(
        tenant_id=tenant.id,
        code="PP01",
        name="Phnom Penh BKK1 Flagship Café",
        name_km="សាខាភ្នំពេញ បឹងកេងកង ១",
        zone="Asia/Phnom_Penh",
        trading_cutoff="04:00",
        base_currency="USD",
        address="St. 310, BKK1, Phnom Penh",
        phone="+855 23 999 101",
        active=True,
        counter_service_policy="prepay",
        table_service_policy="postpay",
    )
    sr01 = Outlet(
        tenant_id=tenant.id,
        code="SR01",
        name="Siem Reap Riverside Roastery",
        name_km="សាខាសៀមរាប មាត់ស្ទឹង",
        zone="Asia/Phnom_Penh",
        trading_cutoff="04:00",
        base_currency="USD",
        address="Pokambor Ave, Siem Reap",
        phone="+855 63 999 202",
        active=True,
        counter_service_policy="prepay",
        table_service_policy="postpay",
    )
    db.add_all([pp01, sr01])
    await db.flush()

    # 4. Terminals
    term_pp01 = Terminal(
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        terminal_code="PP01-REG-01",
        name="PP01 Main Counter Till",
        printer_profile="ESC_POS_80MM_BILINGUAL",
        enabled=True,
        paired_at=now,
    )
    term_pp02 = Terminal(
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        terminal_code="PP01-TAB-01",
        name="PP01 Floor Service Tablet",
        printer_profile="ESC_POS_80MM_BILINGUAL",
        enabled=True,
        paired_at=now,
    )
    term_sr01 = Terminal(
        tenant_id=tenant.id,
        outlet_id=sr01.id,
        terminal_code="SR01-REG-01",
        name="SR01 Counter Till",
        printer_profile="ESC_POS_80MM_BILINGUAL",
        enabled=True,
        paired_at=now,
    )
    db.add_all([term_pp01, term_pp02, term_sr01])
    await db.flush()

    # 5. Staff Users & Grants across all 12 roles
    admin_user = User(
        tenant_id=tenant.id,
        login_name="admin",
        full_name="Dara Sok (General Admin)",
        full_name_km="សុខ តារា",
        email="admin@ictbmc-cafe.com.kh",
        password_hash=pw_hash,
        enabled=True,
        mfa_enabled=False,
        discount_ceiling=Decimal("100.0000"),
        default_outlet_id=pp01.id,
    )
    cashier_user = User(
        tenant_id=tenant.id,
        login_name="cashier",
        full_name="Chan Lina (Cashier)",
        full_name_km="ចាន់ លីណា",
        email="lina.chan@ictbmc-cafe.com.kh",
        password_hash=pw_hash,
        enabled=True,
        mfa_enabled=False,
        discount_ceiling=Decimal("1.0000"),
        default_outlet_id=pp01.id,
    )
    server_user = User(
        tenant_id=tenant.id,
        login_name="server",
        full_name="Vannak Keo (Server)",
        full_name_km="កែវ វណ្ណៈ",
        email="vannak@ictbmc-cafe.com.kh",
        password_hash=pw_hash,
        enabled=True,
        default_outlet_id=pp01.id,
    )
    barista_user = User(
        tenant_id=tenant.id,
        login_name="barista",
        full_name="Sreyneang Pov (Barista)",
        full_name_km="ពៅ ស្រីនាង",
        email="barista@ictbmc-cafe.com.kh",
        password_hash=pw_hash,
        enabled=True,
        default_outlet_id=pp01.id,
    )
    supervisor_user = User(
        tenant_id=tenant.id,
        login_name="supervisor",
        full_name="Rithy Chhim (Outlet Supervisor)",
        full_name_km="ឈឹម រិទ្ធី",
        email="supervisor@ictbmc-cafe.com.kh",
        password_hash=pw_hash,
        enabled=True,
        discount_ceiling=Decimal("50.0000"),
        default_outlet_id=pp01.id,
    )
    finance_user = User(
        tenant_id=tenant.id,
        login_name="finance",
        full_name="Bopha Meas (Finance Officer)",
        full_name_km="មាស បុប្ផា",
        email="finance@ictbmc-cafe.com.kh",
        password_hash=pw_hash,
        enabled=True,
        default_outlet_id=pp01.id,
    )
    stock_user = User(
        tenant_id=tenant.id,
        login_name="stock",
        full_name="Piseth Lim (Stock Controller)",
        full_name_km="លឹម ពិសិដ្ឋ",
        email="stock@ictbmc-cafe.com.kh",
        password_hash=pw_hash,
        enabled=True,
        default_outlet_id=pp01.id,
    )
    chef_user = User(
        tenant_id=tenant.id,
        login_name="chef",
        full_name="Sophal Nhem (Recipe Manager)",
        full_name_km="ញ៉ែម សុផល",
        email="chef@ictbmc-cafe.com.kh",
        password_hash=pw_hash,
        enabled=True,
        default_outlet_id=pp01.id,
    )
    buyer_user = User(
        tenant_id=tenant.id,
        login_name="buyer",
        full_name="Kosal Heng (Purchasing Officer)",
        full_name_km="ហេង កុសល",
        email="buyer@ictbmc-cafe.com.kh",
        password_hash=pw_hash,
        enabled=True,
        default_outlet_id=pp01.id,
    )
    menu_user = User(
        tenant_id=tenant.id,
        login_name="menu",
        full_name="Malis Ouk (Menu Manager)",
        full_name_km="អ៊ុក ម៉ាលីស",
        email="menu@ictbmc-cafe.com.kh",
        password_hash=pw_hash,
        enabled=True,
        default_outlet_id=pp01.id,
    )
    auditor_user = User(
        tenant_id=tenant.id,
        login_name="auditor",
        full_name="Vicheka Sam (Business Auditor)",
        full_name_km="សំ វិចិត្រា",
        email="auditor@ictbmc-cafe.com.kh",
        password_hash=pw_hash,
        enabled=True,
        default_outlet_id=pp01.id,
    )
    db.add_all(
        [
            admin_user,
            cashier_user,
            server_user,
            barista_user,
            supervisor_user,
            finance_user,
            stock_user,
            chef_user,
            buyer_user,
            menu_user,
            auditor_user,
        ]
    )
    await db.flush()

    valid_start = now - timedelta(days=30)
    # Admin user holds full operational + IAM grants on PP01 & SR01 for smooth end-to-end administration
    for out_obj in (pp01, sr01):
        for r_code in ("ADM", "MENU", "WAIT", "CASH", "COOK", "FIN", "CHEF", "STOCK", "BUY", "LEAD", "AUD"):
            db.add(
                Grant(
                    tenant_id=tenant.id,
                    user_id=admin_user.id,
                    outlet_id=out_obj.id,
                    role_code=r_code,
                    valid_from=valid_start,
                    active=True,
                )
            )

    # Single-role staff scoped strictly to PP01 (verifies FR-007 / AC-007!)
    single_role_pairs = [
        (cashier_user, "CASH"),
        (server_user, "WAIT"),
        (barista_user, "COOK"),
        (supervisor_user, "LEAD"),
        (finance_user, "FIN"),
        (stock_user, "STOCK"),
        (chef_user, "CHEF"),
        (buyer_user, "BUY"),
        (menu_user, "MENU"),
        (auditor_user, "AUD"),
    ]
    for usr, rc in single_role_pairs:
        db.add(
            Grant(
                tenant_id=tenant.id,
                user_id=usr.id,
                outlet_id=pp01.id,
                role_code=rc,
                valid_from=valid_start,
                active=True,
            )
        )

    # 6. Stations (Bar & Kitchen per outlet)
    bar_pp = Station(
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        code="BAR",
        name="Bar & Espresso Station",
        name_km="ផ្នែកឆុងកាហ្វេ និងភេសជ្ជៈ",
        device_profile="KDS_BAR_TOUCH",
        fallback_printer="PRN-PP01-BAR",
        target_prep_seconds=240,
        display_online=True,
    )
    kit_pp = Station(
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        code="KITCHEN",
        name="Hot Kitchen & Bakery",
        name_km="ផ្ទះបាយក្តៅ និងនំ",
        device_profile="KDS_KITCHEN_TOUCH",
        fallback_printer="PRN-PP01-KIT",
        target_prep_seconds=420,
        display_online=True,
    )
    bar_sr = Station(
        tenant_id=tenant.id,
        outlet_id=sr01.id,
        code="BAR",
        name="SR01 Barista Counter",
        name_km="ផ្នែកឆុងកាហ្វេ សៀមរាប",
        device_profile="KDS_BAR_TOUCH",
        fallback_printer="PRN-SR01-BAR",
        target_prep_seconds=240,
        display_online=True,
    )
    db.add_all([bar_pp, kit_pp, bar_sr])
    await db.flush()

    # 7. Locations, Suppliers, Ingredients & FEFO Lots (Appendix I exact values!)
    loc_store_pp = Location(tenant_id=tenant.id, outlet_id=pp01.id, location_code="PP01-STORE", name="PP01 Back Stockroom", location_type="store")
    loc_prep_pp = Location(tenant_id=tenant.id, outlet_id=pp01.id, location_code="PP01-BAR-BIN", name="PP01 Bar Prep Bin", location_type="prep")
    loc_quar_pp = Location(tenant_id=tenant.id, outlet_id=pp01.id, location_code="PP01-QUAR", name="PP01 Quarantine Hold", location_type="quarantine")
    loc_tran_pp = Location(tenant_id=tenant.id, outlet_id=pp01.id, location_code="PP01-TRANSIT", name="Inter-Branch Transit", location_type="transit")
    loc_store_sr = Location(tenant_id=tenant.id, outlet_id=sr01.id, location_code="SR01-STORE", name="SR01 Main Store", location_type="store")
    db.add_all([loc_store_pp, loc_prep_pp, loc_quar_pp, loc_tran_pp, loc_store_sr])
    await db.flush()

    sup_coffee = Supplier(
        tenant_id=tenant.id,
        supplier_code="SUP-MKR-01",
        name="Mekong Roasters Cambodia Co., Ltd.",
        contact_phone="+855 12 888 333",
        currency="USD",
        approved=True,
    )
    sup_dairy = Supplier(
        tenant_id=tenant.id,
        supplier_code="SUP-KHM-02",
        name="Kirisu Farm Fresh Dairy",
        contact_phone="+855 15 777 444",
        currency="USD",
        approved=True,
    )
    db.add_all([sup_coffee, sup_dairy])
    await db.flush()

    ing_beans = Ingredient(
        tenant_id=tenant.id,
        sku="ING-BEANS",
        name="House Espresso Beans",
        name_km="គ្រាប់កាហ្វេអេស្ព្រេសូ",
        base_unit="g",
        purchase_unit="bag_1kg",
        reorder_level=Decimal("2000.000000"),
        average_cost=Decimal("0.012000"),
        purchase_pack=Decimal("1000.000000"),
        barcode="885000100001",
    )
    ing_dairy = Ingredient(
        tenant_id=tenant.id,
        sku="ING-DAIRY",
        name="Fresh Dairy Milk",
        name_km="ទឹកដោះគោស្រស់",
        base_unit="ml",
        purchase_unit="carton_1L",
        reorder_level=Decimal("3000.000000"),
        average_cost=Decimal("0.001800"),
        purchase_pack=Decimal("1000.000000"),
        barcode="885000100002",
    )
    ing_oat = Ingredient(
        tenant_id=tenant.id,
        sku="ING-OAT",
        name="Barista Oat Milk",
        name_km="ទឹកដោះគោស្រូវសាលី",
        base_unit="ml",
        purchase_unit="carton_1L",
        reorder_level=Decimal("2000.000000"),
        average_cost=Decimal("0.003200"),
        purchase_pack=Decimal("1000.000000"),
        barcode="885000100003",
    )
    ing_syrup = Ingredient(
        tenant_id=tenant.id,
        sku="ING-SYRUP",
        name="House Vanilla Bean Syrup",
        name_km="ទឹកស្ករវ៉ានីឡា",
        base_unit="ml",
        purchase_unit="batch_900ml",
        reorder_level=Decimal("500.000000"),
        average_cost=Decimal("0.005000"),
        purchase_pack=Decimal("900.000000"),
        barcode="885000100004",
    )
    ing_bread = Ingredient(
        tenant_id=tenant.id,
        sku="ING-BREAD",
        name="Artisan Ciabatta Roll",
        name_km="នំប៉័ងសាំងវិច",
        base_unit="pcs",
        purchase_unit="pack_10",
        reorder_level=Decimal("15.000000"),
        average_cost=Decimal("0.450000"),
        purchase_pack=Decimal("10.000000"),
    )
    ing_chicken = Ingredient(
        tenant_id=tenant.id,
        sku="ING-CHICKEN",
        name="Marinated Grilled Chicken Breast",
        name_km="សាច់មាន់ប្រឡាក់អាំង",
        base_unit="g",
        purchase_unit="pack_1kg",
        reorder_level=Decimal("1500.000000"),
        average_cost=Decimal("0.008500"),
        purchase_pack=Decimal("1000.000000"),
    )
    db.add_all([ing_beans, ing_dairy, ing_oat, ing_syrup, ing_bread, ing_chicken])
    await db.flush()

    bdate = compute_trading_date(now, pp01.zone, pp01.trading_cutoff)

    # PO & GRN DN-017: 2 bags x 1 kg coffee = 2000 g @ $24.00 ($0.012/g), then 45 g used by A017 -> 1955 g left (below/at 2000 g reorder threshold!)
    po_01 = PurchaseOrder(
        tenant_id=tenant.id,
        created_by=buyer_user.id,
        doc_no="PP01-PO-2026-0001",
        status="received",
        supplier_id=sup_coffee.id,
        outlet_id=pp01.id,
        expected_at=now - timedelta(days=1),
        currency="USD",
        total_amount=Decimal("24.0000"),
        approved_by=supervisor_user.id,
        ordered_lines=[
            {
                "ingredient_id": str(ing_beans.id),
                "sku": "ING-BEANS",
                "packs_ordered": 2,
                "pack_size": 1000,
                "unit_price": 12.00,
                "packs_received": 2,
            }
        ],
    )
    db.add(po_01)
    await db.flush()

    grn_01 = GoodsReceipt(
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        created_by=stock_user.id,
        doc_no="PP01-GRN-2026-0001",
        status="posted",
        purchase_id=po_01.id,
        location_id=loc_prep_pp.id,
        supplier_ref="DN-017",
        total=Decimal("24.0000"),
        accepted_lines=[{"ingredient_id": str(ing_beans.id), "packs_accepted": 2, "base_qty": 2000, "line_total": 24.00}],
    )
    db.add(grn_01)

    lot_beans = Lot(
        tenant_id=tenant.id,
        ingredient_id=ing_beans.id,
        location_id=loc_prep_pp.id,
        lot_code="LOT-BEANS-017",
        expiry=bdate + timedelta(days=90),
        received_at=now - timedelta(days=1),
        state_code="eligible",
        unit_cost=Decimal("0.012000"),
        eligible_from=now - timedelta(days=1),
        current_qty=Decimal("1955.000000"),  # 2000g received - 45g A017 usage = 1955g (triggers reorder alert <= 2000g!)
    )
    lot_dairy = Lot(
        tenant_id=tenant.id,
        ingredient_id=ing_dairy.id,
        location_id=loc_prep_pp.id,
        lot_code="LOT-DAIRY-101",
        expiry=bdate + timedelta(days=10),
        received_at=now - timedelta(days=1),
        state_code="eligible",
        unit_cost=Decimal("0.001800"),
        eligible_from=now - timedelta(days=1),
        current_qty=Decimal("8640.000000"),
    )
    lot_oat = Lot(
        tenant_id=tenant.id,
        ingredient_id=ing_oat.id,
        location_id=loc_prep_pp.id,
        lot_code="LOT-OAT-102",
        expiry=bdate + timedelta(days=45),
        received_at=now - timedelta(days=1),
        state_code="eligible",
        unit_cost=Decimal("0.003200"),
        eligible_from=now - timedelta(days=1),
        current_qty=Decimal("5000.000000"),
    )
    lot_syrup = Lot(
        tenant_id=tenant.id,
        ingredient_id=ing_syrup.id,
        location_id=loc_prep_pp.id,
        lot_code="LOT-SYRUP-B01",
        expiry=bdate + timedelta(days=21),
        received_at=now - timedelta(days=1),
        state_code="eligible",
        unit_cost=Decimal("0.005000"),
        eligible_from=now - timedelta(days=1),
        current_qty=Decimal("900.000000"),
    )
    lot_bread = Lot(
        tenant_id=tenant.id,
        ingredient_id=ing_bread.id,
        location_id=loc_prep_pp.id,
        lot_code="LOT-BREAD-201",
        expiry=bdate + timedelta(days=3),
        received_at=now - timedelta(hours=6),
        state_code="eligible",
        unit_cost=Decimal("0.450000"),
        eligible_from=now - timedelta(hours=6),
        current_qty=Decimal("39.000000"),
    )
    lot_chicken = Lot(
        tenant_id=tenant.id,
        ingredient_id=ing_chicken.id,
        location_id=loc_prep_pp.id,
        lot_code="LOT-CHICK-202",
        expiry=bdate + timedelta(days=4),
        received_at=now - timedelta(hours=6),
        state_code="eligible",
        unit_cost=Decimal("0.008500"),
        eligible_from=now - timedelta(hours=6),
        current_qty=Decimal("4880.000000"),
    )
    db.add_all([lot_beans, lot_dairy, lot_oat, lot_syrup, lot_bread, lot_chicken])
    await db.flush()

    mov_rcp_beans = Movement(
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        lot_id=lot_beans.id,
        signed_qty=Decimal("2000.000000"),
        source_ref="DN-017",
        event_type="receipt",
        occurred_at=now - timedelta(days=1),
    )
    mov_use_beans = Movement(
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        lot_id=lot_beans.id,
        signed_qty=Decimal("-45.000000"),
        source_ref="A017-LATTE",
        event_type="usage",
        occurred_at=now - timedelta(hours=2),
    )
    db.add_all([mov_rcp_beans, mov_use_beans])
    await db.flush()

    # Post EX-01 Coffee receipt journal ($24.00)
    await post_balanced_journal(
        db=db,
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        event_ref="GRN:DN-017",
        currency="USD",
        posting_date=bdate,
        lines=[
            {"account_code": "130", "debit": Decimal("24.00"), "credit": Decimal("0"), "description": "Coffee receipt DN-017 (2000g)"},
            {"account_code": "201", "debit": Decimal("0"), "credit": Decimal("24.00"), "description": "Supplier payable Mekong Roasters"},
        ],
        created_by=stock_user.id,
    )

    # 8. Menu Items, Variants, Modifier Groups, Options & Recipes
    mi_latte = MenuItem(
        tenant_id=tenant.id,
        sku="MNU-LATTE",
        category="Coffee",
        label_en="Iced Latte",
        label_km="កាហ្វេឡាតេទឹកកក",
        station_id=bar_pp.id,
        active=True,
        category_sort=1,
        availability={"channels": ["dine_in", "takeaway", "delivery"]},
    )
    mi_amer = MenuItem(
        tenant_id=tenant.id,
        sku="MNU-AMER",
        category="Coffee",
        label_en="Iced Americano",
        label_km="កាហ្វេអាមេរិកកាណូទឹកកក",
        station_id=bar_pp.id,
        active=True,
        category_sort=2,
        availability={"channels": ["dine_in", "takeaway", "delivery"]},
    )
    mi_matcha = MenuItem(
        tenant_id=tenant.id,
        sku="MNU-MATCHA",
        category="Beverage",
        label_en="Ceremonial Matcha Latte",
        label_km="ម៉ាត់ឆាឡាតេ",
        station_id=bar_pp.id,
        active=True,
        category_sort=3,
        availability={"channels": ["dine_in", "takeaway", "delivery"]},
    )
    mi_sandwich = MenuItem(
        tenant_id=tenant.id,
        sku="MNU-SAND",
        category="Food",
        label_en="Grilled Chicken Ciabatta Sandwich",
        label_km="នំសាំងវិចសាច់មាន់អាំង",
        station_id=kit_pp.id,
        active=True,
        category_sort=4,
        availability={"channels": ["dine_in", "takeaway", "delivery"]},
    )
    mi_cake = MenuItem(
        tenant_id=tenant.id,
        sku="MNU-CAKE",
        category="Bakery",
        label_en="Passion Fruit Cheesecake",
        label_km="នំខេកផាសិន",
        station_id=kit_pp.id,
        active=True,
        category_sort=5,
        availability={"channels": ["dine_in", "takeaway"]},
    )
    db.add_all([mi_latte, mi_amer, mi_matcha, mi_sandwich, mi_cake])
    await db.flush()

    v_latte_reg = Variant(
        tenant_id=tenant.id,
        item_id=mi_latte.id,
        size_code="REG",
        label_en="Regular (12oz)",
        label_km="ធម្មតា",
        price=Decimal("2.5000"),
        currency="USD",
        barcode="8859001001",
        available=True,
    )
    v_latte_lrg = Variant(
        tenant_id=tenant.id,
        item_id=mi_latte.id,
        size_code="LRG",
        label_en="Large (16oz)",
        label_km="កែវធំ",
        price=Decimal("3.0000"),
        currency="USD",
        barcode="8859001002",
        available=True,
    )
    v_amer_lrg = Variant(
        tenant_id=tenant.id,
        item_id=mi_amer.id,
        size_code="LRG",
        label_en="Large (16oz)",
        label_km="កែវធំ",
        price=Decimal("2.5000"),
        currency="USD",
        barcode="8859001003",
        available=True,
    )
    v_matcha_lrg = Variant(
        tenant_id=tenant.id,
        item_id=mi_matcha.id,
        size_code="LRG",
        label_en="Large (16oz)",
        label_km="កែវធំ",
        price=Decimal("3.5000"),
        currency="USD",
        barcode="8859001004",
        available=True,
    )
    v_sandwich = Variant(
        tenant_id=tenant.id,
        item_id=mi_sandwich.id,
        size_code="STD",
        label_en="Standard",
        label_km="ស្តង់ដារ",
        price=Decimal("4.5000"),
        currency="USD",
        barcode="8859002001",
        available=True,
    )
    v_cake = Variant(
        tenant_id=tenant.id,
        item_id=mi_cake.id,
        size_code="SLICE",
        label_en="Slice",
        label_km="១ ចំណិត",
        price=Decimal("3.7500"),
        currency="USD",
        barcode="8859003001",
        available=True,
    )
    db.add_all([v_latte_reg, v_latte_lrg, v_amer_lrg, v_matcha_lrg, v_sandwich, v_cake])
    await db.flush()

    # Meal Deal Combo (FR-018: $7.00 Coffee + Sandwich combo routed to Bar & Kitchen)
    mi_combo = MenuItem(
        tenant_id=tenant.id,
        sku="MNU-COMBO-01",
        category="Combo",
        label_en="Barista Lunch Combo (Latte + Sandwich)",
        label_km="ឈុតអាហារថ្ងៃត្រង់ (កាហ្វេឡាតេ + នំសាំងវិច)",
        station_id=bar_pp.id,
        active=True,
        category_sort=6,
        availability={
            "channels": ["dine_in", "takeaway"],
            "is_combo": True,
            "combo_components": [
                {"variant_id": str(v_latte_lrg.id), "quantity": 1},
                {"variant_id": str(v_sandwich.id), "quantity": 1},
            ],
        },
    )
    db.add(mi_combo)
    await db.flush()
    v_combo = Variant(
        tenant_id=tenant.id,
        item_id=mi_combo.id,
        size_code="SET",
        label_en="Combo Set",
        label_km="ឈុត",
        price=Decimal("7.0000"),
        currency="USD",
        barcode="8859009001",
        available=True,
    )
    db.add(v_combo)
    await db.flush()

    # Modifier groups for Iced Latte (FR-013..FR-016)
    mg_milk = ModifierGroup(
        tenant_id=tenant.id,
        item_id=mi_latte.id,
        group_name="Milk Choice",
        group_name_km="ជម្រើសទឹកដោះគោ",
        min_choices=1,
        max_choices=1,
        sort_order=1,
        published=True,
    )
    mg_extras = ModifierGroup(
        tenant_id=tenant.id,
        item_id=mi_latte.id,
        group_name="Espresso & Syrup Extras",
        group_name_km="បន្ថែមកាហ្វេ និងទឹកស្ករ",
        min_choices=0,
        max_choices=2,
        sort_order=2,
        published=True,
    )
    db.add_all([mg_milk, mg_extras])
    await db.flush()

    opt_dairy = Option(
        tenant_id=tenant.id,
        group_id=mg_milk.id,
        option_code="DAIRY_MILK",
        label_en="Fresh Dairy Milk",
        label_km="ទឹកដោះគោស្រស់",
        price_delta=Decimal("0.0000"),
        ingredient_delta={},
        active=True,
    )
    opt_oat = Option(
        tenant_id=tenant.id,
        group_id=mg_milk.id,
        option_code="OAT_MILK",
        label_en="Oat Milk Substitute",
        label_km="ប្តូរទឹកដោះគោស្រូវសាលី",
        price_delta=Decimal("0.5000"),
        ingredient_delta={
            "mode": "replace",
            "replaces_ingredient_id": str(ing_dairy.id),
            "replaces_sku": "ING-DAIRY",
            "ingredient_id": str(ing_oat.id),
            "ingredient_sku": "ING-OAT",
            "quantity": 180,
            "unit_code": "ml",
        },
        active=True,
    )
    opt_shot = Option(
        tenant_id=tenant.id,
        group_id=mg_extras.id,
        option_code="EXTRA_SHOT",
        label_en="Extra Espresso Shot (+9g)",
        label_km="បន្ថែមទឹកកាហ្វេ ១ សត",
        price_delta=Decimal("0.5000"),
        ingredient_delta={
            "mode": "add",
            "ingredient_id": str(ing_beans.id),
            "ingredient_sku": "ING-BEANS",
            "quantity": 9,
            "unit_code": "g",
        },
        active=True,
    )
    opt_vanilla = Option(
        tenant_id=tenant.id,
        group_id=mg_extras.id,
        option_code="VANILLA_SYRUP",
        label_en="Vanilla Bean Syrup (+20ml)",
        label_km="បន្ថែមទឹកស្ករវ៉ានីឡា",
        price_delta=Decimal("0.4000"),
        ingredient_delta={
            "mode": "add",
            "ingredient_id": str(ing_syrup.id),
            "ingredient_sku": "ING-SYRUP",
            "quantity": 20,
            "unit_code": "ml",
        },
        active=True,
    )
    db.add_all([opt_dairy, opt_oat, opt_shot, opt_vanilla])
    await db.flush()

    # Recipes (18g beans + 0.180 L = 180 ml dairy milk for Large Iced Latte; sandwich = 1 roll + 120g chicken)
    rec_latte = Recipe(
        tenant_id=tenant.id,
        variant_id=v_latte_lrg.id,
        name="Large Iced Latte v1",
        revision=1,
        servings=Decimal("1"),
        valid_from=valid_start,
        yield_unit="drink",
        status="published",
    )
    rec_latte_reg = Recipe(
        tenant_id=tenant.id,
        variant_id=v_latte_reg.id,
        name="Regular Iced Latte v1",
        revision=1,
        servings=Decimal("1"),
        valid_from=valid_start,
        yield_unit="drink",
        status="published",
    )
    rec_sandwich = Recipe(
        tenant_id=tenant.id,
        variant_id=v_sandwich.id,
        name="Grilled Chicken Sandwich v1",
        revision=1,
        servings=Decimal("1"),
        valid_from=valid_start,
        yield_unit="serving",
        status="published",
    )
    rec_syrup_batch = Recipe(
        tenant_id=tenant.id,
        output_ingredient_id=ing_syrup.id,
        name="House Vanilla Syrup Batch (900 ml)",
        revision=1,
        servings=Decimal("900"),
        valid_from=valid_start,
        yield_unit="ml",
        status="published",
    )
    db.add_all([rec_latte, rec_latte_reg, rec_sandwich, rec_syrup_batch])
    await db.flush()

    db.add_all(
        [
            Component(tenant_id=tenant.id, recipe_id=rec_latte.id, ingredient_id=ing_beans.id, quantity=Decimal("18"), unit_code="g", loss_factor=Decimal("0")),
            Component(tenant_id=tenant.id, recipe_id=rec_latte.id, ingredient_id=ing_dairy.id, quantity=Decimal("0.180"), unit_code="L", loss_factor=Decimal("0")),
            Component(tenant_id=tenant.id, recipe_id=rec_latte_reg.id, ingredient_id=ing_beans.id, quantity=Decimal("18"), unit_code="g", loss_factor=Decimal("0")),
            Component(tenant_id=tenant.id, recipe_id=rec_latte_reg.id, ingredient_id=ing_dairy.id, quantity=Decimal("150"), unit_code="ml", loss_factor=Decimal("0")),
            Component(tenant_id=tenant.id, recipe_id=rec_sandwich.id, ingredient_id=ing_bread.id, quantity=Decimal("1"), unit_code="pcs", loss_factor=Decimal("0")),
            Component(tenant_id=tenant.id, recipe_id=rec_sandwich.id, ingredient_id=ing_chicken.id, quantity=Decimal("120"), unit_code="g", loss_factor=Decimal("0")),
        ]
    )

    # 9. Price Book, Two-Drink Offer (-$1.00), FX Rate (1 USD = 4000 KHR), Loyalty Rule (1 pt / USD)
    db.add(
        PriceBook(
            tenant_id=tenant.id,
            outlet_id=pp01.id,
            name="PP01 Standard Counter & Dine-In USD",
            channel="takeaway",
            currency="USD",
            valid_from=valid_start,
            priority=10,
            prices={str(v_latte_lrg.id): "3.00", str(v_sandwich.id): "4.50"},
            published=True,
        )
    )
    db.add(
        Offer(
            tenant_id=tenant.id,
            code="PROMO-2DRINK",
            name="Two-Drink USD 1.00 Basket Offer",
            name_km="ប្រូម៉ូសិនទិញភេសជ្ជៈ ២ បញ្ចុះតម្លៃ $1.00",
            starts_at=now - timedelta(days=15),
            ends_at=now + timedelta(days=180),
            eligibility={"min_qty": 2, "categories": ["Coffee", "Beverage"]},
            amount=Decimal("1.0000"),
            stacking_code="EXCLUSIVE",
            active=True,
        )
    )
    fx_usd_khr = FxRate(
        tenant_id=tenant.id,
        from_currency="USD",
        to_currency="KHR",
        rate=Decimal("4000.00000000"),
        effective_at=valid_start,
        published=True,
    )
    fx_khr_usd = FxRate(
        tenant_id=tenant.id,
        from_currency="KHR",
        to_currency="USD",
        rate=Decimal("0.00025000"),
        effective_at=valid_start,
        published=True,
    )
    db.add_all([fx_usd_khr, fx_khr_usd])

    loy_rule = LoyaltyRule(
        tenant_id=tenant.id,
        name="1 Point per Whole USD Net Spend",
        points_per_unit=Decimal("1.00000000"),
        minimum_spend=Decimal("1.0000"),
        exclude_service_and_tax=True,
        rounding_mode="floor",
        version=1,
        effective_at=valid_start,
        published=True,
    )
    db.add(loy_rule)
    await db.flush()

    # 10. Areas & Dining Tables (Main Room T01..T04, Terrace T05..T08)
    area_main = Area(tenant_id=tenant.id, outlet_id=pp01.id, name="Main Room", name_km="បន្ទប់ធំខាងក្នុង", display_order=1, active=True)
    area_terr = Area(tenant_id=tenant.id, outlet_id=pp01.id, name="Garden Terrace", name_km="វេរ៉ង់ដាសួនច្បារ", display_order=2, active=True)
    db.add_all([area_main, area_terr])
    await db.flush()

    tables_created: dict[str, DiningTable] = {}
    for idx, lbl in enumerate(["T01", "T02", "T03", "T04"], start=1):
        dt = DiningTable(tenant_id=tenant.id, area_id=area_main.id, outlet_id=pp01.id, label=lbl, seats=4, map_position={"x": idx * 120, "y": 80})
        db.add(dt)
        tables_created[lbl] = dt
    for idx, lbl in enumerate(["T05", "T06", "T07", "T08"], start=1):
        dt = DiningTable(tenant_id=tenant.id, area_id=area_terr.id, outlet_id=pp01.id, label=lbl, seats=4, map_position={"x": idx * 120, "y": 220})
        db.add(dt)
        tables_created[lbl] = dt
    await db.flush()

    # 11. Customer & Consents
    cust_sokha = Customer(
        tenant_id=tenant.id,
        customer_no="CUST-0001",
        name="Sokha Pich",
        phone="+855 12 345 678",
        email="sokha.pich@example.com",
        locale="km",
        points_balance=10,
    )
    db.add(cust_sokha)
    await db.flush()
    db.add_all(
        [
            Consent(tenant_id=tenant.id, customer_id=cust_sokha.id, purpose="pickup_notice", channel="sms", allowed=True, recorded_by=cashier_user.id),
            Consent(tenant_id=tenant.id, customer_id=cust_sokha.id, purpose="promotional", channel="sms", allowed=False, recorded_by=cashier_user.id),
        ]
    )

    # 12. Open USD Shift at PP01 ($50.00 float) + Worked Order A017 (Appendix I!)
    shift_pp = Shift(
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        created_by=cashier_user.id,
        doc_no="PP01-SHF-2026-0001",
        status="open",
        terminal_id=term_pp01.id,
        cashier_id=cashier_user.id,
        opened_at=now - timedelta(hours=3),
        currency="USD",
        float_amount=Decimal("50.0000"),
        business_date=bdate,
    )
    db.add(shift_pp)
    await db.flush()

    # Advance pickup sequence to 17 so A017 matches Appendix I and subsequent orders start at A018
    db.add_all(
        [
            DocumentSequence(tenant_id=tenant.id, outlet_code="PP01", doc_type="PICKUP", period_key=bdate.isoformat(), current_value=17),
        ]
        # Every number used by the demo records is reserved, so new documents continue after them.
        + [
            DocumentSequence(tenant_id=tenant.id, outlet_code="PP01", doc_type=doc_type, period_key=str(bdate.year), current_value=last)
            for doc_type, last in {"RCP": 17, "ORD": 18, "CHK": 17, "SHF": 1, "TND": 2, "TKT": 2, "SES": 1, "PO": 1, "GRN": 1, "DSP": 1}.items()
        ]
    )

    ord_a017 = Order(
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        created_by=cashier_user.id,
        doc_no="PP01-ORD-2026-0017",
        status="fulfilled",
        terminal_id=term_pp01.id,
        channel="takeaway",
        pickup_no="A017",
        business_date=bdate,
        customer_id=cust_sokha.id,
        order_version=2,
        service_policy="prepay",
        send_revision=1,
    )
    db.add(ord_a017)
    await db.flush()

    ol_latte1 = OrderLine(
        tenant_id=tenant.id,
        order_id=ord_a017.id,
        variant_id=v_latte_lrg.id,
        quantity=Decimal("1"),
        billable_qty=Decimal("1"),
        unit_price=Decimal("3.0000"),
        recipe_id=rec_latte.id,
        note="No ice",
        revision=1,
        sent_revision=1,
        line_state="sent",
        option_snapshot={
            "options": [
                {"option_id": str(opt_dairy.id), "option_code": "DAIRY_MILK", "label_en": "Fresh Dairy Milk", "price_delta": 0.0, "quantity": 1},
                {"option_id": str(opt_shot.id), "option_code": "EXTRA_SHOT", "label_en": "Extra Espresso Shot (+9g)", "price_delta": 0.50, "quantity": 1},
            ]
        },
        route_snapshot={"station_id": str(bar_pp.id), "station_code": "BAR"},
    )
    ol_latte2 = OrderLine(
        tenant_id=tenant.id,
        order_id=ord_a017.id,
        variant_id=v_latte_lrg.id,
        quantity=Decimal("1"),
        billable_qty=Decimal("1"),
        unit_price=Decimal("3.0000"),
        recipe_id=rec_latte.id,
        revision=1,
        sent_revision=1,
        line_state="sent",
        option_snapshot={
            "options": [
                {"option_id": str(opt_dairy.id), "option_code": "DAIRY_MILK", "label_en": "Fresh Dairy Milk", "price_delta": 0.0, "quantity": 1}
            ]
        },
        route_snapshot={"station_id": str(bar_pp.id), "station_code": "BAR"},
    )
    ol_sand = OrderLine(
        tenant_id=tenant.id,
        order_id=ord_a017.id,
        variant_id=v_sandwich.id,
        quantity=Decimal("1"),
        billable_qty=Decimal("1"),
        unit_price=Decimal("4.5000"),
        recipe_id=rec_sandwich.id,
        note="No onion",
        revision=1,
        sent_revision=1,
        line_state="sent",
        option_snapshot={"options": []},
        route_snapshot={"station_id": str(kit_pp.id), "station_code": "KITCHEN"},
    )
    db.add_all([ol_latte1, ol_latte2, ol_sand])
    await db.flush()

    db.add(
        LineOption(
            tenant_id=tenant.id,
            line_id=ol_latte1.id,
            option_id=opt_shot.id,
            quantity=Decimal("1"),
            price_delta=Decimal("0.5000"),
            preparation_text="Extra Espresso Shot (+9g)",
        )
    )

    chk_a017 = Check(
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        created_by=cashier_user.id,
        doc_no="PP01-CHK-2026-0017",
        status="settled",
        order_id=ord_a017.id,
        currency="USD",
        subtotal=Decimal("11.0000"),
        discount=Decimal("1.0000"),
        service=Decimal("0.0000"),
        tax=Decimal("0.0000"),
        total=Decimal("10.0000"),
        paid_total=Decimal("10.0000"),
        balance_due=Decimal("0.0000"),
        pricing_snapshot={"applied_offers": ["PROMO-2DRINK"], "discounted_net": "10.00"},
    )
    db.add(chk_a017)
    await db.flush()

    db.add_all(
        [
            CheckLine(tenant_id=tenant.id, check_id=chk_a017.id, line_id=ol_latte1.id, quantity=Decimal("1"), gross=Decimal("3.50"), net=Decimal("3.18"), allocated_discount=Decimal("0.32")),
            CheckLine(tenant_id=tenant.id, check_id=chk_a017.id, line_id=ol_latte2.id, quantity=Decimal("1"), gross=Decimal("3.00"), net=Decimal("2.73"), allocated_discount=Decimal("0.27")),
            CheckLine(tenant_id=tenant.id, check_id=chk_a017.id, line_id=ol_sand.id, quantity=Decimal("1"), gross=Decimal("4.50"), net=Decimal("4.09"), allocated_discount=Decimal("0.41")),
        ]
    )

    tnd_cash = Tender(
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        created_by=cashier_user.id,
        doc_no="PP01-TND-2026-0001",
        status="applied",
        check_id=chk_a017.id,
        shift_id=shift_pp.id,
        method="cash",
        currency="USD",
        received=Decimal("4.0000"),
        applied=Decimal("4.0000"),
        tender_currency_applied=Decimal("4.0000"),
        change_amount=Decimal("0.0000"),
        operation_key="seed:a017:cash",
    )
    tnd_qr = Tender(
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        created_by=cashier_user.id,
        doc_no="PP01-TND-2026-0002",
        status="applied",
        check_id=chk_a017.id,
        shift_id=shift_pp.id,
        method="qr",
        currency="USD",
        received=Decimal("6.0000"),
        applied=Decimal("6.0000"),
        tender_currency_applied=Decimal("6.0000"),
        change_amount=Decimal("0.0000"),
        operation_key="seed:a017:qr",
        provider_ref="KHQR-ABA-20260017",
    )
    db.add_all([tnd_cash, tnd_qr])
    await db.flush()

    # Physical cash drawer entry: +$4 cash sale, -$2 ice supplier petty payout -> $50 + $4 - $2 = $52 expected!
    db.add_all(
        [
            CashEntry(
                tenant_id=tenant.id,
                outlet_id=pp01.id,
                created_by=cashier_user.id,
                shift_id=shift_pp.id,
                tender_id=tnd_cash.id,
                signed_amount=Decimal("4.0000"),
                reason_code="sale",
                event_ref="TND:PP01-TND-2026-0001",
            ),
            CashEntry(
                tenant_id=tenant.id,
                outlet_id=pp01.id,
                created_by=cashier_user.id,
                shift_id=shift_pp.id,
                signed_amount=Decimal("-2.0000"),
                reason_code="payout",
                event_ref="PAYOUT:PP01-2026-0001",
            ),
        ]
    )

    rcp_a017 = Receipt(
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        created_by=cashier_user.id,
        check_id=chk_a017.id,
        receipt_no=f"PP01-RCP-{bdate.year}-000017",
        locale="en",
        is_final=True,
        template_version=1,
        snapshot={
            "outlet_code": "PP01",
            "outlet_name": pp01.name,
            "outlet_name_km": pp01.name_km,
            "business_date": bdate.isoformat(),
            "order_no": ord_a017.doc_no,
            "pickup_no": "A017",
            "channel": "takeaway",
            "currency": "USD",
            "subtotal": "11.00",
            "discount": "1.00",
            "service": "0.00",
            "tax": "0.00",
            "total": "10.00",
            "tenders": [
                {"method": "cash", "currency": "USD", "applied": "4.00", "change": "0.00"},
                {"method": "qr", "currency": "USD", "applied": "6.00", "change": "0.00", "provider_ref": "KHQR-ABA-20260017"},
            ],
        },
    )
    db.add(rcp_a017)

    db.add(
        PointEvent(
            tenant_id=tenant.id,
            created_by=cashier_user.id,
            customer_id=cust_sokha.id,
            check_id=chk_a017.id,
            points=10,
            event_type="award",
            event_key=f"loyalty:award:{chk_a017.id}",
            rule_id=loy_rule.id,
        )
    )

    # Bar & Kitchen tickets for A017
    tkt_bar = Ticket(
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        station_id=bar_pp.id,
        order_id=ord_a017.id,
        doc_no="PP01-TKT-2026-0001",
        status="ready",
        send_key="seed:a017:rev1",
        send_revision=1,
        sent_at=now - timedelta(hours=2, minutes=10),
        acknowledged_at=now - timedelta(hours=2, minutes=9),
        started_at=now - timedelta(hours=2, minutes=8),
        ready_at=now - timedelta(hours=2, minutes=2),
    )
    tkt_kit = Ticket(
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        station_id=kit_pp.id,
        order_id=ord_a017.id,
        doc_no="PP01-TKT-2026-0002",
        status="ready",
        send_key="seed:a017:rev1",
        send_revision=1,
        sent_at=now - timedelta(hours=2, minutes=10),
        acknowledged_at=now - timedelta(hours=2, minutes=9),
        started_at=now - timedelta(hours=2, minutes=7),
        ready_at=now - timedelta(hours=2, minutes=1),
    )
    db.add_all([tkt_bar, tkt_kit])
    await db.flush()

    ti_l1 = TicketItem(
        tenant_id=tenant.id,
        ticket_id=tkt_bar.id,
        line_id=ol_latte1.id,
        line_revision=1,
        quantity=Decimal("1"),
        state_code="ready",
        attempt_key="seed:a017:l1",
        started_at=tkt_bar.started_at,
        ready_at=tkt_bar.ready_at,
        item_display={"label_en": "Iced Latte", "label_km": "កាហ្វេឡាតេទឹកកក", "size_code": "LRG", "note": "No ice"},
    )
    ti_l2 = TicketItem(
        tenant_id=tenant.id,
        ticket_id=tkt_bar.id,
        line_id=ol_latte2.id,
        line_revision=1,
        quantity=Decimal("1"),
        state_code="ready",
        attempt_key="seed:a017:l2",
        started_at=tkt_bar.started_at,
        ready_at=tkt_bar.ready_at,
        item_display={"label_en": "Iced Latte", "label_km": "កាហ្វេឡាតេទឹកកក", "size_code": "LRG"},
    )
    ti_s1 = TicketItem(
        tenant_id=tenant.id,
        ticket_id=tkt_kit.id,
        line_id=ol_sand.id,
        line_revision=1,
        quantity=Decimal("1"),
        state_code="ready",
        attempt_key="seed:a017:s1",
        started_at=tkt_kit.started_at,
        ready_at=tkt_kit.ready_at,
        item_display={"label_en": "Grilled Chicken Ciabatta Sandwich", "label_km": "នំសាំងវិចសាច់មាន់អាំង", "size_code": "STD", "note": "No onion"},
    )
    db.add_all([ti_l1, ti_l2, ti_s1])
    await db.flush()

    db.add(
        UsageEvent(
            tenant_id=tenant.id,
            outlet_id=pp01.id,
            ticket_item_id=ti_l1.id,
            ingredient_id=ing_beans.id,
            lot_id=lot_beans.id,
            quantity=Decimal("45.000000"),
            unit_cost=Decimal("0.012000"),
            event_key="seed:usage:a017:beans",
            movement_id=mov_use_beans.id,
        )
    )

    db.add(
        PickupQueue(
            tenant_id=tenant.id,
            outlet_id=pp01.id,
            order_id=ord_a017.id,
            public_code="A017",
            counter_label="Counter 1",
            state="ready",
            ready_at=now - timedelta(minutes=8),
        )
    )

    # Post EX-02 Guest sale ($4 Cash + $6 QR = $10 Sales) & EX-03 Coffee issue ($0.54)
    await post_balanced_journal(
        db=db,
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        event_ref=f"SALE:{chk_a017.doc_no}",
        currency="USD",
        posting_date=bdate,
        lines=[
            {"account_code": "101", "debit": Decimal("4.00"), "credit": Decimal("0"), "description": "Cash receipt A017"},
            {"account_code": "102", "debit": Decimal("6.00"), "credit": Decimal("0"), "description": "QR clearing A017"},
            {"account_code": "400", "debit": Decimal("0"), "credit": Decimal("10.00"), "description": "Menu sales A017"},
        ],
        created_by=cashier_user.id,
    )
    await post_balanced_journal(
        db=db,
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        event_ref="COGS:seed:a017",
        currency="USD",
        posting_date=bdate,
        lines=[
            {"account_code": "501", "debit": Decimal("0.54"), "credit": Decimal("0"), "description": "Coffee bean issue 45g @ $0.012"},
            {"account_code": "130", "debit": Decimal("0"), "credit": Decimal("0.54"), "description": "Inventory deduction LOT-BEANS-017"},
        ],
        created_by=barista_user.id,
    )

    # Active Dine-In Session on T04 (3 guests) & Delivery Partner Order EXT17 (WF-13 / EX-05)
    sess_t04 = TableSession(
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        created_by=server_user.id,
        doc_no="PP01-SES-2026-0001",
        status="open",
        table_id=tables_created["T04"].id,
        server_id=server_user.id,
        guests=3,
        opened_at=now - timedelta(minutes=25),
        origin_area_id=area_main.id,
    )
    db.add(sess_t04)
    await db.flush()

    ord_ext17 = Order(
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        created_by=server_user.id,
        doc_no="PP01-ORD-2026-0018",
        status="submitted",
        terminal_id=term_pp01.id,
        channel="delivery",
        pickup_no="D-EXT17",
        business_date=bdate,
        order_version=1,
        service_policy="postpay",
        send_revision=1,
    )
    db.add(ord_ext17)
    await db.flush()

    co_ext17 = ChannelOrder(
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        order_id=ord_ext17.id,
        partner_code="FoodPanda",
        external_ref="EXT17",
        promised_at=now + timedelta(minutes=20),
        status="accepted",
        payload={"partner": "FoodPanda", "external_ref": "EXT17", "gross_usd": 20.00, "fee_usd": 3.00},
    )
    db.add(co_ext17)
    await db.flush()

    db.add(
        Dispatch(
            tenant_id=tenant.id,
            outlet_id=pp01.id,
            created_by=server_user.id,
            doc_no="PP01-DSP-2026-0001",
            status="ready",
            order_id=ord_ext17.id,
            courier_ref="C-04",
            delivery_address="#18, St. 288, BKK1, Phnom Penh",
            recipient_phone="+855 17 555 999",
            promised_at=now + timedelta(minutes=20),
        )
    )
    db.add(
        PartnerSettlement(
            tenant_id=tenant.id,
            outlet_id=pp01.id,
            channel_order_id=co_ext17.id,
            gross=Decimal("20.0000"),
            fee=Decimal("3.0000"),
            net=Decimal("17.0000"),
            currency="USD",
            received=Decimal("16.0000"),
            shortage=Decimal("1.0000"),
            status="exception",
        )
    )
    await post_balanced_journal(
        db=db,
        tenant_id=tenant.id,
        outlet_id=pp01.id,
        event_ref="PARTNER:EXT17",
        currency="USD",
        posting_date=bdate,
        lines=[
            {"account_code": "103", "debit": Decimal("17.00"), "credit": Decimal("0"), "description": "Partner receivable EXT17"},
            {"account_code": "502", "debit": Decimal("3.00"), "credit": Decimal("0"), "description": "Platform fee EXT17"},
            {"account_code": "400", "debit": Decimal("0"), "credit": Decimal("20.00"), "description": "Delivery menu sales EXT17"},
        ],
        created_by=finance_user.id,
    )

    db.add(
        DeviceJob(
            tenant_id=tenant.id,
            outlet_id=pp01.id,
            terminal_id=term_pp01.id,
            source_ref=str(rcp_a017.id),
            job_type="receipt_print",
            operation_key="seed:job:rcp:a017",
            outcome="acknowledged",
            attempt_count=1,
            acknowledged_at=now - timedelta(hours=2),
            payload={"receipt_no": rcp_a017.receipt_no},
        )
    )

    # Operational Notifications
    db.add_all(
        [
            Notification(
                tenant_id=tenant.id,
                outlet_id=pp01.id,
                severity="warning",
                category="inventory",
                title="Reorder Threshold Reached: House Espresso Beans",
                message="Available balance is 1,955 g (threshold 2,000 g) at PP01-BAR-BIN.",
                href="/inv/workspace",
            ),
            Notification(
                tenant_id=tenant.id,
                outlet_id=pp01.id,
                severity="danger",
                category="delivery",
                title="Partner Settlement Shortage: EXT17",
                message="FoodPanda remitted USD 16.00 against USD 17.00 expected (USD 1.00 shortage).",
                href="/dlv/partner-settlements",
            ),
            Notification(
                tenant_id=tenant.id,
                outlet_id=pp01.id,
                severity="info",
                category="pickup",
                title="Order A017 Ready at Counter 1",
                message="Bar and Kitchen stations marked A017 ready for guest handoff.",
                href="/kds/workspace",
            ),
        ]
    )

    await record_audit_event(
        db,
        tenant.id,
        "SYSTEM_SEED",
        "BASELINE_INITIALIZED",
        "ICTBMC-FBPOS-SRS-2026-001",
        {"outlets": ["PP01", "SR01"], "worked_fixture": "A017", "partner_fixture": "EXT17"},
        outlet_id=pp01.id,
    )

    await db.commit()
    return {"status": "seeded", "tenant_id": str(tenant.id), "pp01_id": str(pp01.id), "sr01_id": str(sr01.id)}
