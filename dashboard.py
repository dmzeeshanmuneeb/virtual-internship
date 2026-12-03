import json
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from db_manager import DB_PATH, get_connection, ingest_from_json_dir

st.set_page_config(
    page_title="Synthetic User Testing Dashboard",
    page_icon="🧪",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Custom CSS for clean, modern UI
st.markdown(
    """
    <style>
    .block-container {
        padding-top: 1.5rem;
        padding-bottom: 2rem;
    }
    .kpi-card {
        background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
        border: 1px solid #334155;
        border-radius: 12px;
        padding: 1.1rem 1.25rem;
        color: #f8fafc;
        box-shadow: 0 4px 12px rgba(0,0,0,0.15);
    }
    .kpi-label {
        font-size: 0.82rem;
        color: #94a3b8;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        margin-bottom: 0.35rem;
    }
    .kpi-value {
        font-size: 1.85rem;
        font-weight: 700;
        color: #38bdf8;
    }
    .kpi-sub {
        font-size: 0.78rem;
        color: #cbd5e1;
        margin-top: 0.2rem;
    }
    .badge {
        display: inline-block;
        padding: 0.2rem 0.6rem;
        border-radius: 999px;
        font-size: 0.75rem;
        font-weight: 600;
        margin-right: 0.4rem;
    }
    .badge-green { background: #065f46; color: #a7f3d0; }
    .badge-yellow { background: #78350f; color: #fde68a; }
    .badge-red { background: #7f1d1d; color: #fecaca; }
    .badge-blue { background: #1e3a8a; color: #bfdbfe; }
    </style>
    """,
    unsafe_allow_html=True,
)


def parse_json_col(val: Any) -> Any:
    if isinstance(val, str):
        try:
            return json.loads(val)
        except json.JSONDecodeError:
            return []
    return val or []


@st.cache_data(ttl=10)
def load_products() -> pd.DataFrame:
    if not DB_PATH.exists():
        ingest_from_json_dir()
    with get_connection() as conn:
        return pd.read_sql_query("SELECT * FROM products ORDER BY id DESC", conn)


@st.cache_data(ttl=10)
def load_product_data(product_id: int) -> Dict[str, pd.DataFrame]:
    with get_connection() as conn:
        personas = pd.read_sql_query(
            "SELECT * FROM personas WHERE product_id = ?", conn, params=(product_id,)
        )
        interviews = pd.read_sql_query(
            "SELECT * FROM interviews WHERE product_id = ?", conn, params=(product_id,)
        )
        tests = pd.read_sql_query(
            "SELECT * FROM product_tests WHERE product_id = ?", conn, params=(product_id,)
        )
        journeys = pd.read_sql_query(
            "SELECT * FROM user_journeys WHERE product_id = ?", conn, params=(product_id,)
        )
        analytics = pd.read_sql_query(
            "SELECT * FROM analytics_runs WHERE product_id = ? ORDER BY id DESC LIMIT 1",
            conn,
            params=(product_id,),
        )
    return {
        "personas": personas,
        "interviews": interviews,
        "tests": tests,
        "journeys": journeys,
        "analytics": analytics,
    }


def render_kpi(label: str, value: Any, sub: str = "") -> None:
    st.markdown(
        f"""
        <div class="kpi-card">
            <div class="kpi-label">{label}</div>
            <div class="kpi-value">{value}</div>
            <div class="kpi-sub">{sub}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def main() -> None:
    # Sidebar
    with st.sidebar:
        st.title("🧪 Synthetic User Lab")
        st.caption("Product Feedback & Analytics Dashboard")

        if st.button("🔄 Sync JSONs to SQLite", use_container_width=True):
            ingest_from_json_dir()
            st.cache_data.clear()
            st.success("Database synced with latest agent outputs!")

        products_df = load_products()
        if products_df.empty:
            st.warning("No products found in database. Run your agents or click Sync.")
            return

        product_options = {
            f"{row['product_name']} — {row['feature_name']}": row["id"]
            for _, row in products_df.iterrows()
        }
        selected_label = st.selectbox("Select Product & Feature", list(product_options.keys()))
        product_id = product_options[selected_label]
        product_row = products_df[products_df["id"] == product_id].iloc[0]

        data = load_product_data(product_id)
        personas_df = data["personas"]

        st.divider()
        st.subheader("Filter Personas")
        occupations = ["All"] + sorted(personas_df["occupation"].dropna().unique().tolist())
        sel_occ = st.selectbox("Occupation", occupations)

        locations = ["All"] + sorted(personas_df["location_tier"].dropna().unique().tolist())
        sel_loc = st.selectbox("Location Tier", locations)

        # Apply filters
        filtered_personas = personas_df.copy()
        if sel_occ != "All":
            filtered_personas = filtered_personas[filtered_personas["occupation"] == sel_occ]
        if sel_loc != "All":
            filtered_personas = filtered_personas[filtered_personas["location_tier"] == sel_loc]

        selected_names = set(filtered_personas["name"].tolist())

    # Header
    st.title(f"📊 {product_row['product_name']} — {product_row['feature_name']}")
    st.markdown(
        f"**Feature:** {product_row['feature_description']}  \n"
        f"**Pricing:** `{product_row['pricing']}` | **Objective:** {product_row['testing_objective']}"
    )

    tests_df = data["tests"]
    interviews_df = data["interviews"]
    journeys_df = data["journeys"]

    if selected_names:
        tests_df = tests_df[tests_df["persona_name"].isin(selected_names)]
        interviews_df = interviews_df[interviews_df["persona_name"].isin(selected_names)]
        journeys_df = journeys_df[journeys_df["persona_name"].isin(selected_names)]

    # Top KPIs
    col1, col2, col3, col4, col5 = st.columns(5)
    with col1:
        render_kpi("Synthetic Personas", len(filtered_personas), "Generated profiles")
    with col2:
        render_kpi("Interviews", len(interviews_df), "Completed Q&A")
    with col3:
        render_kpi("Product Tests", len(tests_df), "Simulated runs")
    with col4:
        render_kpi("User Journeys", len(journeys_df), "End-to-end maps")
    with col5:
        avg_cols = ["usability_score", "ease_of_use_score", "trust_score", "value_for_money_score"]
        overall_avg = (
            round(tests_df[avg_cols].mean().mean(), 2)
            if not tests_df.empty and not tests_df[avg_cols].dropna(how="all").empty
            else "N/A"
        )
        render_kpi("Overall Score", f"{overall_avg} / 5" if overall_avg != "N/A" else "N/A", "Avg across metrics")

    st.markdown("<br>", unsafe_allow_html=True)

    tab1, tab2, tab3, tab4, tab5 = st.tabs(
        [
            "📈 Overview & Metrics",
            "👥 Personas",
            "🧪 Product Testing",
            "🎙️ Interviews",
            "🗺️ User Journeys",
        ]
    )

    # TAB 1: Overview & Metrics
    with tab1:
        c1, c2 = st.columns(2)
        with c1:
            st.subheader("Average Feature Scores (out of 5)")
            if not tests_df.empty:
                score_means = {
                    "Usability": tests_df["usability_score"].mean(),
                    "Ease of Use": tests_df["ease_of_use_score"].mean(),
                    "Trust": tests_df["trust_score"].mean(),
                    "Value for Money": tests_df["value_for_money_score"].mean(),
                }
                score_df = pd.DataFrame(
                    {"Metric": list(score_means.keys()), "Score": list(score_means.values())}
                )
                fig_radar = go.Figure(
                    data=go.Scatterpolar(
                        r=score_df["Score"].tolist() + [score_df["Score"].iloc[0]],
                        theta=score_df["Metric"].tolist() + [score_df["Metric"].iloc[0]],
                        fill="toself",
                        line_color="#38bdf8",
                        fillcolor="rgba(56, 189, 248, 0.25)",
                    )
                )
                fig_radar.update_layout(
                    polar=dict(radialaxis=dict(visible=True, range=[0, 5])),
                    showlegend=False,
                    height=360,
                    margin=dict(l=40, r=40, t=30, b=30),
                )
                st.plotly_chart(fig_radar, use_container_width=True)
            else:
                st.info("No product test scores available.")

        with c2:
            st.subheader("Task Success & Drop-off Risk")
            sub_c1, sub_c2 = st.columns(2)
            with sub_c1:
                if not tests_df.empty:
                    fig_task = px.pie(
                        tests_df,
                        names="task_success",
                        title="Task Success",
                        hole=0.45,
                        color_discrete_sequence=px.colors.qualitative.Set2,
                    )
                    fig_task.update_layout(height=340, margin=dict(l=10, r=10, t=40, b=10))
                    st.plotly_chart(fig_task, use_container_width=True)
            with sub_c2:
                if not journeys_df.empty:
                    fig_risk = px.pie(
                        journeys_df,
                        names="drop_off_risk",
                        title="Drop-off Risk",
                        hole=0.45,
                        color_discrete_sequence=px.colors.qualitative.Pastel,
                    )
                    fig_risk.update_layout(height=340, margin=dict(l=10, r=10, t=40, b=10))
                    st.plotly_chart(fig_risk, use_container_width=True)

        # Interview Reactions
        if not interviews_df.empty:
            st.subheader("Interview Sentiment: Pricing Reaction vs Feature Acceptance")
            ic1, ic2 = st.columns(2)
            with ic1:
                fig_price = px.bar(
                    interviews_df["pricing_reaction"].value_counts().reset_index(),
                    x="pricing_reaction",
                    y="count",
                    title="Pricing Reaction",
                    color="pricing_reaction",
                    color_discrete_sequence=px.colors.qualitative.Safe,
                )
                fig_price.update_layout(height=300, showlegend=False)
                st.plotly_chart(fig_price, use_container_width=True)
            with ic2:
                fig_acc = px.bar(
                    interviews_df["feature_acceptance"].value_counts().reset_index(),
                    x="feature_acceptance",
                    y="count",
                    title="Feature Acceptance",
                    color="feature_acceptance",
                    color_discrete_sequence=px.colors.qualitative.Prism,
                )
                fig_acc.update_layout(height=300, showlegend=False)
                st.plotly_chart(fig_acc, use_container_width=True)

    # TAB 2: Personas
    with tab2:
        st.subheader("Synthetic User Demographics")
        if not filtered_personas.empty:
            p1, p2 = st.columns(2)
            with p1:
                fig_occ = px.bar(
                    filtered_personas["occupation"].value_counts().reset_index(),
                    x="occupation",
                    y="count",
                    title="Personas by Occupation",
                    color="occupation",
                )
                fig_occ.update_layout(height=300, showlegend=False)
                st.plotly_chart(fig_occ, use_container_width=True)
            with p2:
                fig_age = px.histogram(
                    filtered_personas,
                    x="age",
                    nbins=10,
                    title="Age Distribution",
                    color_discrete_sequence=["#38bdf8"],
                )
                fig_age.update_layout(height=300)
                st.plotly_chart(fig_age, use_container_width=True)

            st.subheader("Persona Profiles")
            for _, p in filtered_personas.iterrows():
                with st.expander(f"🧑 {p['name']} — {p['occupation']} ({p['age']} yrs, {p['location_tier']})"):
                    st.write(f"**Tech Savviness:** {p['tech_savviness']} | **Budget:** {p['budget_tier']} | **Decision Style:** {p['decision_style']}")
                    st.write(f"**Initial Mindset:** {p['initial_mindset']}")
                    st.write(f"**Feature Expectations:** {p['feature_expectations']}")
                    col_a, col_b = st.columns(2)
                    with col_a:
                        st.markdown("**Product Needs:**")
                        for n in parse_json_col(p["product_needs"]):
                            st.markdown(f"- {n}")
                    with col_b:
                        st.markdown("**Likely Concerns:**")
                        for c in parse_json_col(p["likely_concerns"]):
                            st.markdown(f"- {c}")

    # TAB 3: Product Testing
    with tab3:
        st.subheader("Score Comparison by Persona")
        if not tests_df.empty:
            melted = tests_df.melt(
                id_vars=["persona_name"],
                value_vars=["usability_score", "ease_of_use_score", "trust_score", "value_for_money_score"],
                var_name="Metric",
                value_name="Score",
            )
            fig_bar = px.bar(
                melted,
                x="persona_name",
                y="Score",
                color="Metric",
                barmode="group",
                range_y=[0, 5],
                title="Usability, Ease of Use, Trust & Value Scores",
            )
            st.plotly_chart(fig_bar, use_container_width=True)

            st.subheader("Aggregated Feedback")
            f1, f2, f3 = st.columns(3)
            with f1:
                st.markdown("**⚠️ Pain Points**")
                for _, row in tests_df.iterrows():
                    for pt in parse_json_col(row["pain_points"]):
                        st.warning(f"**{row['persona_name']}:** {pt}")
            with f2:
                st.markdown("**✅ Positive Points**")
                for _, row in tests_df.iterrows():
                    for pp in parse_json_col(row["positive_points"]):
                        st.success(f"**{row['persona_name']}:** {pp}")
            with f3:
                st.markdown("**💡 Recommendations**")
                for _, row in tests_df.iterrows():
                    for rec in parse_json_col(row["recommendations"]):
                        st.info(f"**{row['persona_name']}:** {rec}")

    # TAB 4: Interviews
    with tab4:
        st.subheader("Interview Transcripts & Summaries")
        if not interviews_df.empty:
            for _, iv in interviews_df.iterrows():
                with st.expander(
                    f"🎙️ {iv['persona_name']} | Acceptance: {iv['feature_acceptance']} | Pricing: {iv['pricing_reaction']}"
                ):
                    st.write(f"**Summary:** {iv['overall_summary']}")
                    st.markdown("**Transcript:**")
                    for qa in parse_json_col(iv["transcript"]):
                        st.markdown(f"**Q{qa.get('question_number', '')}: {qa.get('question', '')}**")
                        st.markdown(f"> {qa.get('answer', '')}")

    # TAB 5: User Journeys
    with tab5:
        st.subheader("End-to-End User Journeys")
        if not journeys_df.empty:
            for _, uj in journeys_df.iterrows():
                with st.expander(f"🗺️ {uj['persona_name']} — Drop-off Risk: {uj['drop_off_risk']}"):
                    st.write(f"**Overall Experience:** {uj['overall_experience']}")
                    st.write(f"**Most Important Improvement:** {uj['most_important_improvement']}")
                    stages = parse_json_col(uj["stages"])
                    if stages:
                        stage_rows = []
                        for s in stages:
                            stage_rows.append(
                                {
                                    "Stage": s.get("stage", ""),
                                    "User Goal": s.get("user_goal", ""),
                                    "User Action": s.get("user_action", ""),
                                    "Pain Points": ", ".join(s.get("pain_points", [])),
                                    "Opportunities": ", ".join(s.get("opportunities", [])),
                                }
                            )
                        st.dataframe(pd.DataFrame(stage_rows), use_container_width=True, hide_index=True)


if __name__ == "__main__":
    main()
