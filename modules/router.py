"""Page router."""
import streamlit as st


def route_page(page: str):
    from modules.db import init_db
    init_db()

    if page == "Dashboard":
        from pages.dashboard import show_dashboard
        show_dashboard()
    elif page == "Transactions":
        from pages.transactions import show_transactions
        show_transactions()
    elif page == "Budget":
        from pages.budget import show_budget
        show_budget()
    elif page == "Savings Goals":
        from pages.savings_goals import show_savings_goals
        show_savings_goals()
    elif page == "Recurring":
        from pages.recurring import show_recurring
        show_recurring()
    elif page == "AI Insights":
        from pages.ai_insights import show_ai_insights
        show_ai_insights()
    elif page == "Reports":
        from pages.reports import show_reports
        show_reports()
    elif page == "Settings":
        from pages.settings import show_settings
        show_settings()
    else:
        from pages.dashboard import show_dashboard
        show_dashboard()

