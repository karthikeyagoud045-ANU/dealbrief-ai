"""DealBrief AI - Streamlit application entry point - owned by Karthikeya"""
import streamlit as st
import os
from datetime import datetime

# Initialize database on first run
from services.deals import init_database, create_deal as service_create_deal
from services.workflow import (
    analyze_meeting,
    approve_and_save_meeting,
    prepare_brief,
    list_deals as service_list_deals,
    get_deal as service_get_deal,
    get_hindsight_health,
    get_llm_health
)

# Initialize database
init_database()

# Page title
st.set_page_config(
    page_title="DealBrief AI - Meeting Intelligence",
    page_icon="🧠",
    layout="wide"
)

# Session state helpers
def init_session_state():
    if "selected_deal_id" not in st.session_state:
        st.session_state.selected_deal_id = None
    if "extraction_result" not in st.session_state:
        st.session_state.extraction_result = None
    if "approved_extraction" not in st.session_state:
        st.session_state.approved_extraction = None
    if "meeting_id" not in st.session_state:
        st.session_state.meeting_id = None
    if "transcript" not in st.session_state:
        st.session_state.transcript = ""


def sidebar_health_panel():
    """Display provider health/status panel"""
    with st.sidebar:
        st.header("Configuration Status")

        col1, col2 = st.columns(2)
        with col1:
            st.subheader("LLM")
            llm_status = get_llm_health()
            if llm_status.get("api_key_set"):
                st.success(f"Model: `{llm_status.get('model', 'default')[:30]}...`")
            else:
                st.warning("API key not set")

        with col2:
            st.subheader("Memory")
            hindsight_status = get_hindsight_health()
            if hindsight_status.get("configured"):
                st.success("Configured")
            else:
                st.info("Not configured")


def dashboard():
    """Main dashboard - list deals and recent activity"""
    st.title("DealBrief AI")
    st.markdown("Sales meeting intelligence with verified facts and evidence-backed briefings")

    # Health panel in sidebar
    sidebar_health_panel()

    # Deal selection/create
    col1, col2 = st.columns([3, 1])

    with col1:
        deals = service_list_deals()
        deal_names = {d["id"]: f"{d['name']} ({d['company']})" for d in deals}

        if deals:
            selected = st.selectbox("Select Deal", options=list(deal_names.keys()), format_func=lambda x: deal_names.get(x, x))
            st.session_state.selected_deal_id = selected
        else:
            st.session_state.selected_deal_id = None
            st.info("No deals created yet")

    with col2:
        if st.button("Create New Deal", use_container_width=True):
            st.session_state.show_create_deal = True

    # Create deal form
    if st.session_state.get("show_create_deal"):
        with st.expander("Create New Deal", expanded=True):
            col1, col2 = st.columns(2)
            with col1:
                name = st.text_input("Deal Name", key="new_deal_name")
            with col2:
                company = st.text_input("Company", key="new_deal_company")

            if st.button("Create Deal", type="primary"):
                if name and company:
                    new_deal = service_create_deal(name, company)
                    st.session_state.selected_deal_id = new_deal["id"]
                    st.session_state.show_create_deal = False
                    st.rerun()
                else:
                    st.error("Name and company are required")

    # Show deal detail if selected
    if st.session_state.selected_deal_id:
        show_deal_detail(st.session_state.selected_deal_id)


def show_deal_detail(deal_id: str):
    """Show deal detail and meeting timeline"""
    deal = service_get_deal(deal_id)

    st.markdown("---")
    st.subheader(f"Deal: {deal['name']}")

    col1, col2, col3 = st.columns(3)
    col1.metric("Company", deal["company"])
    col2.metric("Stage", deal.get("stage", "prospect").title())
    col3.metric("Created", deal["created_at"][:10])

    # Meeting timeline
    from services.workflow import list_meetings
    meetings = list_meetings(deal_id)

    if meetings:
        st.markdown("### Meeting History")
        for i, meeting in enumerate(meetings):
            extraction = meeting.get("approved_extraction", {})
            st.write(f"**Meeting {i+1}**: {extraction.get('summary', 'No summary')[:80]}...")
    else:
        st.info("No meetings recorded for this deal yet")

    # Meeting capture section
    st.markdown("---")
    st.markdown("### 🧾 Capture Meeting Notes")

    transcript = st.text_area(
        "Paste meeting transcript/notes",
        height=200,
        key="transcript_input",
        placeholder="Meeting transcript or notes..."
    )

    col1, col2 = st.columns([1, 2])
    with col1:
        if st.button("Extract Facts", type="primary", use_container_width=True):
            if transcript and transcript.strip():
                with st.spinner("Extracting facts from meeting..."):
                    result = analyze_meeting(deal_id, transcript)
                    if result["status"] == "success":
                        st.session_state.extraction_result = result
                        st.session_state.approved_extraction = None
                        st.session_state.transcript = transcript
                        st.session_state.meeting_id = generate_meeting_id()
                        st.rerun()
                    else:
                        st.error(result.get("error", "Extraction failed"))
            else:
                st.warning("Please enter meeting notes")

    # Show extraction for review if we have one
    if st.session_state.get("extraction_result"):
        show_extraction_review()


def generate_meeting_id():
    """Generate a stable meeting ID"""
    import uuid
    return str(uuid.uuid4())


def show_extraction_review():
    """Show extraction result for user review and approval"""
    st.markdown("---")
    st.markdown("## ✅ Review Extracted Facts")

    result = st.session_state.extraction_result
    extraction = result["extraction"]

    # Summary
    st.markdown("### Summary")
    st.write(extraction.get("summary", ""))

    # Tabs for different fact types
    tab1, tab2, tab3, tab4 = st.tabs(["Needs", "Pain Points", "Objections", "Decisions"])

    with tab1:
        for fact in extraction.get("customer_needs", []):
            _show_fact(fact, "Customer Need")

    with tab2:
        for fact in extraction.get("pain_points", []):
            _show_fact(fact, "Pain Point")

    with tab3:
        for fact in extraction.get("objections", []):
            _show_fact(fact, "Objection")

    with tab4:
        for fact in extraction.get("decisions", []):
            _show_fact(fact, "Decision")

    # More tabs
    tab5, tab6 = st.tabs(["Commitments", "Competitors"])

    with tab5:
        for com in extraction.get("commitments", []):
            st.markdown(f"**Commitment:** {com.get('action', 'Unknown')}")
            st.markdown(f"- **Owner:** {com.get('owner')}")
            st.markdown(f"- **Status:** {com.get('status')}")
            if com.get('due_date'):
                st.markdown(f"- **Due:** {com.get('due_date')}")
            st.markdown(f"- **Evidence:** {com.get('evidence', '')[:200]}...")
            st.markdown("---")

    with tab6:
        for fact in extraction.get("competitors", []):
            _show_fact(fact, "Competitor")

    # Approval section
    st.markdown("---")
    st.markdown("## Approve Meeting")

    approved = st.text_area(
        "Review and approve (modify if needed, press Save to persist)",
        value=json.dumps(extraction, indent=2),
        height=300,
        key="approved_extraction_input"
    )

    col1, col2, col3 = st.columns(3)
    with col1:
        if st.button("Save & Retain", type="primary"):
            try:
                approved_data = json.loads(approved)
                result = approve_and_save_meeting(
                    st.session_state.selected_deal_id,
                    st.session_state.meeting_id,
                    approved_data
                )
                if result["status"] in ["success", "partial_success"]:
                    st.success("Meeting saved successfully!")
                    if result.get("memory_status") == "synced":
                        st.success("Memory retained in Hindsight")
                    elif result.get("memory_status") == "failed":
                        st.warning(result.get("memory_status_message", "Memory sync failed"))
                    st.session_state.extraction_result = None
                    st.session_state.approved_extraction = None
                    st.rerun()
                else:
                    st.error(result.get("error", "Failed to save"))
            except json.JSONDecodeError:
                st.error("Please provide valid JSON for approved extraction")

    with col2:
        if st.button("Cancel", use_container_width=True):
            st.session_state.extraction_result = None
            st.session_state.approved_extraction = None
            st.rerun()

    with col3:
        if st.button("Prepare Briefing", use_container_width=True):
            if st.session_state.approved_extraction:
                result = prepare_brief(st.session_state.selected_deal_id)
                if result["status"] == "success":
                    st.session_state.briefing_result = result
                    st.session_state.show_briefing = True
                    st.rerun()


def _show_fact(fact: dict, label: str):
    """Display a fact with evidence"""
    st.markdown(f"**{label}:** {fact.get('text', '')}")
    status_color = {"confirmed": "green", "inferred": "orange", "unknown": "gray"}.get(fact.get("status"), "gray")
    st.markdown(f"*Status:* <span style='color:{status_color}'>{fact.get('status', 'unknown')}</span>", unsafe_allow_html=True)
    if fact.get("evidence"):
        st.markdown(f"*Evidence:* _{fact['evidence'][:150]}_")
    if fact.get("confidence"):
        st.markdown(f"*Confidence:* {fact['confidence']:.0%}")
    st.markdown("---")


import json


# Main app entry point
if __name__ == "__main__":
    st.set_page_config(page_title="DealBrief AI", layout="wide")
    init_session_state()
    dashboard()