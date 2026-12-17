"""DealBrief AI — Streamlit application entry point."""
import streamlit as st

st.set_page_config(
    page_title="DealBrief AI — Sales Meeting Intelligence",
    page_icon="🧠",
    layout="wide",
    initial_sidebar_state="expanded",
)

from services.deals import init_database
from services.workflow import (
    create_deal as workflow_create_deal,
    get_hindsight_health,
    get_llm_health,
    list_deals as workflow_list_deals,
)
from ui.helpers import STAGE_OPTIONS, sanitize_error_message, validate_deal_input
from ui.styles import inject_custom_css
from ui.views import (
    render_brief_view,
    render_followup_view,
    render_meetings_view,
    render_overview_view,
)

# Initialize database once on startup
init_database()
inject_custom_css()

NAV_PAGES = ["Overview", "Meetings", "Prepare Brief", "Follow-up Draft"]


def init_session_state() -> None:
    """Initialize Streamlit session state keys safely."""
    defaults = {
        "selected_deal_id": None,
        "nav_page": "Overview",
        "show_create_deal": False,
        "extraction_result": None,
        "extraction_deal_id": None,
        "meeting_id": None,
        "transcript": "",
        "briefing_result": None,
        "briefing_deal_id": None,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


def render_sidebar() -> None:
    """Render sidebar with deal selector, quick create deal, navigation, and provider status."""
    with st.sidebar:
        st.title("🧠 DealBrief AI")
        st.caption("Evidence-grounded sales intelligence")
        st.markdown("---")

        # Apply any programmatic navigation requested before widget instantiation
        if st.session_state.get("_pending_nav"):
            st.session_state["nav_page"] = st.session_state.pop("_pending_nav")

        # Navigation
        st.radio(
            "Navigation",
            options=NAV_PAGES,
            key="nav_page",
        )

        st.markdown("---")

        # Deal Selector
        st.markdown("**Active Deal**")
        try:
            deals = workflow_list_deals()
        except Exception as exc:
            st.error(sanitize_error_message(str(exc)))
            deals = []

        if deals:
            deal_map = {d["id"]: f"{d['name']} ({d['company']})" for d in deals}
            deal_ids = list(deal_map.keys())
            current_id = st.session_state.get("selected_deal_id")
            idx = deal_ids.index(current_id) if current_id in deal_ids else 0

            selected_id = st.selectbox(
                "Select Deal",
                options=deal_ids,
                index=idx,
                format_func=lambda x: deal_map.get(x, x),
                label_visibility="collapsed",
                key="sidebar_deal_select",
            )
            if selected_id != st.session_state.get("selected_deal_id"):
                st.session_state.selected_deal_id = selected_id
                st.session_state.extraction_result = None
                st.session_state.extraction_deal_id = None
                st.rerun()
        else:
            st.session_state.selected_deal_id = None
            st.caption("No deals yet.")

        # Quick Create Deal in Sidebar
        with st.expander("＋ Create Deal", expanded=False):
            sb_name = st.text_input("Deal Name", key="sb_deal_name", placeholder="Acme Renewal")
            sb_company = st.text_input("Company", key="sb_deal_company", placeholder="Acme Corp")
            sb_stage = st.selectbox(
                "Stage",
                options=STAGE_OPTIONS,
                format_func=lambda s: s.replace("_", " ").title(),
                key="sb_deal_stage",
            )
            if st.button("Create", type="primary", use_container_width=True, key="sb_create_btn"):
                valid, err = validate_deal_input(sb_name, sb_company, sb_stage)
                if not valid:
                    st.error(err)
                else:
                    try:
                        created = workflow_create_deal(sb_name.strip(), sb_company.strip(), sb_stage)
                        st.session_state.selected_deal_id = created["id"]
                        st.session_state._pending_nav = "Meetings"
                        st.rerun()
                    except Exception as exc:
                        st.error(sanitize_error_message(str(exc)))

        st.markdown("---")

        # Provider Status (never expose keys or secrets)
        st.caption("Provider Status")
        llm_status = get_llm_health()
        hindsight_status = get_hindsight_health()

        if llm_status.get("api_key_set"):
            st.success(f"LLM: Ready (`{llm_status.get('model', 'configured')}`)")
        else:
            st.warning("LLM: API key not configured")

        if hindsight_status.get("configured"):
            if hindsight_status.get("available", True):
                st.success("Hindsight Memory: Connected")
            else:
                st.warning("Hindsight Memory: Unavailable")
        else:
            st.info("Hindsight Memory: Not configured")


def main() -> None:
    """Main application router."""
    init_session_state()
    render_sidebar()

    page = st.session_state.get("nav_page", "Overview")
    selected_deal_id = st.session_state.get("selected_deal_id")

    if page == "Overview":
        render_overview_view()
        return

    if not selected_deal_id:
        st.info("Select or create a deal from the sidebar or Overview to open this view.")
        render_overview_view()
        return

    if page == "Meetings":
        render_meetings_view(selected_deal_id)
    elif page == "Prepare Brief":
        render_brief_view(selected_deal_id)
    elif page == "Follow-up Draft":
        render_followup_view(selected_deal_id)


if __name__ == "__main__":
    main()
