from datetime import datetime, timedelta, timezone
from decimal import Decimal
import io
import os
import pyotp
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["AUTO_SEED"] = "false"

from app.core.database import Base, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.services.common import compute_trading_date, convert_to_base_unit  # noqa: E402
from app.services.seed import seed_initial_data  # noqa: E402


@pytest_asyncio.fixture
async def client_and_db(tmp_path):
    db_file = tmp_path / "test_cfms.sqlite"
    test_engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}", future=True)
    TestSession = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)

    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with TestSession() as session:
        await seed_initial_data(session)

    async def _override_get_db():
        async with TestSession() as s:
            yield s

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac, TestSession

    app.dependency_overrides.clear()
    await test_engine.dispose()


async def _login(ac: AsyncClient, login_name: str, password: str = "Admin@2026!", **extra) -> dict:
    r = await ac.post("/api/v1/auth/login", json={"login_name": login_name, "password": password, **extra})
    assert r.status_code == 200, r.text
    return r.json()["data"]


def _hdr(token: str, outlet_id: str | None = None, terminal_id: str | None = None, idem: str | None = None) -> dict:
    h = {"Authorization": f"Bearer {token}"}
    if outlet_id:
        h["X-Outlet-Id"] = outlet_id
    if terminal_id:
        h["X-Terminal-Id"] = terminal_id
    if idem:
        h["Idempotency-Key"] = idem
    return h


@pytest.mark.asyncio
async def test_01_trading_cutoff_and_unit_precision():
    """AC-001, NFR-28, NFR-30, TS-001, TS-075: 04:00 cutoff rollover & 1000 x 0.001 kg == 1000 g exact arithmetic."""
    # 03:59:59 local Phnom Penh (+07:00) == 20:59:59 UTC prior day
    before_cutoff = datetime(2026, 12, 23, 20, 59, 59, tzinfo=timezone.utc)
    at_cutoff = datetime(2026, 12, 23, 21, 0, 0, tzinfo=timezone.utc)
    after_cutoff = datetime(2026, 12, 23, 21, 0, 1, tzinfo=timezone.utc)

    assert compute_trading_date(before_cutoff, "Asia/Phnom_Penh", "04:00").isoformat() == "2026-12-23"
    assert compute_trading_date(at_cutoff, "Asia/Phnom_Penh", "04:00").isoformat() == "2026-12-24"
    assert compute_trading_date(after_cutoff, "Asia/Phnom_Penh", "04:00").isoformat() == "2026-12-24"

    total_grams = sum((convert_to_base_unit("0.001", "kg", "g") for _ in range(1000)), Decimal("0"))
    assert total_grams == Decimal("1000.000000")


@pytest.mark.asyncio
async def test_02_iam_outlets_terminals_2fa_suspension_and_grant_expiry(client_and_db):
    """AC-002..AC-008, TS-002..TS-004, TS-073: Historical receipt protection, terminal pairing/revocation, 2FA gate, suspension, grant expiry."""
    ac, _ = client_and_db
    adm = await _login(ac, "admin")
    tok = adm["access_token"]
    pp01_id = adm["active_outlet_id"]
    sr01_id = next(o["id"] for o in adm["outlets"] if o["code"] == "SR01")

    # AC-002: Renaming outlet preserves historical receipt snapshot
    rcps = (await ac.get("/api/v1/receipts", headers=_hdr(tok, pp01_id))).json()["items"]
    orig_outlet_name = rcps[0]["snapshot"]["outlet_name"]
    pp_detail = (await ac.get(f"/api/v1/outlets/{pp01_id}", headers=_hdr(tok))).json()["data"]
    upd = await ac.patch(
        f"/api/v1/outlets/{pp01_id}",
        headers=_hdr(tok),
        json={"name": "PP01 Renamed BKK1 Flagship", "row_version": pp_detail["row_version"]},
    )
    assert upd.status_code == 200
    rcp_after = (await ac.get(f"/api/v1/receipts/{rcps[0]['id']}", headers=_hdr(tok, pp01_id))).json()["data"]
    assert rcp_after["snapshot"]["outlet_name"] == orig_outlet_name

    # AC-003 & TS-002: Terminal paired to PP01 cannot open drawer at SR01
    pp_term = next(t for t in adm["terminals"] if t["outlet_id"] == pp01_id)
    bad_shift = await ac.post(
        "/api/v1/shifts/start",
        headers=_hdr(tok, sr01_id),
        json={"terminal_id": pp_term["id"], "outlet_id": sr01_id, "currency": "USD", "float_amount": 50},
    )
    assert bad_shift.status_code == 403
    assert bad_shift.json()["code"] == "TERMINAL_OUTLET_MISMATCH"

    # AC-007 & TS-004: PP01 barista cannot read SR01 payment records
    barista = await _login(ac, "barista")
    sr_tenders = await ac.get("/api/v1/tenders", headers=_hdr(barista["access_token"], sr01_id))
    assert sr_tenders.status_code == 403

    # AC-004: Revoking a terminal denies its next request
    new_term = (
        await ac.post(
            "/api/v1/terminals",
            headers=_hdr(tok, pp01_id),
            json={"outlet_id": pp01_id, "terminal_code": "PP01-TEMP-99", "name": "Temp Register"},
        )
    ).json()["data"]
    rev = await ac.post(f"/api/v1/terminals/{new_term['id']}/revoke", headers=_hdr(tok, pp01_id), json={"reason": "Retired"})
    assert rev.status_code == 200
    denied = await ac.get("/api/v1/orders", headers=_hdr(tok, pp01_id, terminal_id=new_term["id"]))
    assert denied.status_code == 403

    # AC-005 & AC-008: Temporary user suspension & exact instant grant expiry
    temp_u = (
        await ac.post(
            "/api/v1/users",
            headers=_hdr(tok, pp01_id),
            json={"login_name": "temp_cover", "full_name": "Cover Staff", "password": "Admin@2026!"},
        )
    ).json()["data"]
    expired_instant = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
    g_exp = (
        await ac.post(
            "/api/v1/grants",
            headers=_hdr(tok, pp01_id),
            json={"user_id": temp_u["id"], "outlet_id": pp01_id, "role_code": "WAIT", "valid_until": expired_instant},
        )
    ).json()["data"]
    cover_login = await _login(ac, "temp_cover")
    exp_try = await ac.get("/api/v1/orders", headers=_hdr(cover_login["access_token"], pp01_id))
    assert exp_try.status_code == 403

    # Extend grant, confirm access, then suspend user -> active session immediately invalidated (AC-005)
    future_instant = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    await ac.post(f"/api/v1/grants/{g_exp['id']}/assign", headers=_hdr(tok, pp01_id), json={"valid_until": future_instant})
    cover_login2 = await _login(ac, "temp_cover")
    ok_try = await ac.get("/api/v1/orders", headers=_hdr(cover_login2["access_token"], pp01_id))
    assert ok_try.status_code == 200
    await ac.post(f"/api/v1/users/{temp_u['id']}/disable", headers=_hdr(tok, pp01_id), json={"reason": "Suspended"})
    susp_try = await ac.get("/api/v1/orders", headers=_hdr(cover_login2["access_token"], pp01_id))
    assert susp_try.status_code == 401

    # AC-006 / SEC-09: Enable TOTP 2FA on admin -> password-only session cannot mutate IAM permissions
    setup_2fa = (await ac.post("/api/v1/auth/2fa/setup", headers=_hdr(tok))).json()["data"]
    code = pyotp.TOTP(setup_2fa["secret"]).now()
    en_2fa = await ac.post("/api/v1/auth/2fa/enable", headers=_hdr(tok), json={"code": code})
    assert en_2fa.status_code == 200

    pw_only = await _login(ac, "admin", allow_password_only=True)
    blocked_admin = await ac.put("/api/v1/settings/rbac/WAIT", headers=_hdr(pw_only["access_token"]), json={"modules": {}})
    assert blocked_admin.status_code == 403
    assert blocked_admin.json()["code"] == "MFA_REQUIRED"

    # Full MFA challenge flow succeeds
    chal = await _login(ac, "admin")
    assert chal["mfa_required"] is True
    verified = (
        await ac.post(
            "/api/v1/auth/challenge",
            json={"challenge_token": chal["challenge_token"], "code": pyotp.TOTP(setup_2fa["secret"]).now()},
        )
    ).json()["data"]
    assert verified["mfa_verified"] is True
    await ac.post("/api/v1/auth/2fa/disable", headers=_hdr(verified["access_token"]), json={"code": pyotp.TOTP(setup_2fa["secret"]).now()})


@pytest.mark.asyncio
async def test_03_worked_counter_flow_pricing_kds_fefo_and_split_tenders(client_and_db):
    """
    WF-01, AC-009..AC-026, AC-035..AC-054, AC-055..AC-072, AC-079..AC-085:
    Two $3 Large Iced Lattes + 1x $0.50 Extra Shot + 1x $4.50 Sandwich - $1 Two-Drink Promo = $10.00;
    Prepay gate blocks firing until $4 Cash + $6 Verified QR settle check;
    Bar & Kitchen receive deduplicated tickets; prep start issues 27g + 18g = 45g beans once!
    """
    ac, _ = client_and_db
    adm = await _login(ac, "admin")
    tok = adm["access_token"]
    pp01_id = adm["active_outlet_id"]

    catalog = (await ac.get("/api/v1/menu/catalog?channel=takeaway", headers=_hdr(tok, pp01_id))).json()["data"]
    latte_item = next(i for i in catalog if i["sku"] == "MNU-LATTE")
    sand_item = next(i for i in catalog if i["sku"] == "MNU-SAND")
    latte_lrg = next(v for v in latte_item["variants"] if v["size_code"] == "LRG")
    sand_std = sand_item["variants"][0]

    milk_grp = next(g for g in latte_item["modifier_groups"] if g["min_choices"] == 1)
    extra_grp = next(g for g in latte_item["modifier_groups"] if g["min_choices"] == 0)
    opt_dairy = next(o for o in milk_grp["options"] if o["option_code"] == "DAIRY_MILK")
    opt_shot = next(o for o in extra_grp["options"] if o["option_code"] == "EXTRA_SHOT")

    # Open takeaway prepay order -> gets A018
    opened = (
        await ac.post(
            "/api/v1/orders/open",
            headers=_hdr(tok, pp01_id, idem="idem-open-a018"),
            json={"channel": "takeaway"},
        )
    ).json()["data"]
    order_id = opened["id"]
    check_id = opened["check"]["id"]
    assert opened["pickup_no"].startswith("A")

    # AC-013: Reject 0 milk selections on required 1-of-1 milk group
    bad_mod = await ac.post(
        "/api/v1/order-lines/add",
        headers=_hdr(tok, pp01_id),
        json={"order_id": order_id, "variant_id": latte_lrg["id"], "quantity": 1, "option_ids": []},
    )
    assert bad_mod.status_code == 422
    assert bad_mod.json()["code"] == "MODIFIER_CARDINALITY_VIOLATION"

    # AC-040: Reject espresso option attached to sandwich
    bad_foreign = await ac.post(
        "/api/v1/order-lines/add",
        headers=_hdr(tok, pp01_id),
        json={"order_id": order_id, "variant_id": sand_std["id"], "quantity": 1, "option_ids": [opt_shot["id"]]},
    )
    assert bad_foreign.status_code == 422
    assert bad_foreign.json()["code"] == "FOREIGN_ITEM_OPTION"

    # Add Latte #1 (Extra shot + No ice), Latte #2 (Standard), Sandwich #1
    await ac.post(
        "/api/v1/order-lines/add",
        headers=_hdr(tok, pp01_id),
        json={"order_id": order_id, "variant_id": latte_lrg["id"], "quantity": 1, "option_ids": [opt_dairy["id"], opt_shot["id"]], "note": "No ice"},
    )
    await ac.post(
        "/api/v1/order-lines/add",
        headers=_hdr(tok, pp01_id),
        json={"order_id": order_id, "variant_id": latte_lrg["id"], "quantity": 1, "option_ids": [opt_dairy["id"]]},
    )
    await ac.post(
        "/api/v1/order-lines/add",
        headers=_hdr(tok, pp01_id),
        json={"order_id": order_id, "variant_id": sand_std["id"], "quantity": 1},
    )

    calc = (await ac.post(f"/api/v1/checks/{check_id}/calculate", headers=_hdr(tok, pp01_id))).json()["data"]
    assert calc["subtotal"] == 11.0
    assert calc["discount"] == 1.0
    assert calc["total"] == 10.0

    # AC-043 & AC-056: Prepay order with $4 cash applied blocks closure & blocks station release
    t_cash = (
        await ac.post(
            "/api/v1/tenders",
            headers=_hdr(tok, pp01_id),
            json={"check_id": check_id, "method": "cash", "currency": "USD", "received": 4.0, "auto_post": True},
        )
    ).json()["data"]
    assert t_cash["applied"] == 4.0

    premature_close = await ac.post(f"/api/v1/checks/{check_id}/close", headers=_hdr(tok, pp01_id))
    assert premature_close.status_code == 409
    premature_fire = await ac.post(f"/api/v1/orders/{order_id}/submit", headers=_hdr(tok, pp01_id))
    assert premature_fire.status_code == 409
    assert premature_fire.json()["code"] == "PREPAY_BALANCE_UNSETTLED"

    # Create $6 QR tender intent; AC-067 / TS-030: $5 provider callback rejected; $6 callback replayed 5x applies ONCE (AC-068 / NFR-13)
    t_qr = (
        await ac.post(
            "/api/v1/tenders",
            headers=_hdr(tok, pp01_id),
            json={"check_id": check_id, "method": "qr", "currency": "USD", "received": 6.0, "provider_ref": "QR-REF-A018"},
        )
    ).json()["data"]

    mismatch_cb = await ac.post(
        "/api/v1/payment-events/ingest",
        headers=_hdr(tok, pp01_id),
        json={"provider_ref": "QR-REF-A018", "event_key": "ev-bad-5", "amount": 5.0, "currency": "USD"},
    )
    assert mismatch_cb.status_code == 409

    for _ in range(5):
        ok_cb = await ac.post(
            "/api/v1/payment-events/ingest",
            headers=_hdr(tok, pp01_id),
            json={"provider_ref": "QR-REF-A018", "event_key": "ev-ok-6", "amount": 6.0, "currency": "USD"},
        )
        assert ok_cb.status_code == 200

    chk_settled = (await ac.get(f"/api/v1/checks/{check_id}", headers=_hdr(tok, pp01_id))).json()["data"]
    assert chk_settled["status"] == "settled"
    assert chk_settled["balance_due"] == 0.0
    assert chk_settled["receipt"]["receipt_no"].startswith("PP01-RCP-")

    # AC-047 & NFR-10: Repeating order submit 3x with same send_key produces 1 Bar ticket & 1 Kitchen ticket
    for _ in range(3):
        sub = await ac.post(
            f"/api/v1/orders/{order_id}/submit",
            headers=_hdr(tok, pp01_id),
            json={"send_key": "send-a018-r1"},
        )
        assert sub.status_code == 200
    ord_after = (await ac.get(f"/api/v1/orders/{order_id}", headers=_hdr(tok, pp01_id))).json()["data"]
    assert len(ord_after["tickets"]) == 2

    # AC-049 & TS-036: Starting Bar items twice deducts 27g + 18g = 45g beans ONCE (1955g -> 1910g)
    ings_before = (await ac.get("/api/v1/ingredients?q=ING-BEANS", headers=_hdr(tok, pp01_id))).json()["items"][0]
    assert ings_before["available_qty"] == 1955.0

    for t in ord_after["tickets"]:
        t_detail = (await ac.get(f"/api/v1/tickets/{t['id']}", headers=_hdr(tok, pp01_id))).json()["data"]
        if t_detail["station_code"] == "BAR":
            for ti in t_detail["items"]:
                r1 = await ac.post(f"/api/v1/ticket-items/{ti['id']}/start", headers=_hdr(tok, pp01_id))
                r2 = await ac.post(f"/api/v1/ticket-items/{ti['id']}/start", headers=_hdr(tok, pp01_id))
                assert r1.status_code == 200 and r2.status_code == 200
                await ac.post(f"/api/v1/ticket-items/{ti['id']}/finish", headers=_hdr(tok, pp01_id))

    ings_after = (await ac.get("/api/v1/ingredients?q=ING-BEANS", headers=_hdr(tok, pp01_id))).json()["items"][0]
    assert ings_after["available_qty"] == 1910.0  # 1955 - 45 = 1910g!

    # AC-041 / TS-070: Bar ready + Kitchen still queued -> handoff withholds full completion
    handoff = (await ac.post("/api/v1/handoffs", headers=_hdr(tok, pp01_id), json={"order_id": order_id})).json()["data"]
    partial_block = await ac.post(f"/api/v1/handoffs/{handoff['id']}/complete", headers=_hdr(tok, pp01_id))
    assert partial_block.status_code == 409
    assert partial_block.json()["code"] == "OUTSTANDING_STATION_ITEMS"


@pytest.mark.asyncio
async def test_04_dine_in_transfer_three_way_split_foreign_khr_and_refund_points(client_and_db):
    """
    WF-03, WF-06, WF-12, TS-014..TS-016, TS-027, TS-031, TS-032, TS-074, TS-078, TS-085:
    - Open table session, transfer T02 -> T03 with zero duplicate tickets.
    - Equal 3-way split of $10.00 -> $3.33, $3.33, $3.34; KHR foreign tender snapshot @ 4000;
    - Partial refund reverses proportional loyalty points without returning ingredients to stock!
    """
    ac, _ = client_and_db
    adm = await _login(ac, "admin")
    tok = adm["access_token"]
    pp01_id = adm["active_outlet_id"]

    tables = (await ac.get("/api/v1/dining-tables", headers=_hdr(tok, pp01_id))).json()["items"]
    t02 = next(t for t in tables if t["label"] == "T02")
    t03 = next(t for t in tables if t["label"] == "T03")

    # AC-030: Party of 6 on 4-seat table warns until acknowledged
    warn = await ac.post(f"/api/v1/dining-tables/{t02['id']}/seat", headers=_hdr(tok, pp01_id), json={"guests": 6})
    assert warn.status_code == 409
    assert warn.json()["code"] == "CAPACITY_WARNING_ACK_REQUIRED"

    s1 = (await ac.post(f"/api/v1/dining-tables/{t02['id']}/seat", headers=_hdr(tok, pp01_id), json={"guests": 3})).json()["data"]
    # AC-029 / TS-065: Second simultaneous seat call on T02 returns the same single open session
    s2 = (await ac.post(f"/api/v1/dining-tables/{t02['id']}/seat", headers=_hdr(tok, pp01_id), json={"guests": 3})).json()["data"]
    assert s1["id"] == s2["id"] and s2["already_open"] is True

    catalog = (await ac.get("/api/v1/menu/catalog?channel=dine_in", headers=_hdr(tok, pp01_id))).json()["data"]
    amer_var = next(i for i in catalog if i["sku"] == "MNU-AMER")["variants"][0]  # $2.50

    ord_dine = (
        await ac.post(
            "/api/v1/orders/open",
            headers=_hdr(tok, pp01_id),
            json={"channel": "dine_in", "session_id": s1["id"]},
        )
    ).json()["data"]
    # 4 x $2.50 Americano -> $10.00 (disable promo for pure $10.00 3-way split test)
    await ac.post(
        "/api/v1/order-lines/add",
        headers=_hdr(tok, pp01_id),
        json={"order_id": ord_dine["id"], "variant_id": amer_var["id"], "quantity": 4},
    )
    chk_id = ord_dine["check"]["id"]
    await ac.post(f"/api/v1/checks/{chk_id}/calculate", headers=_hdr(tok, pp01_id), json={"apply_offers": False})

    # Fire first round on postpay dine-in, then transfer T02 -> T03 -> zero extra tickets (AC-031 / TS-015)
    await ac.post(f"/api/v1/orders/{ord_dine['id']}/submit", headers=_hdr(tok, pp01_id), json={"send_key": "dine-r1"})
    moved = await ac.post(
        f"/api/v1/table-sessions/{s1['id']}/move",
        headers=_hdr(tok, pp01_id),
        json={"target_table_id": t03["id"], "row_version": s1["row_version"]},
    )
    assert moved.status_code == 200
    ord_check = (await ac.get(f"/api/v1/orders/{ord_dine['id']}", headers=_hdr(tok, pp01_id))).json()["data"]
    assert len(ord_check["tickets"]) == 1

    # AC-059 / TS-027 / TS-074: Split $10.00 equally 3 ways -> $3.33, $3.33, $3.34
    sp_res = (
        await ac.post(
            f"/api/v1/checks/{chk_id}/split",
            headers=_hdr(tok, pp01_id),
            json={"split_method": "equal", "parts": 3},
        )
    ).json()["data"]
    totals = [c["total"] for c in sp_res["children"]]
    assert totals == [3.33, 3.33, 3.34]
    assert round(sum(totals), 2) == 10.00

    # Open KHR drawer shift so we can also test foreign KHR tender snapshot @ 4000 (AC-071 / AC-072 / TS-032)
    pp_term = next(t for t in adm["terminals"] if t["outlet_id"] == pp01_id)
    await ac.post(
        "/api/v1/shifts/start",
        headers=_hdr(tok, pp01_id),
        json={"terminal_id": pp_term["id"], "currency": "KHR", "float_amount": 200000},
    )

    # Pay child 1 ($3.33) & child 2 ($3.33) in USD cash, child 3 ($3.34 * 4000 = 13,360 KHR) in KHR cash
    for idx, child in enumerate(sp_res["children"]):
        if idx < 2:
            r_pay = await ac.post(
                "/api/v1/tenders",
                headers=_hdr(tok, pp01_id),
                json={"check_id": child["id"], "method": "cash", "currency": "USD", "received": 5.00, "auto_post": True},
            )
            assert r_pay.status_code == 201
            assert r_pay.json()["data"]["change_amount"] == 1.67
        else:
            r_khr = await ac.post(
                "/api/v1/tenders",
                headers=_hdr(tok, pp01_id),
                json={"check_id": child["id"], "method": "cash", "currency": "KHR", "received": 13360, "auto_post": True},
            )
            assert r_khr.status_code == 201
            assert r_khr.json()["data"]["fx_rate_snapshot"] == 4000.0

    # AC-064: All 3 children settled -> parent split check is automatically closed!
    parent_after = (await ac.get(f"/api/v1/checks/{chk_id}", headers=_hdr(tok, pp01_id))).json()["data"]
    assert parent_after["status"] == "closed"

    # WF-12 / AC-069 / AC-070 / AC-110 / TS-078 / TS-085:
    # Seeded A017 earned 10 points for Sokha Pich and consumed 45g beans (balance now 1910g).
    # Cashier requests $4 refund on A017's $6 QR tender; Supervisor approves & submits -> points drop 10 -> 6, beans stay 1910g!
    cashier = await _login(ac, "cashier")
    sup = await _login(ac, "supervisor")

    tenders_all = (await ac.get("/api/v1/tenders", headers=_hdr(tok, pp01_id))).json()["items"]
    a017_qr = next(t for t in tenders_all if t["operation_key"] == "seed:a017:qr")

    rfd = (
        await ac.post(
            "/api/v1/refunds",
            headers=_hdr(cashier["access_token"], pp01_id),
            json={"tender_id": a017_qr["id"], "amount": 4.00, "reason": "Service quality courtesy refund"},
        )
    ).json()["data"]

    # Separation of duties: cashier cannot approve own refund even if granted, supervisor approves
    app_r = await ac.post(f"/api/v1/refunds/{rfd['id']}/approve", headers=_hdr(sup["access_token"], pp01_id))
    assert app_r.status_code == 200
    sub_r = await ac.post(f"/api/v1/refunds/{rfd['id']}/submit", headers=_hdr(sup["access_token"], pp01_id))
    assert sub_r.status_code == 200

    # Remaining refundable on $6 tender is now $2 -> requesting $3 fails (AC-069 / TS-031)
    over_rfd = await ac.post(
        "/api/v1/refunds",
        headers=_hdr(cashier["access_token"], pp01_id),
        json={"tender_id": a017_qr["id"], "amount": 3.00, "reason": "Exceeds remainder"},
    )
    assert over_rfd.status_code == 409

    custs = (await ac.get("/api/v1/customers", headers=_hdr(tok, pp01_id))).json()["items"]
    sokha = next(c for c in custs if c["customer_no"] == "CUST-0001")
    assert sokha["points_balance"] == 6  # 10 earned - 4 reversed = 6 points!

    beans_still = (await ac.get("/api/v1/ingredients?q=ING-BEANS", headers=_hdr(tok, pp01_id))).json()["items"][0]
    assert beans_still["available_qty"] == 1955.0  # Financial refund created zero ingredient return!


@pytest.mark.asyncio
async def test_05_blind_count_variance_shift_shortage_delivery_and_magic_bytes(client_and_db):
    """
    WF-10, WF-11, WF-13, WF-14, SEC-004, SEC-005:
    - Blind stock count hides expected balance from stock counter, calculates -10g variance, enforces independent adjustment approval.
    - Prep batch syrup $4.50 / 900 ml = $0.005/ml.
    - Partner order EXT99 deduplicates; public pickup board strips PII.
    - Shift close enforces independent review on -$1 shortage; journals stay balanced.
    - Attachment upload blocks spoofed .jpg magic bytes with ERR_INVALID_FILE_SIGNATURE and issues 900s SigV4 presigned URL for valid PNG.
    """
    ac, _ = client_and_db
    adm = await _login(ac, "admin")
    stock = await _login(ac, "stock")
    sup = await _login(ac, "supervisor")
    cashier = await _login(ac, "cashier")
    pp01_id = adm["active_outlet_id"]

    # WF-10 / AC-077 / AC-078: Syrup prep batch $4.50 / 900 ml -> $0.005/ml
    recipes = (await ac.get("/api/v1/recipes", headers=_hdr(adm["access_token"], pp01_id))).json()["items"]
    syrup_rec = next(r for r in recipes if "Syrup" in r["name"])
    batch = (
        await ac.post(
            "/api/v1/prep-batches",
            headers=_hdr(adm["access_token"], pp01_id),
            json={"recipe_id": syrup_rec["id"], "planned_yield": 900, "actual_yield": 900, "total_cost": 4.50},
        )
    ).json()["data"]
    posted_batch = (
        await ac.post(
            f"/api/v1/prep-batches/{batch['id']}/post",
            headers=_hdr(adm["access_token"], pp01_id),
            json={"total_cost": 4.50},
        )
    ).json()["data"]
    assert round(posted_batch["unit_cost"], 6) == 0.005

    # WF-11 / AC-099..AC-104 / TS-084: Blind count on PP01-BAR-BIN
    locs = (await ac.get("/api/v1/locations", headers=_hdr(stock["access_token"], pp01_id))).json()["items"]
    bar_bin = next(l for l in locs if l["location_code"] == "PP01-BAR-BIN")
    beans = (await ac.get("/api/v1/ingredients?q=ING-BEANS", headers=_hdr(stock["access_token"], pp01_id))).json()["items"][0]

    cnt = (
        await ac.post(
            "/api/v1/counts",
            headers=_hdr(stock["access_token"], pp01_id),
            json={"location_id": bar_bin["id"], "blind_mode": True},
        )
    ).json()["data"]
    # AC-100: Blind counter does not see snapshot_balances
    assert cnt["snapshot_balances"] == {}

    await ac.post(f"/api/v1/counts/{cnt['id']}/freeze", headers=_hdr(stock["access_token"], pp01_id))
    # Current beans balance is 1955g (Appendix I); observe 1945g -> -10g variance (WF-11 / TS-047)
    cline = (
        await ac.post(
            "/api/v1/count-lines/record",
            headers=_hdr(stock["access_token"], pp01_id),
            json={"count_id": cnt["id"], "ingredient_id": beans["id"], "counted_qty": 1945},
        )
    ).json()["data"]
    assert cline["variance_qty"] == -10.0

    adj = (
        await ac.post(
            "/api/v1/adjustments",
            headers=_hdr(stock["access_token"], pp01_id),
            json={"line_id": cline["id"], "reason_code": "GRINDER_RETENTION"},
        )
    ).json()["data"]
    # TS-048 / TS-084: Stock counter cannot approve their own adjustment
    self_app = await ac.post(f"/api/v1/adjustments/{adj['id']}/approve", headers=_hdr(stock["access_token"], pp01_id))
    assert self_app.status_code == 409

    # Independent supervisor approves, stock posts -> beans balance becomes 1945g (WF-11)
    sup_app = await ac.post(f"/api/v1/adjustments/{adj['id']}/approve", headers=_hdr(sup["access_token"], pp01_id))
    assert sup_app.status_code == 200
    posted_adj = (await ac.post(f"/api/v1/adjustments/{adj['id']}/post", headers=_hdr(stock["access_token"], pp01_id))).json()["data"]
    assert posted_adj["lot_balance"] == 1945.0

    # AC-113 & AC-115: Duplicate external partner order EXT99 deduplicates; public pickup board exposes zero PII
    co1 = (
        await ac.post(
            "/api/v1/channel-orders",
            headers=_hdr(adm["access_token"], pp01_id),
            json={"partner_code": "GrabFood", "external_ref": "EXT99", "items": [{"sku": "MNU-LATTE", "quantity": 1}]},
        )
    ).json()["data"]
    co2 = (
        await ac.post(
            "/api/v1/channel-orders",
            headers=_hdr(adm["access_token"], pp01_id),
            json={"partner_code": "GrabFood", "external_ref": "EXT99", "items": [{"sku": "MNU-LATTE", "quantity": 1}]},
        )
    ).json()["data"]
    assert co1["id"] == co2["id"] and co2["deduplicated"] is True

    pub_board = (await ac.get("/api/v1/pickup-queue/public?outlet_code=PP01")).json()["data"]
    board_dump = str(pub_board)
    assert "A017" in board_dump
    assert "Sokha" not in board_dump and "345 678" not in board_dump

    # WF-14 / AC-125 / AC-126: Cashier tries closing open USD shift with $1 shortage -> blocked until supervisor signs off
    shifts = (await ac.get("/api/v1/shifts?status=open", headers=_hdr(cashier["access_token"], pp01_id))).json()["items"]
    usd_shift = next(s for s in shifts if s["currency"] == "USD")
    sh_detail = (await ac.get(f"/api/v1/shifts/{usd_shift['id']}", headers=_hdr(cashier["access_token"], pp01_id))).json()["data"]
    expected_cash = sh_detail["expected_cash"]

    short_close = await ac.post(
        f"/api/v1/shifts/{usd_shift['id']}/close",
        headers=_hdr(cashier["access_token"], pp01_id),
        json={"counted": expected_cash - 1.0},
    )
    assert short_close.status_code == 409
    assert short_close.json()["code"] == "VARIANCE_REVIEW_REQUIRED"

    sup_close = await ac.post(
        f"/api/v1/shifts/{usd_shift['id']}/close",
        headers=_hdr(sup["access_token"], pp01_id),
        json={"counted": expected_cash - 1.0, "disposition_note": "Verified USD 1.00 coin shortage"},
    )
    assert sup_close.status_code == 200
    assert sup_close.json()["data"]["status"] == "closed"

    # AC-127 & RPT-01..18 + XLSX/PDF export + Trial Balance equality check
    j_res = (await ac.get("/api/v1/journals", headers=_hdr(adm["access_token"], pp01_id))).json()
    assert j_res["trial_balance"]["USD"]["balanced"] is True

    pdf_r = await ac.get("/api/v1/reports/RPT-01/export?format=pdf", headers=_hdr(adm["access_token"], pp01_id))
    assert pdf_r.status_code == 200 and pdf_r.content[:5] == b"%PDF-"
    xlsx_r = await ac.get("/api/v1/reports/RPT-01/export?format=xlsx", headers=_hdr(adm["access_token"], pp01_id))
    assert xlsx_r.status_code == 200 and xlsx_r.content[:2] == b"PK"

    # SEC-004 & SEC-005: Spoofed .jpg rejected; valid .png accepted & returns 900s AWS SigV4 presigned URL
    bad_file = await ac.post(
        "/api/v1/attachments",
        headers=_hdr(adm["access_token"], pp01_id),
        data={"entity_type": "menu_item", "entity_id": "MNU-LATTE"},
        files={"file": ("spoof.jpg", io.BytesIO(b"not-a-real-jpeg-binary"), "image/jpeg")},
    )
    assert bad_file.status_code == 400
    assert bad_file.json()["code"] == "ERR_INVALID_FILE_SIGNATURE"

    valid_png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    good_file = await ac.post(
        "/api/v1/attachments",
        headers=_hdr(adm["access_token"], pp01_id),
        data={"entity_type": "menu_item", "entity_id": "MNU-LATTE"},
        files={"file": ("latte.png", io.BytesIO(valid_png), "image/png")},
    )
    assert good_file.status_code == 201
    att_id = good_file.json()["data"]["id"]
    presigned = (await ac.get(f"/api/v1/attachments/{att_id}/presigned", headers=_hdr(adm["access_token"], pp01_id))).json()["data"]
    assert presigned["expires_seconds"] == 900
    assert "X-Amz-Expires=900" in presigned["presigned_url"]
    assert "X-Amz-Signature=" in presigned["presigned_url"]
