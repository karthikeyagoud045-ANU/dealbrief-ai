"""Reusable Streamlit UI components for DealBrief AI."""
from typing import Any, Optional
import streamlit as st
import bleach

from ui.helpers import (
    COMMITMENT_OWNER_OPTIONS,
    COMMITMENT_STATUS_OPTIONS,
    FACT_CATEGORIES,
    FACT_STATUS_DISPLAY,
    FACT_STATUS_OPTIONS,
    format_short_date,
    normalize_fact_status,
)
from ui.styles import render_status_pill


ALLOWED_TAGS = ['b', 'i', 'u', 'em', 'strong', 'p', 'br', 'span', 'div', 'code', 'pre']
ALLOWED_ATTRIBUTES = {'span': ['class'], 'div': ['class', 'style'], 'code': ['class']}


def sanitize_html(text: str) -> str:
    """Sanitize user-controlled HTML for safe rendering."""
    return bleach.clean(text, tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRIBUTES, strip=True)


def render_deal_context_banner(deal: dict[str, Any], metrics: dict[str, Any]) -> None:
    """Render a clear selected-deal context banner at the top of workspace views."""
    stage = sanitize_html((deal.get("stage") or "prospect").replace("_", " ").title())
    name = sanitize_html(deal.get('name', 'Untitled Deal'))
    company = sanitize_html(deal.get('company', 'Unknown'))
    last_meeting = sanitize_html(metrics.get('last_meeting_date', 'No meetings yet'))
    st.markdown(
        f"""
        <div class="deal-banner">
            <h2>{name}</h2>
            <p>
                <strong>Company:</strong> {company} &nbsp;·&nbsp;
                <strong>Stage:</strong> {stage} &nbsp;·&nbsp;
                <strong>Meetings:</strong> {metrics.get('meeting_count', 0)} &nbsp;·&nbsp;
                <strong>Open Commitments:</strong> {metrics.get('open_commitments_count', 0)} &nbsp;·&nbsp;
                <strong>Last Meeting:</strong> {last_meeting}
            </p>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_fact_card(fact: dict[str, Any], label: Optional[str] = None) -> None:
    """Display a single fact with status badge, text, evidence, and confidence."""
    status = normalize_fact_status(fact.get("status"))
    pill_html = render_status_pill(status)
    text = sanitize_html(fact.get("text", "").strip())
    evidence = sanitize_html((fact.get("evidence") or "").strip())
    confidence = fact.get("confidence")

    header_prefix = f"<strong>{sanitize_html(label)}:</strong> " if label else ""
    conf_html = (
        f" <span style='color:#64748b;font-size:0.8rem;'>({confidence:.0%} confidence)</span>"
        if isinstance(confidence, (int, float))
        else ""
    )
    evidence_html = (
        f'<div class="evidence-quote">Evidence: "{evidence}"</div>' if evidence else ""
    )

    st.markdown(
        f"""
        <div class="db-card">
            <div>{pill_html}{conf_html}</div>
            <div style="margin-top:0.4rem;color:#0f172a;">{header_prefix}{text}</div>
            {evidence_html}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_commitments_table(commitments: list[dict[str, Any]], empty_message: str = "No open commitments recorded yet.") -> None:
    """Render a readable table/cards for commitments."""
    if not commitments:
        st.info(empty_message)
        return

    rows = []
    for com in commitments:
        rows.append(
            {
                "Action": com.get("action", ""),
                "Owner": (com.get("owner") or "unknown").title(),
                "Due Date": com.get("due_date") or "TBD",
                "Status": (com.get("status") or "unknown").title(),
                "Evidence": (com.get("evidence") or "")[:120],
            }
        )
    st.dataframe(rows, use_container_width=True, hide_index=True)


def render_editable_extraction(extraction: dict[str, Any], key_prefix: str = "rev") -> dict[str, Any]:
    """
    Render structured, editable extraction fields for human review.
    Returns an updated extraction dict reflecting user edits.
    Does NOT trigger any persistence or memory retention.
    """
    edited: dict[str, Any] = {}

    # 1. Summary
    st.markdown("#### Meeting Summary")
    edited["summary"] = st.text_area(
        "Summary",
        value=extraction.get("summary", ""),
        height=90,
        key=f"{key_prefix}_summary",
        label_visibility="collapsed",
    )

    # 2. Stakeholders / Participants
    participants = extraction.get("participants") or []
    with st.expander(f"Stakeholders ({len(participants)})", expanded=bool(participants)):
        edited_participants = []
        for idx, person in enumerate(participants):
            c1, c2, c3, c4 = st.columns([3, 3, 2, 1])
            with c1:
                p_name = st.text_input(
                    "Name",
                    value=person.get("name", ""),
                    key=f"{key_prefix}_p_name_{idx}",
                )
            with c2:
                p_role = st.text_input(
                    "Role",
                    value=person.get("role") or "",
                    key=f"{key_prefix}_p_role_{idx}",
                )
            with c3:
                p_comp = st.text_input(
                    "Company",
                    value=person.get("company") or "",
                    key=f"{key_prefix}_p_comp_{idx}",
                )
            with c4:
                keep = st.checkbox("Keep", value=True, key=f"{key_prefix}_p_keep_{idx}")
            if keep and p_name.strip():
                edited_participants.append(
                    {
                        "name": p_name.strip(),
                        "role": p_role.strip() or None,
                        "company": p_comp.strip() or None,
                    }
                )
        if not participants:
            st.caption("No stakeholders extracted.")
        edited["participants"] = edited_participants

    # 3. Structured Fact Categories (Needs, Pain Points, Requirements, Objections, Competitors, Budget, Decisions)
    st.markdown("#### Extracted Facts & Verification Status")
    st.caption(
        "Distinguish **Confirmed** (explicitly stated), **Inferred** (implied), "
        "**Unconfirmed** (needs verification), and **Contradicted** (conflicts with prior info)."
    )

    for cat_key, cat_label, cat_desc in FACT_CATEGORIES:
        items = extraction.get(cat_key) or []
        with st.expander(f"{cat_label} ({len(items)}) — {cat_desc}", expanded=bool(items)):
            edited_items = []
            for idx, fact in enumerate(items):
                norm_status = normalize_fact_status(fact.get("status"))
                st.markdown(render_status_pill(norm_status), unsafe_allow_html=True)

                col_text, col_status, col_keep = st.columns([5, 2, 1])
                with col_text:
                    f_text = st.text_input(
                        "Fact",
                        value=fact.get("text", ""),
                        key=f"{key_prefix}_{cat_key}_text_{idx}",
                    )
                with col_status:
                    status_idx = (
                        FACT_STATUS_OPTIONS.index(norm_status)
                        if norm_status in FACT_STATUS_OPTIONS
                        else 2
                    )
                    f_status = st.selectbox(
                        "Status",
                        options=FACT_STATUS_OPTIONS,
                        index=status_idx,
                        format_func=lambda s: FACT_STATUS_DISPLAY.get(s, s.title()),
                        key=f"{key_prefix}_{cat_key}_status_{idx}",
                    )
                with col_keep:
                    keep = st.checkbox(
                        "Keep",
                        value=True,
                        key=f"{key_prefix}_{cat_key}_keep_{idx}",
                    )

                f_evidence = st.text_input(
                    "Supporting evidence quote",
                    value=fact.get("evidence", ""),
                    key=f"{key_prefix}_{cat_key}_ev_{idx}",
                )

                if keep and f_text.strip():
                    item_dict: dict[str, Any] = {
                        "text": f_text.strip(),
                        "evidence": f_evidence.strip(),
                        "status": f_status,
                    }
                    if fact.get("confidence") is not None:
                        item_dict["confidence"] = fact.get("confidence")
                    edited_items.append(item_dict)

                if idx < len(items) - 1:
                    st.divider()

            if not items:
                st.caption(f"No {cat_label.lower()} extracted from this transcript.")

            # Allow salesperson to add a missed fact
            new_fact_text = st.text_input(
                f"Add {cat_label[:-1] if cat_label.endswith('s') else cat_label} (optional)",
                value="",
                placeholder=f"Add missed {cat_label.lower()} item...",
                key=f"{key_prefix}_{cat_key}_add",
            )
            if new_fact_text.strip():
                edited_items.append(
                    {
                        "text": new_fact_text.strip(),
                        "evidence": "Added by salesperson during review",
                        "status": "confirmed",
                    }
                )

            edited[cat_key] = edited_items

    # 4. Commitments & Follow-up Actions
    for com_key, com_label in [
        ("commitments", "Commitments"),
        ("follow_up_actions", "Follow-up Actions"),
    ]:
        com_items = extraction.get(com_key) or []
        with st.expander(f"{com_label} ({len(com_items)})", expanded=bool(com_items)):
            edited_coms = []
            for idx, com in enumerate(com_items):
                c1, c2, c3, c4, c5 = st.columns([4, 2, 2, 2, 1])
                with c1:
                    c_action = st.text_input(
                        "Action",
                        value=com.get("action", ""),
                        key=f"{key_prefix}_{com_key}_act_{idx}",
                    )
                with c2:
                    owner_val = (com.get("owner") or "unknown").lower()
                    owner_idx = (
                        COMMITMENT_OWNER_OPTIONS.index(owner_val)
                        if owner_val in COMMITMENT_OWNER_OPTIONS
                        else 2
                    )
                    c_owner = st.selectbox(
                        "Owner",
                        options=COMMITMENT_OWNER_OPTIONS,
                        index=owner_idx,
                        key=f"{key_prefix}_{com_key}_own_{idx}",
                    )
                with c3:
                    c_due = st.text_input(
                        "Due Date",
                        value=com.get("due_date") or "",
                        placeholder="YYYY-MM-DD",
                        key=f"{key_prefix}_{com_key}_due_{idx}",
                    )
                with c4:
                    st_val = (com.get("status") or "open").lower()
                    st_idx = (
                        COMMITMENT_STATUS_OPTIONS.index(st_val)
                        if st_val in COMMITMENT_STATUS_OPTIONS
                        else 0
                    )
                    c_status = st.selectbox(
                        "Status",
                        options=COMMITMENT_STATUS_OPTIONS,
                        index=st_idx,
                        key=f"{key_prefix}_{com_key}_st_{idx}",
                    )
                with c5:
                    keep = st.checkbox(
                        "Keep",
                        value=True,
                        key=f"{key_prefix}_{com_key}_keep_{idx}",
                    )
                c_ev = st.text_input(
                    "Evidence",
                    value=com.get("evidence", ""),
                    key=f"{key_prefix}_{com_key}_ev_{idx}",
                )
                if keep and c_action.strip():
                    edited_coms.append(
                        {
                            "action": c_action.strip(),
                            "owner": c_owner,
                            "due_date": c_due.strip() or None,
                            "status": c_status,
                            "evidence": c_ev.strip(),
                        }
                    )
                if idx < len(com_items) - 1:
                    st.divider()
            if not com_items:
                st.caption(f"No {com_label.lower()} extracted.")
            edited[com_key] = edited_coms

    # 5. Unknowns / Open Questions
    unknowns = extraction.get("unknowns") or []
    with st.expander(f"Unresolved Questions / Unknowns ({len(unknowns)})", expanded=bool(unknowns)):
        unknowns_text = st.text_area(
            "One question per line",
            value="\n".join(str(u) for u in unknowns),
            height=90,
            key=f"{key_prefix}_unknowns",
        )
        edited["unknowns"] = [line.strip() for line in unknowns_text.splitlines() if line.strip()]

    return edited
