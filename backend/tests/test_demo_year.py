"""The sample history keeps the same promises as live trading: money, stock, points and numbers tie out."""
from sqlalchemy import func, select
import pytest

from app.models.bil_pay_fin import CashEntry, Check, CheckLine, Closing, Journal, Shift, Tender
from app.models.flr_ord_kds import Order
from app.models.rec_inv_pur_cnt_crm_dlv_rpt import Customer, Lot, Movement, PointEvent
from app.services.demo_year import SampleHistoryError, build_history

pytestmark = pytest.mark.asyncio


async def test_sample_history_ties_out(api, monkeypatch):
    from app.services import report_service

    async with api.sessions() as db:
        before = {x for x in (await db.execute(select(Lot.id))).scalars()}
        written = await build_history(db, days=35, scale=0.3)
        await db.commit()
        assert written["orders"] > 300

        async def total(column, key):
            return dict((await db.execute(select(key, func.sum(column)).group_by(key))).tuples().all())

        debit, credit = await total(Journal.debit, Journal.event_ref), await total(Journal.credit, Journal.event_ref)
        assert all(abs(debit[k] - credit[k]) < 0.0001 for k in debit)
        moved = await total(Movement.signed_qty, Movement.lot_id)
        lots = [x for x in (await db.execute(select(Lot))).scalars() if x.id not in before]
        assert lots and all(x.current_qty >= 0 and abs(x.current_qty - moved[x.id]) < 0.0001 for x in lots)
        nets, paid = await total(CheckLine.net, CheckLine.check_id), await total(Tender.applied, Tender.check_id)
        for c in (await db.execute(select(Check).where(Check.status == "settled"))).scalars():
            assert abs(c.total - nets[c.id]) < 0.0001 and abs(c.total - paid[c.id]) < 0.0001
        cash = await total(CashEntry.signed_amount, CashEntry.shift_id)
        for closing, opening in (await db.execute(select(Closing, Shift.float_amount).join(Shift, Shift.id == Closing.shift_id))).all():
            assert abs(closing.expected - opening - cash.get(closing.shift_id, 0)) < 0.0001
        points = await total(PointEvent.points, PointEvent.customer_id)
        assert all(c.points_balance == points.get(c.id, 0) for c in (await db.execute(select(Customer))).scalars())
        numbers = (await db.execute(select(Order.doc_no))).scalars().all()
        assert len(numbers) == len(set(numbers))
        with pytest.raises(SampleHistoryError):
            await build_history(db, days=5)

    # New documents continue after the history, and long id lists are read in parts.
    order = await api.open_order()
    assert order["doc_no"] not in numbers
    monkeypatch.setattr(report_service, "IDS_PER_QUERY", 50)
    for n in range(1, 19):
        await api.post("/report-runs/run", body={"report_code": f"RPT-{n:02d}", "date_from": "2020-01-01", "date_to": "2030-01-01"})
