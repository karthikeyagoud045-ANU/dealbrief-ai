"""Custom CSS styling for DealBrief AI — clean SaaS sales intelligence aesthetic."""
import streamlit as st


def inject_custom_css() -> None:
    """Inject clean, restrained SaaS styling into the Streamlit app."""
    st.markdown(
        """
        <style>
        /* Clean spacing & typography */
        .block-container {
            padding-top: 1.75rem;
            padding-bottom: 3rem;
            max-width: 1200px;
        }

        /* Deal context banner */
        .deal-banner {
            background: linear-gradient(135deg, #f8fafc 0%, #eff6ff 100%);
            border: 1px solid #dbeafe;
            border-left: 4px solid #2563eb;
            border-radius: 10px;
            padding: 1rem 1.25rem;
            margin-bottom: 1.25rem;
        }
        .deal-banner h2 {
            margin: 0 0 0.25rem 0;
            font-size: 1.35rem;
            color: #0f172a;
        }
        .deal-banner p {
            margin: 0;
            color: #475569;
            font-size: 0.92rem;
        }

        /* Cards */
        .db-card {
            background: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 10px;
            padding: 1rem 1.15rem;
            margin-bottom: 0.75rem;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
        }

        /* Status pills */
        .pill {
            display: inline-block;
            padding: 0.15rem 0.55rem;
            border-radius: 9999px;
            font-size: 0.75rem;
            font-weight: 600;
            letter-spacing: 0.01em;
            vertical-align: middle;
        }
        .pill-confirmed {
            background-color: #dcfce7;
            color: #166534;
            border: 1px solid #bbf7d0;
        }
        .pill-inferred {
            background-color: #fef3c7;
            color: #92400e;
            border: 1px solid #fde68a;
        }
        .pill-unknown {
            background-color: #f1f5f9;
            color: #475569;
            border: 1px solid #cbd5e1;
        }
        .pill-contradicted {
            background-color: #fee2e2;
            color: #991b1b;
            border: 1px solid #fecaca;
        }
        .pill-ai {
            background-color: #ede9fe;
            color: #5b21b6;
            border: 1px solid #ddd6fe;
        }
        .pill-fact {
            background-color: #dbeafe;
            color: #1e40af;
            border: 1px solid #bfdbfe;
        }

        /* Evidence quote */
        .evidence-quote {
            border-left: 3px solid #cbd5e1;
            padding-left: 0.65rem;
            color: #475569;
            font-size: 0.86rem;
            font-style: italic;
            margin-top: 0.35rem;
        }

        /* Section headers */
        .section-label {
            font-size: 0.78rem;
            font-weight: 700;
            text-transform: uppercase;
            letter-spacing: 0.06em;
            color: #64748b;
            margin-bottom: 0.4rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def render_status_pill(status: str) -> str:
    """Return HTML for a fact status pill."""
    norm = (status or "unknown").strip().lower()
    if norm == "unconfirmed":
        norm = "unknown"
    css_class = {
        "confirmed": "pill-confirmed",
        "inferred": "pill-inferred",
        "unknown": "pill-unknown",
        "contradicted": "pill-contradicted",
    }.get(norm, "pill-unknown")
    label = {
        "confirmed": "Confirmed",
        "inferred": "Inferred",
        "unknown": "Unconfirmed",
        "contradicted": "Contradicted",
    }.get(norm, "Unconfirmed")
    return f'<span class="pill {css_class}">{label}</span>'
