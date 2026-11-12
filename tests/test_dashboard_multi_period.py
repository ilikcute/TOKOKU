from app.routers.dashboard_router import get_dashboard_summary, get_expiring_batches_report
from app.models import User

import app.database as database


def test_dashboard_multi_period_and_profit():
    with database.SessionLocal() as db_session:
        admin_user = db_session.query(User).filter(User.username == "admin").first()
        assert admin_user is not None

        # 1. Test period = today
        res_today = get_dashboard_summary(store_id=1, period="today", current_user=admin_user, db=db_session)
        assert res_today["period"] == "today"
        assert res_today["period_label"] == "Hari Ini"
        assert "net_profit" in res_today
        assert "total_cogs" in res_today
        assert "sales_growth_pct" in res_today
        assert "expiring_soon_count" in res_today

        # 2. Test period = week
        res_week = get_dashboard_summary(store_id=1, period="week", current_user=admin_user, db=db_session)
        assert res_week["period"] == "week"
        assert res_week["period_label"] == "7 Hari Terakhir"
        assert "net_profit" in res_week

        # 3. Test period = month
        res_month = get_dashboard_summary(store_id=1, period="month", current_user=admin_user, db=db_session)
        assert res_month["period"] == "month"
        assert res_month["period_label"] == "Bulan Ini"
        assert "net_profit" in res_month

        # 4. Test expiring batches report
        res_exp = get_expiring_batches_report(store_id=1, days_threshold=30, current_user=admin_user, db=db_session)
        assert "summary" in res_exp
        assert "items" in res_exp
        assert "total_expiring_batches" in res_exp["summary"]
