"""The dashboard's sales figures over a period agree with the ledger, and keep cost from those who may not see it."""
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.models.bil_pay_fin import Journal
from app.models.iam_mnu_prc import Outlet
from app.services.demo_year import build_history

pytestmark = pytest.mark.asyncio


async def test_period_figures(api):
    async with api.sessions() as db:
        await build_history(db, days=70, scale=0.2)
        await db.commit()
        outlet = (await db.execute(select(Outlet.id).where(Outlet.code == "PP01"))).scalar_one()
        booked = dict(
            (
                await db.execute(
                    select(Journal.posting_date, func.sum(Journal.credit - Journal.debit))
                    .where(Journal.outlet_id == outlet, Journal.account_code == "400", Journal.currency == "USD")
                    .group_by(Journal.posting_date)
                )
            ).tuples().all()
        )
    by_day = {day.isoformat(): float(v) for day, v in booked.items()}
    for period, points in (("7d", 7), ("30d", 30), ("12m", 12)):
        view = await api.get(f"/dashboard?period={period}")
        series, totals = view["revenue_series"], view["period_totals"]
        assert len(series) == points
        assert Decimal(str(totals["revenue"])) == sum(Decimal(str(p["revenue"])) for p in series)
        first = series[0]["date"]
        assert totals["revenue"] == pytest.approx(sum(v for day, v in by_day.items() if day >= first), abs=0.05)
        # 70 days of history: an earlier week and month exist, an earlier year does not
        assert (totals["revenue_change_pct"] is None) == (period == "12m")
    today = await api.get("/dashboard?period=today")
    assert today["period_totals"]["revenue"] == today["kpis"]["net_sales_usd"]
    assert sum(Decimal(str(p["revenue"])) for p in today["revenue_series"]) == Decimal(str(today["period_totals"]["revenue"]))
    hours = [p["hour"] for p in today["revenue_series"]]
    assert hours and len(hours) == len(set(hours)) <= 24
    await api.call("GET", "/dashboard?period=9y", status=422)

    cashier = await api.get("/dashboard", "cashier")
    assert all(p["expenses"] is None for p in cashier["revenue_series"])
    assert (cashier["period_totals"] or {}).get("expenses") is None
