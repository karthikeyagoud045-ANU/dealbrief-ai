"""Screen views for DealBrief AI Streamlit application."""
import uuid
from typing import Any
import streamlit as st
import bleach

from services.deals import get_pending_commitments
from services.workflow import (
    analyze_meeting,
    approve_and_save_meeting,
    create_deal,
    get_deal,
    list_deals,
    list_meetings,
    prepare_brief,
)
from ui.components import (
    render_commitments_table,
    render_deal_context_banner,
    render_editable_extraction,
    render_fact_card,
)
from ui.helpers import (
    SAMPLE_DEMO_TRANSCRIPT,
    STAGE_OPTIONS,
    build_followup_draft,
    extract_open_commitments,
    extract_unresolved_questions,
    format_short_date,
    get_deal_summary_metrics,
    sanitize_error_message,
    validate_deal_input,
    validate_transcript_input,
)


ALLOWED_TAGS = ['b', 'i', 'u', 'em', 'strong', 'p', 'br', 'span', 'div', 'code', 'pre']
ALLOWED_ATTRIBUTES = {'span': ['class'], 'div': ['class', 'style'], 'code': ['class']}


def sanitize_html(text: str) -> str:
    """Sanitize user-controlled HTML for safe rendering."""
    return bleach.clean(text, tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRIBUTES, strip=True)


def _clear_extraction_state() -> None:
    st.session_state.extraction_result = None
    st.session_state.extraction_deal_id = None
    st.session_state.meeting_id = None
    st.session_state.transcript = ""


def render_overview_view() -> None:
    """Screen 1: Home / Deal Overview."""
    st.title("DealBrief AI")
    st.markdown(
        "Sales meeting intelligence with **verified facts**, **human-in-the-loop approval**, "
        "and **evidence-grounded next-meeting briefings**."
    )

    col_title, col_actions = st.columns([3, 1])
    with col_title:
        st.subheader("Active Deals")
    with col_actions:
        if st.button("＋ Create Deal", type="primary", use_container_width=True, key="overview_create_btn"):
            st.session_state.show_create_deal = not st.session_state.get("show_create_deal", False)

    # Create Deal Form
    if st.session_state.get("show_create_deal"):
        with st.container(border=True):
            st.markdown("#### Create a New Deal")
            c1, c2, c3 = st.columns([2, 2, 1])
            with c1:
                new_name = st.text_input("Deal Name", placeholder="e.g., Acme Enterprise Renewal", key="ov_new_name")
            with c2:
                new_company = st.text_input("Company", placeholder="e.g., Acme Corp", key="ov_new_company")
            with c3:
                new_stage = st.selectbox(
                    "Stage",
                    options=STAGE_OPTIONS,
                    format_func=lambda s: s.replace("_", " ").title(),
                    key="ov_new_stage",
                )

            b1, b2, _ = st.columns([1, 1, 3])
            with b1:
                if st.button("Save Deal", type="primary", use_container_width=True, key="ov_save_deal"):
                    valid, err = validate_deal_input(new_name, new_company, new_stage)
                    if not valid:
                        st.error(err)
                    else:
                        try:
                            created = create_deal(new_name.strip(), new_company.strip(), new_stage)
                            st.session_state.selected_deal_id = created["id"]
                            st.session_state.show_create_deal = False
                            st.session_state._pending_nav = "Meetings"
                            _clear_extraction_state()
                            st.success(f"Created deal '{created['name']}'.")
                            st.rerun()
                        except Exception as exc:
                            st.error(sanitize_error_message(str(exc)))
            with b2:
                if st.button("Cancel", use_container_width=True, key="ov_cancel_deal"):
                    st.session_state.show_create_deal = False
                    st.rerun()

    # Load deals
    try:
        deals = list_deals()
    except Exception as exc:
        st.error(sanitize_error_message(str(exc)))
        return

    if not deals:
        st.info(
            "No deals created yet. Click **＋ Create Deal** above to add your first deal, "
            "or load sample demo deals to explore the 90-second workflow."
        )
        if st.button("Load Sample Demo Deals", key="load_demo_deals_btn"):
            try:
                d1 = create_deal("Acme Support Modernization", "Acme Corporation", "discovery")
                create_deal("Globex Q1 Platform Expansion", "Globex Corporation", "proposal")
                st.session_state.selected_deal_id = d1["id"]
                st.success("Loaded 2 sample demo deals.")
                st.rerun()
            except Exception as exc:
                st.error(sanitize_error_message(str(exc)))
        return

    # Render deal cards
    for deal in deals:
        deal_id = deal["id"]
        meetings = list_meetings(deal_id)
        pending = get_pending_commitments(deal_id)
        metrics = get_deal_summary_metrics(deal, meetings, pending)

        with st.container(border=True):
            c1, c2, c3, c4, c5 = st.columns([3, 1.5, 1.5, 1.5, 1.5])
            with c1:
                st.markdown(f"**{metrics['name']}**")
                st.caption(f"Company: {metrics['company']}")
            with c2:
                st.caption("Stage")
                st.markdown(f"**{metrics['stage']}**")
            with c3:
                st.caption("Last Meeting")
                st.markdown(f"**{metrics['last_meeting_date']}**")
            with c4:
                st.caption("Open Commitments")
                st.markdown(f"**{metrics['open_commitments_count']}**")
            with c5:
                if st.button("Open Workspace", key=f"open_deal_{deal_id}", use_container_width=True):
                    if st.session_state.get("selected_deal_id") != deal_id:
                        _clear_extraction_state()
                    st.session_state.selected_deal_id = deal_id
                    st.session_state._pending_nav = "Meetings"
                    st.rerun()


def render_meetings_view(deal_id: str) -> None:
    """Screen 2 & 3: Deal Workspace, Meeting Capture, and Extraction Review."""
    try:
        deal = get_deal(deal_id)
    except Exception as exc:
        st.error(sanitize_error_message(str(exc)))
        return

    meetings = list_meetings(deal_id)
    pending = get_pending_commitments(deal_id)
    metrics = get_deal_summary_metrics(deal, meetings, pending)

    # Top context banner + clear deal action
    col_banner, col_clear = st.columns([5, 1])
    with col_banner:
        render_deal_context_banner(deal, metrics)
    with col_clear:
        st.write("")
        if st.button("Clear Deal", use_container_width=True, key="clear_selected_deal"):
            st.session_state.selected_deal_id = None
            st.session_state._pending_nav = "Overview"
            _clear_extraction_state()
            st.rerun()

    # Last save feedback banner (persists across rerun)
    if st.session_state.get("last_save_feedback"):
        fb = st.session_state.pop("last_save_feedback")
        if fb["type"] == "success":
            st.success(fb["message"])
        elif fb["type"] == "warning":
            st.warning(fb["message"])

    # Open Commitments & Next Steps
    open_commitments = extract_open_commitments(meetings, pending)
    st.markdown("### Open Commitments & Next Steps")
    render_commitments_table(
        open_commitments,
        empty_message="No open commitments yet. Approved commitments from meetings will appear here.",
    )

    # Meeting History / Timeline
    st.markdown("### Meeting History")
    if not meetings:
        st.info("No meetings recorded for this deal yet. Paste meeting notes below to extract facts.")
    else:
        for idx, meeting in enumerate(meetings):
            extraction = meeting.get("approved_extraction") or {}
            m_date = format_short_date(meeting.get("created_at"))
            mem_status = meeting.get("memory_status", "pending")
            badge = {
                "synced": "🟢 Memory Synced",
                "pending": "🟡 Pending Memory Sync",
                "failed": "🔴 Memory Sync Failed (Saved in DB)",
            }.get(mem_status, "⚪ Unknown")

            summary_preview = (extraction.get("summary") or "No summary")[:110]
            with st.expander(f"Meeting {len(meetings) - idx} · {m_date} · {badge} — {summary_preview}", expanded=(idx == 0)):
                st.markdown(f"**Summary:** {extraction.get('summary', 'No summary')}")
                participants = extraction.get("participants") or []
                if participants:
                    p_str = ", ".join(
                        f"{p.get('name', 'Unknown')} ({p.get('role') or 'Participant'})"
                        for p in participants
                    )
                    st.markdown(f"**Stakeholders:** {p_str}")

                if mem_status == "failed":
                    st.warning(
                        "This meeting is safely saved in the local database, but Hindsight memory sync failed. "
                        "Check your Hindsight configuration and retry syncing later."
                    )

                # Show key facts concisely
                for cat_key, cat_label in [
                    ("customer_needs", "Needs"),
                    ("pain_points", "Pain Points"),
                    ("requirements", "Requirements"),
                    ("objections", "Objections"),
                    ("competitors", "Competitors"),
                    ("pricing_discussion", "Budget & Pricing"),
                    ("decisions", "Decisions"),
                ]:
                    items = extraction.get(cat_key) or []
                    if items:
                        st.markdown(f"**{cat_label}**")
                        for item in items:
                            render_fact_card(item)

    st.markdown("---")

    # Add Meeting Notes / Transcript Form
    st.markdown("### Add Meeting Notes / Transcript")
    col_hint, col_sample = st.columns([4, 1])
    with col_hint:
        st.caption("Paste raw call notes or a transcript. Facts are extracted for your review before anything is saved or retained.")
    with col_sample:
        if st.button("Load Sample Notes", use_container_width=True, key="load_sample_transcript_btn"):
            st.session_state.transcript_draft_input = SAMPLE_DEMO_TRANSCRIPT
            st.rerun()

    transcript = st.text_area(
        "Meeting Transcript or Notes",
        height=180,
        key="transcript_draft_input",
        placeholder="Paste meeting transcript or call notes here...",
    )

    if st.button("Extract Facts", type="primary", key="extract_facts_btn"):
        valid, err = validate_transcript_input(transcript)
        if not valid:
            st.warning(err)
        else:
            with st.spinner("Analyzing meeting transcript with AI..."):
                res = analyze_meeting(deal_id, transcript)
            if res.get("status") == "success" and res.get("extraction"):
                st.session_state.extraction_result = res
                st.session_state.extraction_deal_id = deal_id
                st.session_state.transcript = transcript
                st.session_state.meeting_id = str(uuid.uuid4())
                st.rerun()
            else:
                st.error(sanitize_error_message(res.get("error")))

    # Extraction Review Panel (only shown if extraction belongs to current deal)
    if (
        st.session_state.get("extraction_result")
        and st.session_state.get("extraction_deal_id") == deal_id
    ):
        st.markdown("---")
        st.markdown("## Review & Approve Extracted Facts")
        st.info(
            "Verify and edit any field below. **Hindsight Retain is NOT triggered until you click Approve & Save.**"
        )

        extraction = st.session_state.extraction_result["extraction"]
        edited_extraction = render_editable_extraction(extraction, key_prefix=f"rev_{st.session_state.meeting_id}")

        st.markdown("")
        col_approve, col_discard, _ = st.columns([2, 1, 2])
        with col_approve:
            if st.button("Approve & Save to Memory", type="primary", use_container_width=True, key="approve_save_btn"):
                payload = dict(edited_extraction)
                payload["_original_transcript"] = st.session_state.get("transcript", "")

                with st.spinner("Saving approved meeting and syncing to Hindsight memory..."):
                    save_res = approve_and_save_meeting(
                        deal_id,
                        st.session_state.meeting_id,
                        payload,
                    )

                status = save_res.get("status")
                if status == "success":
                    st.session_state.last_save_feedback = {
                        "type": "success",
                        "message": "Meeting approved, saved to database, and retained in Hindsight memory.",
                    }
                    _clear_extraction_state()
                    st.rerun()
                elif status == "partial_success":
                    msg = save_res.get(
                        "memory_status_message",
                        "Meeting saved to database, but Hindsight memory sync failed. You can retry later.",
                    )
                    st.session_state.last_save_feedback = {
                        "type": "warning",
                        "message": f"Saved locally with recoverable memory warning: {msg}",
                    }
                    _clear_extraction_state()
                    st.rerun()
                else:
                    st.error(sanitize_error_message(save_res.get("error")))

        with col_discard:
            if st.button("Discard Draft", use_container_width=True, key="discard_draft_btn"):
                _clear_extraction_state()
                st.rerun()


def render_brief_view(deal_id: str) -> None:
    """Screen 4: Next-Meeting Briefing & Historical Memory Evidence."""
    try:
        deal = get_deal(deal_id)
    except Exception as exc:
        st.error(sanitize_error_message(str(exc)))
        return

    meetings = list_meetings(deal_id)
    pending = get_pending_commitments(deal_id)
    metrics = get_deal_summary_metrics(deal, meetings, pending)

    render_deal_context_banner(deal, metrics)

    st.markdown("### Next-Meeting Briefing")
    col_q, col_btn = st.columns([3, 1.5])
    with col_q:
        focus_query = st.text_input(
            "Briefing focus (optional)",
            value="Prepare me for the next meeting",
            key="brief_query_input",
        )
    with col_btn:
        st.write("")
        st.write("")
        run_brief = st.button(
            "Prepare me for the next meeting",
            type="primary",
            use_container_width=True,
            key="prepare_brief_btn",
        )

    if run_brief:
        with st.spinner("Recalling historical memory from Hindsight and generating briefing..."):
            res = prepare_brief(deal_id, query=focus_query.strip() or "Prepare me for the next meeting")
        if res.get("status") == "success" and res.get("briefing"):
            st.session_state.briefing_result = res
            st.session_state.briefing_deal_id = deal_id
        else:
            st.error(sanitize_error_message(res.get("error")))

    brief_res = (
        st.session_state.get("briefing_result")
        if st.session_state.get("briefing_deal_id") == deal_id
        else None
    )

    if not brief_res:
        st.info(
            "Click **Prepare me for the next meeting** to recall deal history from Hindsight "
            "and generate an evidence-grounded briefing."
        )
        return

    briefing = brief_res.get("briefing") or {}
    evidence_list = brief_res.get("evidence") or []
    memory_found = brief_res.get("memory_found", False)

    # Honest memory state
    if memory_found:
        st.success(f"Recalled {len(evidence_list)} historical memory item(s) from Hindsight.")
    else:
        st.warning(
            brief_res.get("memory_note")
            or "No historical memory found in Hindsight for this deal. Briefing relies only on locally saved meetings."
        )

    # 1. Deal Snapshot & Previous Discussion (Historical Fact)
    st.markdown(
        sanitize_html('<span class="pill pill-fact">Historical Fact</span> &nbsp; <strong>Previous Discussion &amp; Deal Snapshot</strong>'),
        unsafe_allow_html=True,
    )
    summary = sanitize_html(briefing.get('summary', 'No summary available.'))
    st.markdown(f"<div class='db-card'>{summary}</div>", unsafe_allow_html=True)

    # 2. Priorities, Objections, Competitors
    c_left, c_right = st.columns(2)
    with c_left:
        st.markdown("#### Priorities & Key Points")
        key_points = briefing.get("key_points") or []
        if key_points:
            for kp in key_points:
                render_fact_card(kp)
        else:
            st.caption("No priorities recorded yet.")

        st.markdown("#### Competitor Context")
        competitors = briefing.get("competitors") or []
        if competitors:
            for comp in competitors:
                render_fact_card(comp)
        else:
            st.caption("No competitors mentioned.")

    with c_right:
        st.markdown("#### Objections to Prepare For")
        objections = briefing.get("objections") or []
        if objections:
            for obj in objections:
                render_fact_card(obj)
        else:
            st.caption("No objections recorded.")

        st.markdown("#### Unresolved Questions")
        unknowns = extract_unresolved_questions(meetings)
        if unknowns:
            for q in unknowns:
                st.markdown(f"- {q}")
        else:
            st.caption("No unresolved questions logged.")

    # 3. Open Promises / Commitments
    st.markdown("#### Open Promises & Commitments")
    brief_commitments = briefing.get("commitments") or extract_open_commitments(meetings, pending)
    render_commitments_table(brief_commitments, empty_message="No open promises recorded.")

    # 4. Suggested Agenda & Questions to Ask (AI Recommendations - clearly distinguished)
    st.markdown("---")
    st.markdown(
        sanitize_html('<span class="pill pill-ai">AI Recommendation</span> &nbsp; <strong>Suggested Agenda &amp; Questions to Ask</strong>'),
        unsafe_allow_html=True,
    )
    agenda_items = [
        "1. Confirm open commitments and review any deliverables shared since the last call.",
    ]
    if objections:
        agenda_items.append(f"2. Address key objection: {objections[0].get('text', '')}")
    if unknowns:
        agenda_items.append(f"3. Clarify unresolved question: {unknowns[0]}")
    agenda_items.append("4. Align on next-step timeline, decision criteria, and stakeholders.")

    for item in agenda_items:
        st.markdown(item)

    if briefing.get("memory_insight"):
        st.info(f"**AI Memory Insight:** {briefing['memory_insight']}")

    # 5. Supporting Historical Memory Evidence
    st.markdown("---")
    st.markdown("#### Supporting Historical Memory Evidence")
    if not evidence_list:
        st.info("No Hindsight memory evidence items were returned for this deal.")
    else:
        for ev in evidence_list:
            source = sanitize_html(ev.get("source", "hindsight"))
            m_id = sanitize_html(ev.get("meeting_id", "unknown"))
            ts = format_short_date(ev.get("timestamp"))
            fact_txt = sanitize_html(ev.get("fact") or ev.get("text") or "")
            quote = sanitize_html(ev.get("evidence") or "")
            st.markdown(
                f"""
                <div class="db-card">
                    <div style="font-size:0.8rem;color:#64748b;">
                        <strong>Source:</strong> <code>{source}</code> &nbsp;·&nbsp;
                        <strong>Meeting ID:</strong> <code>{m_id}</code> &nbsp;·&nbsp;
                        <strong>Date:</strong> {ts}
                    </div>
                    <div style="margin-top:0.35rem;color:#0f172a;">{fact_txt}</div>
                    {f'<div class="evidence-quote">"{quote}"</div>' if quote else ''}
                </div>
                """,
                unsafe_allow_html=True,
            )


def render_followup_view(deal_id: str) -> None:
    """Screen 5 (P1): Editable Follow-up Email Draft (never sent automatically)."""
    try:
        deal = get_deal(deal_id)
    except Exception as exc:
        st.error(sanitize_error_message(str(exc)))
        return

    meetings = list_meetings(deal_id)
    pending = get_pending_commitments(deal_id)
    metrics = get_deal_summary_metrics(deal, meetings, pending)

    render_deal_context_banner(deal, metrics)

    st.markdown("### Follow-up Email Draft")
    st.info("Draft only — DealBrief AI never sends emails automatically. Edit below and copy when ready.")

    latest_meeting = meetings[0] if meetings else None
    briefing = (
        (st.session_state.get("briefing_result") or {}).get("briefing")
        if st.session_state.get("briefing_deal_id") == deal_id
        else None
    )

    if not latest_meeting and not briefing:
        st.warning("No approved meetings or briefings exist for this deal yet. Approve a meeting first for a grounded draft.")

    col_tone, col_regen, _ = st.columns([2, 1.5, 3])
    with col_tone:
        tone = st.selectbox("Tone", options=["professional", "warm", "executive"], key="followup_tone")
    with col_regen:
        st.write("")
        st.write("")
        if st.button("Regenerate Draft", use_container_width=True, key="regen_followup_btn"):
            draft = build_followup_draft(deal, latest_meeting, briefing, tone=tone)
            st.session_state[f"fu_subj_{deal_id}"] = draft["subject"]
            st.session_state[f"fu_body_{deal_id}"] = draft["body"]
            st.rerun()

    if f"fu_subj_{deal_id}" not in st.session_state:
        draft = build_followup_draft(deal, latest_meeting, briefing, tone=tone)
        st.session_state[f"fu_subj_{deal_id}"] = draft["subject"]
        st.session_state[f"fu_body_{deal_id}"] = draft["body"]

    subject = st.text_input("Subject", key=f"fu_subj_{deal_id}")
    body = st.text_area("Email Body (editable)", height=260, key=f"fu_body_{deal_id}")

    st.markdown("#### Copyable Draft")
    st.code(f"Subject: {subject}\n\n{body}", language="text")
