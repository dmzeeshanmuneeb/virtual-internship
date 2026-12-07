"""Synthetic User Lab — Streamlit dashboard.

This dashboard reads the existing SQLite schema created by db_manager.py.
It does not run agents or change database records.
"""

import requests
from datetime import datetime

import json
from pathlib import Path
from typing import Any

import pandas as pd
import plotly.express as px
import streamlit as st

from db_manager import (
    DB_PATH, get_connection, get_research_runs, ingest_from_json_dir, init_db
)
from pdf_report import generate_pdf_report

# -----------------------------------------------------------------------------
# Page setup and theme
# -----------------------------------------------------------------------------
st.set_page_config(
    page_title="Synthetic User Lab",
    page_icon="🧪",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
      @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@500;600;700;800&display=swap');
      html, body, [class*="css"] { font-family: 'DM Sans', sans-serif; }
      .stApp { background: #f6f8fc; }
      [data-testid="stHeader"] { background: rgba(246,248,252,.88); }
      [data-testid="stSidebar"] { background: #101828; }
      [data-testid="stSidebar"] * { color: #e6edf7 !important; }
      [data-testid="stSidebar"] [data-testid="stRadio"] label { padding: .45rem .6rem; border-radius: 9px; }
      [data-testid="stSidebar"] [data-testid="stRadio"] label:hover { background: #1e293b; }
      .block-container { padding-top: 2rem; padding-bottom: 3rem; max-width: 1500px; }
      h1, h2, h3 { font-family: 'Manrope', sans-serif; color: #172033; letter-spacing: -.025em; }
      h1 { font-size: 2rem !important; font-weight: 800 !important; }
      h2 { font-size: 1.35rem !important; font-weight: 750 !important; }
      h3 { font-size: 1.05rem !important; font-weight: 700 !important; }
      .eyebrow { color:#667085; text-transform:uppercase; letter-spacing:.12em; font-size:.70rem; font-weight:700; }
      .page-subtitle { color:#667085; font-size:.96rem; margin-top:-.65rem; margin-bottom:1.3rem; }
      .metric-card { background:#fff; border:1px solid #e7ebf2; border-radius:16px; padding:18px 20px; min-height:118px; box-shadow:0 3px 12px rgba(16,24,40,.035); }
      .metric-label { color:#667085; font-size:.78rem; font-weight:600; margin-bottom:9px; }
      .metric-value { color:#182230; font-family:'Manrope',sans-serif; font-size:1.9rem; font-weight:800; line-height:1.1; }
      .metric-help { color:#98a2b3; font-size:.75rem; margin-top:7px; }
      .panel { background:#fff; border:1px solid #e7ebf2; border-radius:16px; padding:18px 20px; }
      .status-pill { display:inline-block; border-radius:30px; padding:5px 10px; background:#fff4e5; color:#9a6700; font-size:.72rem; font-weight:700; }
      div[data-testid="stExpander"] { background:#fff; border:1px solid #e7ebf2; border-radius:12px; }
      div[data-testid="stDataFrame"] { border:1px solid #e7ebf2; border-radius:12px; overflow:hidden; }
      .stButton button { border-radius:9px; font-weight:650; }
      hr { border-color:#e7ebf2; }
    </style>
    """,
    unsafe_allow_html=True,
)

# -----------------------------------------------------------------------------
# Data access — same tables and columns as the existing db_manager.py
# -----------------------------------------------------------------------------

@st.cache_data(ttl=15)
def load_products() -> pd.DataFrame:
    if not DB_PATH.exists():
        ingest_from_json_dir()
    with get_connection() as conn:
        return pd.read_sql_query(
            "SELECT * FROM products ORDER BY id DESC", conn
        )


@st.cache_data(ttl=15)
def load_product_data(product_id: int, research_run_id: int) -> dict[str, pd.DataFrame]:
    """Load only the selected research run, never mix separate studies."""
    queries = {
        "personas": "SELECT * FROM personas WHERE product_id = ? AND research_run_id = ? ORDER BY id DESC",
        "interviews": "SELECT * FROM interviews WHERE product_id = ? AND research_run_id = ? ORDER BY id DESC",
        "tests": "SELECT * FROM product_tests WHERE product_id = ? AND research_run_id = ? ORDER BY id DESC",
        "journeys": "SELECT * FROM user_journeys WHERE product_id = ? AND research_run_id = ? ORDER BY id DESC",
        "analytics": "SELECT * FROM analytics_runs WHERE product_id = ? AND research_run_id = ? ORDER BY id DESC LIMIT 1",
    }
    with get_connection() as conn:
        return {
            key: pd.read_sql_query(sql, conn, params=(product_id, research_run_id))
            for key, sql in queries.items()
        }


def safe_json(value: Any) -> Any:
    if isinstance(value, (list, dict)):
        return value
    if not isinstance(value, str) or not value.strip():
        return []
    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        return []


def values_for(df: pd.DataFrame, column: str) -> pd.Series:
    if column not in df.columns:
        return pd.Series(dtype="float64")
    return pd.to_numeric(df[column], errors="coerce").dropna()


def metric_card(label: str, value: Any, helper: str, icon: str) -> None:
    st.markdown(
        f"""<div class="metric-card">
          <div class="metric-label">{icon}&nbsp;&nbsp;{label}</div>
          <div class="metric-value">{value}</div>
          <div class="metric-help">{helper}</div>
        </div>""",
        unsafe_allow_html=True,
    )


def section_heading(title: str, subtitle: str | None = None) -> None:
    st.subheader(title)
    if subtitle:
        st.caption(subtitle)


def empty_state(message: str) -> None:
    st.info(message)


def chart_layout(fig, height: int = 330):
    fig.update_layout(
        height=height,
        margin=dict(l=12, r=12, t=45, b=12),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="DM Sans", color="#475467", size=12),
        title_font=dict(family="Manrope", size=15, color="#182230"),
        legend_title_text="",
    )
    fig.update_xaxes(showgrid=False, linecolor="#e7ebf2")
    fig.update_yaxes(gridcolor="#edf0f5", zeroline=False)
    return fig

# -----------------------------------------------------------------------------
# Page content
# -----------------------------------------------------------------------------

def render_overview(product: pd.Series, data: dict[str, pd.DataFrame],
                    personas: pd.DataFrame, interviews: pd.DataFrame,
                    tests: pd.DataFrame, journeys: pd.DataFrame) -> None:
    st.markdown('<div class="eyebrow">RESEARCH WORKSPACE / OVERVIEW</div>', unsafe_allow_html=True)
    st.title(str(product.get("product_name", "Product research")))
    st.markdown(
        f'<div class="page-subtitle">{product.get("feature_name", "Feature")}'
        f' · {product.get("feature_description", "")}</div>',
        unsafe_allow_html=True,
    )

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        metric_card("Synthetic users", len(personas), "Profiles in this product dataset", "👥")
    with k2:
        metric_card("Interviews", len(interviews), "Generated Q&A records", "💬")
    with k3:
        metric_card("Product evaluations", len(tests), "Simulated evaluation records", "🧪")
    with k4:
        metric_card("User journeys", len(journeys), "Generated journey hypotheses", "🗺️")

    st.markdown("<br>", unsafe_allow_html=True)
    left, right = st.columns([1.25, 1])
    with left:
        with st.container(border=True):
            section_heading("Evaluation snapshot", "Average synthetic ratings · 1 to 5")
            metrics = [
                ("Usability", "usability_score"),
                ("Ease of use", "ease_of_use_score"),
                ("Trust", "trust_score"),
                ("Value for money", "value_for_money_score"),
            ]
            score_rows = []
            for label, col in metrics:
                vals = values_for(tests, col)
                if not vals.empty:
                    score_rows.append({"Dimension": label, "Average score": round(float(vals.mean()), 2)})
            if score_rows:
                score_df = pd.DataFrame(score_rows)
                fig = px.bar(score_df, x="Average score", y="Dimension", orientation="h",
                             text="Average score", range_x=[0, 5],
                             color="Average score", color_continuous_scale="Blues")
                fig.update_traces(textposition="outside", marker_line_width=0)
                fig.update_coloraxes(showscale=False)
                st.plotly_chart(chart_layout(fig, 285), use_container_width=True)
            else:
                empty_state("No evaluation scores are available yet.")
    with right:
        with st.container(border=True):
            section_heading("Interview signals", "How synthetic personas reacted")
            if not interviews.empty and "feature_acceptance" in interviews.columns:
                counts = interviews["feature_acceptance"].fillna("Not specified").value_counts().rename_axis("Response").reset_index(name="Count")
                fig = px.pie(counts, names="Response", values="Count", hole=.62,
                             color_discrete_sequence=px.colors.qualitative.Pastel)
                fig.update_traces(textposition="inside", textinfo="percent+label")
                st.plotly_chart(chart_layout(fig, 285), use_container_width=True)
            else:
                empty_state("Interview acceptance labels will appear here after interviews are generated.")

    with st.container(border=True):
        section_heading("Research context", "Product and feature details from your current database")
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**Product description**")
            st.write(product.get("product_description") or "Not provided")
            st.markdown("**Research objective**")
            st.write(product.get("testing_objective") or "Not provided")
        with c2:
            st.markdown("**Feature**")
            st.write(product.get("feature_description") or "Not provided")
            st.markdown("**Pricing**")
            st.write(product.get("pricing") or "Not provided")

    st.caption("All persona, interview, evaluation and journey outputs shown here are AI-generated simulations, not observations from real customers or live website sessions.")


def render_personas(personas: pd.DataFrame) -> None:
    st.markdown('<div class="eyebrow">RESEARCH WORKSPACE / SYNTHETIC USERS</div>', unsafe_allow_html=True)
    st.title("Synthetic users")
    st.markdown('<div class="page-subtitle">Explore the profiles generated for this product.</div>', unsafe_allow_html=True)
    if personas.empty:
        empty_state("No personas found for this product. Generate personas first, then sync the JSON outputs to SQLite.")
        return

    c1, c2, c3 = st.columns(3)
    occupations = sorted(personas["occupation"].dropna().astype(str).unique()) if "occupation" in personas else []
    locations = sorted(personas["location_tier"].dropna().astype(str).unique()) if "location_tier" in personas else []
    with c1:
        occupation = st.selectbox("Occupation", ["All"] + occupations)
    with c2:
        location = st.selectbox("Location tier", ["All"] + locations)
    with c3:
        search = st.text_input("Search persona", placeholder="Name or occupation")

    view = personas.copy()
    if occupation != "All":
        view = view[view["occupation"] == occupation]
    if location != "All":
        view = view[view["location_tier"] == location]
    if search:
        mask = view.astype(str).apply(lambda col: col.str.contains(search, case=False, na=False)).any(axis=1)
        view = view[mask]

    st.caption(f"Showing {len(view)} of {len(personas)} synthetic profiles")
    for _, p in view.iterrows():
        name = p.get("name", "Unnamed persona")
        role = p.get("occupation", "Occupation not specified")
        age = p.get("age", "—")
        tier = p.get("location_tier", "Location not specified")
        with st.expander(f"{name}  ·  {role}  ·  {age} yrs  ·  {tier}"):
            a, b = st.columns(2)
            with a:
                st.markdown("**Profile**")
                st.write(f"**Technology comfort:** {p.get('tech_savviness', '—')}")
                st.write(f"**Budget:** {p.get('budget_tier', '—')}")
                st.write(f"**Decision style:** {p.get('decision_style', '—')}")
                st.write(f"**Speaking tone:** {p.get('speaking_tone', '—')}")
                st.markdown("**Initial mindset**")
                st.write(p.get("initial_mindset") or "Not provided")
            with b:
                for title, col in [("Product needs", "product_needs"), ("Likely concerns", "likely_concerns"),
                                   ("Dealbreakers", "dealbreakers"), ("Interests", "interests")]:
                    items = safe_json(p.get(col))
                    if items:
                        st.markdown(f"**{title}**")
                        if isinstance(items, list):
                            for item in items:
                                st.markdown(f"- {item}")
                        else:
                            st.write(items)
            st.markdown("**Feature expectations**")
            st.write(p.get("feature_expectations") or "Not provided")


def render_interviews(interviews: pd.DataFrame) -> None:
    st.markdown('<div class="eyebrow">RESEARCH WORKSPACE / INTERVIEWS</div>', unsafe_allow_html=True)
    st.title("Synthetic interviews")
    st.markdown('<div class="page-subtitle">Review each generated interview, its summary and question-by-question responses.</div>', unsafe_allow_html=True)
    if interviews.empty:
        empty_state("No interview records found. Run the interview agent and sync its output to SQLite.")
        return

    filter_col1, filter_col2 = st.columns(2)
    with filter_col1:
        acceptance_values = sorted(interviews["feature_acceptance"].dropna().astype(str).unique()) if "feature_acceptance" in interviews else []
        acceptance = st.selectbox("Feature acceptance", ["All"] + acceptance_values)
    with filter_col2:
        pricing_values = sorted(interviews["pricing_reaction"].dropna().astype(str).unique()) if "pricing_reaction" in interviews else []
        pricing = st.selectbox("Pricing reaction", ["All"] + pricing_values)

    view = interviews.copy()
    if acceptance != "All":
        view = view[view["feature_acceptance"] == acceptance]
    if pricing != "All":
        view = view[view["pricing_reaction"] == pricing]

    for _, row in view.iterrows():
        persona = row.get("persona_name", "Unknown persona")
        with st.expander(f"{persona}  ·  {row.get('feature_acceptance', 'Acceptance not tagged')}  ·  {row.get('pricing_reaction', 'Pricing not tagged')}"):
            st.markdown("**Interview summary**")
            st.write(row.get("overall_summary") or "No summary available.")
            qas = safe_json(row.get("transcript"))
            if isinstance(qas, list) and qas:
                st.markdown("**Transcript**")
                for qa in qas:
                    qn = qa.get("question_number", "")
                    question = qa.get("question", "Question not available")
                    answer = qa.get("answer", "Answer not available")
                    st.markdown(f"**Q{qn}: {question}**")
                    st.markdown(f"> {answer}")
            else:
                st.caption("No transcript was stored for this interview.")
            extra = [("Main needs", "main_needs"), ("Concerns", "concerns"),
                     ("Suggested improvements", "suggested_improvements")]
            for label, col in extra:
                value = safe_json(row.get(col))
                if value:
                    st.markdown(f"**{label}**")
                    if isinstance(value, list):
                        for item in value:
                            st.markdown(f"- {item}")
                    else:
                        st.write(value)


def render_product_testing(tests: pd.DataFrame) -> None:
    st.markdown('<div class="eyebrow">RESEARCH WORKSPACE / PRODUCT EVALUATION</div>', unsafe_allow_html=True)
    st.title("Product evaluations")
    st.markdown('<div class="page-subtitle">Explore AI-generated evaluations and the feedback behind the scores.</div>', unsafe_allow_html=True)
    st.warning("These are simulated evaluations generated by your agents. Task success and usability scores are not measured from real users or actual website interactions.")
    if tests.empty:
        empty_state("No product evaluation records found. Run the product testing agent and sync its output.")
        return

    score_cols = [("Usability", "usability_score"), ("Ease of use", "ease_of_use_score"),
                  ("Trust", "trust_score"), ("Value for money", "value_for_money_score")]
    cols = st.columns(4)
    for container, (label, col) in zip(cols, score_cols):
        vals = values_for(tests, col)
        with container:
            metric_card(label, f"{vals.mean():.2f}" if not vals.empty else "—", "Mean simulated score / 5", "◈")

    available = [col for _, col in score_cols if col in tests.columns]
    if available:
        melted = tests.melt(id_vars=["persona_name"] if "persona_name" in tests else [],
                            value_vars=available, var_name="Dimension", value_name="Score")
        melted["Score"] = pd.to_numeric(melted["Score"], errors="coerce")
        melted = melted.dropna(subset=["Score"])
        if not melted.empty:
            label_map = dict((col, label) for label, col in score_cols)
            melted["Dimension"] = melted["Dimension"].map(label_map)
            fig = px.bar(melted, x="persona_name" if "persona_name" in melted else "Dimension",
                         y="Score", color="Dimension", barmode="group", range_y=[0, 5])
            st.plotly_chart(chart_layout(fig, 360), use_container_width=True)

    st.markdown("### Feedback library")
    pain, positive, recs = st.columns(3)
    for container, title, key, kind in [
        (pain, "Pain points", "pain_points", "warning"),
        (positive, "Positive feedback", "positive_points", "success"),
        (recs, "Recommendations", "recommendations", "info"),
    ]:
        with container:
            st.markdown(f"**{title}**")
            found = 0
            for _, row in tests.iterrows():
                for item in safe_json(row.get(key)) if isinstance(safe_json(row.get(key)), list) else []:
                    found += 1
                    getattr(st, kind)(f"**{row.get('persona_name', 'Persona')}:** {item}")
            if not found:
                st.caption("No items recorded.")

    with st.expander("View evaluation records"):
        cols_to_show = [c for c in ["persona_name", "task", "expected_outcome", "simulated_observation",
                                    "usability_score", "ease_of_use_score", "trust_score",
                                    "value_for_money_score", "task_success", "tester_summary"] if c in tests.columns]
        st.dataframe(tests[cols_to_show], use_container_width=True, hide_index=True)


def render_journeys(journeys: pd.DataFrame) -> None:
    st.markdown('<div class="eyebrow">RESEARCH WORKSPACE / JOURNEY HYPOTHESES</div>', unsafe_allow_html=True)
    st.title("User journey hypotheses")
    st.markdown('<div class="page-subtitle">Review the stages, possible friction points and improvement opportunities generated for each persona.</div>', unsafe_allow_html=True)
    st.warning("These journeys are generated hypotheses, not clickstream data or observed behaviour on a live website.")
    if journeys.empty:
        empty_state("No journey records found. Run the journey agent and sync its output.")
        return

    if "drop_off_risk" in journeys.columns:
        risk_counts = journeys["drop_off_risk"].fillna("Not specified").value_counts().rename_axis("Risk level").reset_index(name="Personas")
        fig = px.bar(risk_counts, x="Risk level", y="Personas", color="Risk level",
                     color_discrete_sequence=px.colors.qualitative.Pastel)
        st.plotly_chart(chart_layout(fig, 260), use_container_width=True)

    for _, row in journeys.iterrows():
        with st.expander(f"{row.get('persona_name', 'Persona')}  ·  Drop-off risk: {row.get('drop_off_risk', 'Not specified')}"):
            st.markdown("**Overall experience hypothesis**")
            st.write(row.get("overall_experience") or "Not provided")
            st.markdown("**Most important improvement**")
            st.write(row.get("most_important_improvement") or "Not provided")
            stages = safe_json(row.get("stages"))
            if isinstance(stages, list) and stages:
                stage_rows = []
                for stage in stages:
                    stage_rows.append({
                        "Stage": stage.get("stage", ""),
                        "User goal": stage.get("user_goal", ""),
                        "Hypothetical action": stage.get("user_action", ""),
                        "Potential pain points": "; ".join(stage.get("pain_points", [])) if isinstance(stage.get("pain_points"), list) else stage.get("pain_points", ""),
                        "Opportunities": "; ".join(stage.get("opportunities", [])) if isinstance(stage.get("opportunities"), list) else stage.get("opportunities", ""),
                    })
                st.dataframe(pd.DataFrame(stage_rows), use_container_width=True, hide_index=True)


def render_research_analytics(product, data):
    st.markdown(
        '<div class="eyebrow">RESEARCH WORKSPACE / ANALYTICS</div>',
        unsafe_allow_html=True
    )
    st.title("Research analytics")
    st.markdown(
        '<div class="page-subtitle">'
        'Explore evaluation scores, task outcomes, user concerns and '
        'journey friction for this research run.'
        '</div>',
        unsafe_allow_html=True
    )

    tests = data["tests"].copy()
    interviews = data["interviews"].copy()
    journeys = data["journeys"].copy()
    personas = data["personas"].copy()

    st.info(
        "All findings below are generated from synthetic personas. "
        "They are research hypotheses, not measured customer behaviour."
    )

    # ---------------------------------------------------------
    # 1. Research summary
    # ---------------------------------------------------------
    c1, c2, c3, c4 = st.columns(4)

    c1.metric("Synthetic users", len(personas))
    c2.metric("Interviews", len(interviews))
    c3.metric("Evaluations", len(tests))
    c4.metric("Journey hypotheses", len(journeys))

    st.divider()

    # ---------------------------------------------------------
    # 2. Average product evaluation scores
    # ---------------------------------------------------------
    st.subheader("Product experience scorecard")

    score_columns = {
        "Usability": "usability_score",
        "Ease of use": "ease_of_use_score",
        "Trust": "trust_score",
        "Value for money": "value_for_money_score",
    }

    score_rows = []

    for label, column in score_columns.items():
        if column in tests.columns:
            values = pd.to_numeric(tests[column], errors="coerce").dropna()

            if not values.empty:
                score_rows.append({
                    "Dimension": label,
                    "Average score": round(values.mean(), 2),
                    "Responses": len(values),
                })

    if score_rows:
        scores_df = pd.DataFrame(score_rows)

        left, right = st.columns([1.5, 1])

        with left:
            fig = px.bar(
                scores_df,
                x="Dimension",
                y="Average score",
                text="Average score",
                range_y=[0, 5],
                title="Average scores across synthetic users",
            )
            fig.update_traces(texttemplate="%{text:.2f}", textposition="outside")
            st.plotly_chart(fig, use_container_width=True)

        with right:
            st.markdown("**Score breakdown**")
            st.dataframe(
                scores_df,
                use_container_width=True,
                hide_index=True
            )
    else:
        st.warning("No usable evaluation scores are available for this run.")

    st.divider()

    # ---------------------------------------------------------
    # 3. Persona-wise comparison
    # ---------------------------------------------------------
    st.subheader("Synthetic user comparison")

    if not tests.empty and "persona_name" in tests.columns:
        available_scores = [
            column for column in score_columns.values()
            if column in tests.columns
        ]

        if available_scores:
            comparison = tests.copy()

            for column in available_scores:
                comparison[column] = pd.to_numeric(
                    comparison[column], errors="coerce"
                )

            comparison = comparison.groupby("persona_name")[
                available_scores
            ].mean().reset_index()

            comparison = comparison.rename(columns={
                value: key for key, value in score_columns.items()
            })

            melted = comparison.melt(
                id_vars="persona_name",
                var_name="Dimension",
                value_name="Score"
            )

            fig = px.bar(
                melted,
                x="persona_name",
                y="Score",
                color="Dimension",
                barmode="group",
                range_y=[0, 5],
                title="Evaluation scores by synthetic persona",
            )

            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("No score columns are available.")
    else:
        st.info("Persona-wise evaluation records are not available.")

    st.divider()

    # ---------------------------------------------------------
    # 4. Task success
    # ---------------------------------------------------------
    st.subheader("Task success distribution")

    if "task_success" in tests.columns:
        outcomes = (
            tests["task_success"]
            .fillna("Not specified")
            .astype(str)
            .value_counts()
            .rename_axis("Outcome")
            .reset_index(name="Users")
        )

        if not outcomes.empty:
            fig = px.pie(
                outcomes,
                names="Outcome",
                values="Users",
                hole=0.45,
                title="Simulated task outcomes",
            )
            st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("Task outcome information is unavailable.")

    st.divider()

    # ---------------------------------------------------------
    # 5. Journey drop-off risk
    # ---------------------------------------------------------
    st.subheader("Journey friction analysis")

    if "drop_off_risk" in journeys.columns:
        risks = (
            journeys["drop_off_risk"]
            .fillna("Not specified")
            .astype(str)
            .value_counts()
            .rename_axis("Risk level")
            .reset_index(name="Personas")
        )

        fig = px.bar(
            risks,
            x="Risk level",
            y="Personas",
            color="Risk level",
            title="Hypothesized drop-off risk",
        )
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("Journey risk information is unavailable.")

    st.divider()

    # ---------------------------------------------------------
    # 6. Common pain points and recommendations
    # ---------------------------------------------------------
    st.subheader("Research findings")

    pain_points = []
    recommendations = []

    if "pain_points" in tests.columns:
        for value in tests["pain_points"].dropna():
            parsed = safe_json(value)

            if isinstance(parsed, list):
                pain_points.extend(str(x) for x in parsed)
            elif isinstance(value, str):
                pain_points.append(value)

    if "recommendations" in tests.columns:
        for value in tests["recommendations"].dropna():
            parsed = safe_json(value)

            if isinstance(parsed, list):
                recommendations.extend(str(x) for x in parsed)
            elif isinstance(value, str):
                recommendations.append(value)

    left, right = st.columns(2)

    with left:
        st.markdown("**Potential user pain points**")

        if pain_points:
            counts = pd.Series(pain_points).value_counts().head(10)

            for point, count in counts.items():
                st.write(f"• {point}  ({count})")
        else:
            st.caption("No pain points were recorded.")

    with right:
        st.markdown("**Suggested improvements**")

        if recommendations:
            for recommendation in dict.fromkeys(recommendations):
                st.write(f"• {recommendation}")
        else:
            st.caption("No recommendations were recorded.")

    st.divider()

    # ---------------------------------------------------------
    # 7. Interview concerns
    # ---------------------------------------------------------
    st.subheader("Interview concerns")

    concerns = []

    if "summary" in interviews.columns:
        for value in interviews["summary"].dropna():
            parsed = safe_json(value)

            if isinstance(parsed, dict):
                items = parsed.get("concerns", [])

                if isinstance(items, list):
                    concerns.extend(str(x) for x in items)

    if concerns:
        for concern in dict.fromkeys(concerns):
            st.write(f"• {concern}")
    else:
        st.caption("No structured interview concerns were recorded.")

    st.caption(
        "Interpret these findings as model-generated hypotheses. "
        "Validate important conclusions with real users."
    )


# -----------------------------------------------------------------------------
# AI RESEARCH QUESTIONNAIRE
# -----------------------------------------------------------------------------

OLLAMA_CHAT_URL = "http://localhost:11434/api/chat"
OLLAMA_MODEL = "qwen2.5:7b-instruct"


def build_research_context(data, product=None):
    """
    Build evidence-rich context from the currently selected research run.
    Keep full transcript/evaluation fields instead of reducing feedback to
    pre-extracted lists.
    """
    def records_for(key, limit=40):
        frame = data.get(key, pd.DataFrame())
        if frame is None or frame.empty:
            return []
        frame = frame.head(limit).copy()
        # Convert pandas/numpy nulls into JSON nulls.
        frame = frame.astype(object).where(pd.notna(frame), None)
        return frame.to_dict(orient="records")

    context = {
        "product": {},
        "personas": records_for("personas"),
        "interviews": records_for("interviews"),
        "product_evaluations": records_for("tests"),
        "journeys": records_for("journeys"),
    }

    if product is not None:
        product_fields = [
            "product_name", "product_description", "feature_name",
            "feature_description", "pricing", "target_audience",
            "testing_objective"
        ]
        for field in product_fields:
            value = product.get(field)
            if value is not None and not (isinstance(value, float) and pd.isna(value)):
                context["product"][field] = value

    serialized = json.dumps(context, ensure_ascii=False, default=str)
    # Keep the request within a practical local-model context size.
    # Do not silently cut a transcript in the middle; reduce rows by category.
    if len(serialized) > 26000:
        for category in ("journeys", "product_evaluations", "interviews", "personas"):
            while len(serialized) > 26000 and len(context[category]) > 1:
                context[category].pop()
                serialized = json.dumps(context, ensure_ascii=False, default=str)

    return serialized


def ask_research_ai(question, research_context):
    """
    Ask Ollama for an evidence-based Markdown analysis.
    Plain-text output is intentional: JSON-constrained generation often
    causes smaller models to return shallow extraction lists.
    """
    if not question or not question.strip():
        raise ValueError("Please enter a research question.")

    system_prompt = """
You are a senior product research analyst. You analyse the supplied
synthetic-user research dataset and write useful, evidence-led product
research reports.

STRICT EVIDENCE RULES
- Use only facts present in the supplied research data.
- These are AI-generated synthetic personas and simulated responses,
  not real customer observations. Never describe them as real users.
- Never invent quotes, scores, counts, motivations, demographics or events.
- When explaining a possible reason that is not explicitly stated, label it
  clearly as an interpretation or hypothesis.
- Name the persona(s) supporting each important finding.
- If the data does not contain enough evidence, say so directly.
- Do not claim something is common or frequent unless the records support it.
- Distinguish repeated patterns from one-person observations and conflicting
  opinions.

ANALYSIS EXPECTATIONS
Answer the exact question, not a generic product-research question.
Go beyond listing feedback. Explain what the feedback means, why it may
matter, its likely user-experience impact, and what the product team can do.
Compare personas when relevant. Connect interview answers with evaluation
scores, pain points, recommendations and journey stages when the data allows.
Prioritise recommendations by user impact and explain the evidence behind
each priority.

OUTPUT
Return readable Markdown, not JSON.
Use a clear title and useful headings.
For each major finding, include:
1. Finding
2. Evidence (persona names and exact/paraphrased stored feedback)
3. Interpretation (clearly label hypotheses)
4. Product implication
5. Recommended action

Finish with a short section called "Limitations" describing what the
available synthetic research cannot establish. Be detailed enough to be
useful, but do not pad the answer or repeat points.
"""

    user_prompt = f"""
RESEARCH DATA FOR THE SELECTED PRODUCT AND RESEARCH RUN
The data below may contain persona profiles, complete interview transcripts,
evaluation observations and scores, and journey hypotheses. Inspect the
relevant records rather than relying only on summary fields.

{research_context}

RESEARCH QUESTION
{question.strip()}

Write a detailed, evidence-backed analysis that directly answers this
question. Do not return a bare list of problems. If the data only supports
a limited answer, explain exactly what is missing.
"""

    try:
        response = requests.post(
            OLLAMA_CHAT_URL,
            json={
                "model": OLLAMA_MODEL,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "stream": False,
                "options": {
                    "temperature": 0.35,
                    "num_ctx": 8192,
                    "num_predict": 1800,
                },
            },
            timeout=240,
        )
        response.raise_for_status()
        response_data = response.json()
        content = (
            response_data.get("message", {}).get("content", "")
            if isinstance(response_data, dict) else ""
        )

        if not isinstance(content, str) or not content.strip():
            raise RuntimeError(
                f"Ollama returned an empty answer. Raw response: {response_data}"
            )

        # Return a consistent shape for the existing conversation UI.
        return {
            "answer": content.strip(),
            "evidence": [],
            "unresolved": False,
            "unresolved_reason": "",
            "follow_up_questions": [],
        }

    except requests.exceptions.ConnectionError as exc:
        raise RuntimeError(
            "Cannot connect to Ollama at http://localhost:11434. "
            "Start Ollama and confirm the model is installed."
        ) from exc
    except requests.exceptions.Timeout as exc:
        raise RuntimeError(
            "Ollama took too long to respond. Try a shorter question or "
            "reduce the amount of research data in this run."
        ) from exc
    except requests.exceptions.HTTPError as exc:
        detail = response.text[:1200] if "response" in locals() else str(exc)
        raise RuntimeError(f"Ollama HTTP error: {detail}") from exc
    except (ValueError, KeyError) as exc:
        raise RuntimeError(f"Could not read Ollama's response: {exc}") from exc
    except Exception as exc:
        raise RuntimeError(f"AI questionnaire error: {exc}") from exc


def load_open_questions(research_run_id):
    """
    Load unresolved questions saved for this research run.
    """

    query_dir = Path(__file__).parent / "research_queries"
    query_dir.mkdir(exist_ok=True)

    query_file = query_dir / f"run_{research_run_id}.json"

    if not query_file.exists():
        return []

    try:
        return json.loads(query_file.read_text(encoding="utf-8"))
    except Exception:
        return []


def save_open_question(research_run_id, question, reason):
    """
    Persist an unresolved question for later research integration.
    """

    query_dir = Path(__file__).parent / "research_queries"
    query_dir.mkdir(exist_ok=True)

    query_file = query_dir / f"run_{research_run_id}.json"

    questions = load_open_questions(research_run_id)

    # Avoid saving duplicate questions.
    if any(
        item.get("question", "").strip().lower() == question.strip().lower()
        for item in questions
    ):
        return False

    questions.append({
        "question": question,
        "reason": reason,
        "status": "open",
        "created_at": datetime.now().isoformat(timespec="seconds")
    })

    query_file.write_text(
        json.dumps(questions, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )

    return True


def render_ai_questionnaire(data, product, research_run_id):
    st.markdown(
        '<div class="eyebrow">RESEARCH WORKSPACE / AI QUESTIONNAIRE</div>',
        unsafe_allow_html=True
    )

    st.title("AI Research Q&A")

    st.markdown(
        '<div class="page-subtitle">'
        'Ask questions about your synthetic users and discover insights '
        'hidden in their feedback.'
        '</div>',
        unsafe_allow_html=True
    )

    st.info(
        "The AI uses only the selected research run. "
        "Its answers are based on synthetic research data, "
        "not real customer observations."
    )

    if (
        data["personas"].empty
        and data["interviews"].empty
        and data["tests"].empty
        and data["journeys"].empty
    ):
        st.warning("This research run does not contain enough data to query.")
        return

    research_context = build_research_context(data, product)

    # Suggested questions
    st.subheader("Suggested questions")

    suggestions = [
        "What are the biggest problems faced by the personas?",
        "Why are some personas hesitant to use this feature?",
        "What improvements are suggested most frequently?",
        "Which usability issues appear across multiple personas?",
        "What are the main reasons for potential user drop-off?",
        "What do personas think about the product pricing?",
        "What should the product team prioritize next?"
    ]

    selected_question = st.selectbox(
        "Choose a suggested question",
        ["Choose a question..."] + suggestions,
        key=f"suggested_question_{research_run_id}"
    )

    if st.button(
        "Use suggested question",
        key=f"use_suggestion_{research_run_id}"
    ):
        if selected_question != "Choose a question...":
            st.session_state[
                f"research_question_{research_run_id}"
            ] = selected_question
            st.rerun()

    st.divider()

    # Question input
    st.subheader("Ask your own question")

    question_key = f"research_question_{research_run_id}"

    with st.form(
        f"research_qa_form_{research_run_id}",
        clear_on_submit=True
    ):
        question = st.text_area(
            "What would you like to understand?",
            value=st.session_state.get(question_key, ""),
            placeholder=(
                "Example: Why does Persona 2 distrust the checkout process?"
            ),
            height=100
        )

        submitted = st.form_submit_button(
            "Ask AI Research Analyst",
            type="primary",
            use_container_width=True
        )

    if submitted:
        if not question.strip():
            st.warning("Please enter a question.")
        else:
            try:
                with st.spinner(
                    "Analyzing persona feedback with your local AI model..."
                ):
                    result = ask_research_ai(
                        question.strip(),
                        research_context
                    )

                st.session_state.setdefault(
                    f"qa_history_{research_run_id}", []
                )

                st.session_state[
                    f"qa_history_{research_run_id}"
                ].append({
                    "question": question.strip(),
                    "result": result
                })

                st.session_state[question_key] = ""
                st.rerun()

            except Exception as exc:
                st.error(str(exc))

    # Display conversation
    history = st.session_state.get(
        f"qa_history_{research_run_id}", []
    )

    if history:
        st.divider()
        st.subheader("Research conversation")

        for index, item in enumerate(history):
            result = item["result"]

            with st.container(border=True):
                st.markdown("**Your question**")
                st.write(item["question"])

                st.markdown("**AI research analysis**")
                st.markdown(result.get("answer") or "The model returned an empty answer.")

                evidence = result.get("evidence", [])

                if evidence:
                    st.markdown("**Supporting research evidence**")
                    for point in evidence:
                        st.markdown(f"- {point}")

                follow_ups = result.get("follow_up_questions", [])

                if follow_ups:
                    st.markdown("**Suggested follow-up questions**")
                    for follow_up in follow_ups:
                        st.markdown(f"- {follow_up}")

                if result.get("unresolved"):
                    st.warning(
                        result.get(
                            "unresolved_reason",
                            "The current research data cannot answer this fully."
                        )
                    )

                    if st.button(
                        "Save as an open research question",
                        key=f"save_query_{research_run_id}_{index}"
                    ):
                        saved = save_open_question(
                            research_run_id,
                            item["question"],
                            result.get("unresolved_reason", "")
                        )

                        if saved:
                            st.success("Question saved for future research.")
                        else:
                            st.info("This question is already saved.")

    # Persistent open questions
    st.divider()
    st.subheader("Open research questions")

    open_questions = load_open_questions(research_run_id)

    if not open_questions:
        st.caption(
            "No unresolved questions have been saved for this research run."
        )
    else:
        st.caption(
            f"{len(open_questions)} question(s) waiting for further research."
        )

        for index, item in enumerate(open_questions):
            with st.expander(
                f"Question {index + 1} · {item.get('status', 'open').title()}"
            ):
                st.write(item.get("question", ""))
                st.caption(item.get("reason", "No additional reason recorded."))
                st.caption(
                    f"Created: {item.get('created_at', 'Unknown')}"
                )


def render_reports(product: pd.Series, data: dict[str, pd.DataFrame]) -> None:
    st.markdown('<div class="eyebrow">RESEARCH WORKSPACE / EXPORT</div>', unsafe_allow_html=True)
    st.title("Research data export")
    st.markdown('<div class="page-subtitle">Download the records currently stored for the selected product.</div>', unsafe_allow_html=True)
    st.info("This export contains AI-generated synthetic research outputs. It is not a report of observed customer behaviour.")
    payload = {
        "product": product.to_dict(),
        "synthetic_data": True,
        "personas": data["personas"].to_dict(orient="records"),
        "interviews": data["interviews"].to_dict(orient="records"),
        "product_evaluations": data["tests"].to_dict(orient="records"),
        "journey_hypotheses": data["journeys"].to_dict(orient="records"),
    }
    st.download_button(
        "Download research data (JSON)",
        data=json.dumps(payload, ensure_ascii=False, indent=2, default=str),
        file_name="synthetic_research_export.json",
        mime="application/json",
        type="primary",
    )
    for key, label in [("personas", "Personas"), ("interviews", "Interviews"),
                       ("tests", "Product evaluations"), ("journeys", "Journey hypotheses")]:
        with st.expander(f"Preview {label.lower()} ({len(data[key])})"):
            st.dataframe(data[key], use_container_width=True, hide_index=True)

# -----------------------------------------------------------------------------
# Main application
# -----------------------------------------------------------------------------

def render_new_research(products: pd.DataFrame) -> None:
    st.markdown('<div class="eyebrow">RESEARCH WORKSPACE / NEW STUDY</div>', unsafe_allow_html=True)
    st.title("Start new research")
    st.markdown('<div class="page-subtitle">Define a product and feature, then run the synthetic research pipeline.</div>', unsafe_allow_html=True)
    st.info("Phase 1 generates AI-based personas, interview responses, simulated product evaluations and journey hypotheses. It does not browse a live website or observe real users.")

    existing = ["Enter a new product"]
    if not products.empty:
        existing += [f"{r.product_name} · {r.feature_name} (#{int(r.id)})" for r in products.itertuples()]
    choice = st.selectbox("Start from", existing, key="new_research_product_choice")
    selected = None
    if choice != "Enter a new product":
        selected_id = int(choice.rsplit("(#", 1)[1].rstrip(")"))
        selected = products.loc[products["id"] == selected_id].iloc[0]

    def default(field: str, fallback: str = "") -> str:
        if selected is not None:
            value = selected.get(field, fallback)
            return "" if pd.isna(value) else str(value)
        return fallback

    default_audience = ["College Students", "Working Professionals", "Business Owners"]
    if selected is not None:
        parsed = safe_json(selected.get("target_audience"))
        if isinstance(parsed, list) and parsed:
            default_audience = parsed
    elif (Path(__file__).parent / "product_details.json").exists():
        try:
            starter = json.loads((Path(__file__).parent / "product_details.json").read_text(encoding="utf-8"))
            default_audience = starter.get("target_audience", default_audience)
        except Exception:
            pass

    with st.form("new_research_form"):
        st.subheader("Product information")
        c1, c2 = st.columns(2)
        with c1:
            product_name = st.text_input("Product name *", value=default("product_name", "E-commerce Application"))
            feature_name = st.text_input("Feature name *", value=default("feature_name", "Express Checkout"))
            pricing = st.text_input("Pricing", value=default("pricing", ""))
        with c2:
            run_name = st.text_input("Research run name", value="Product research study")
            num_personas = st.number_input("Number of synthetic users", min_value=1, max_value=50, value=2, step=1)
            start_index = st.number_input("Persona archetype start index", min_value=1, value=1, step=1)
        product_description = st.text_area("Product description", value=default("product_description", ""), height=90)
        feature_description = st.text_area("Feature description", value=default("feature_description", ""), height=90)
        audience_text = st.text_area("Target audience (one group per line)", value="\n".join(default_audience), height=90)
        testing_objective = st.text_area("Research / testing objective", value=default("testing_objective", "Evaluate usability, convenience, trust and user acceptance."), height=90)
        submitted = st.form_submit_button("Run synthetic research", type="primary", use_container_width=True)

    if submitted:
        product = {
            "product_name": product_name.strip(),
            "product_description": product_description.strip(),
            "target_audience": [x.strip() for x in audience_text.splitlines() if x.strip()],
            "feature_name": feature_name.strip(),
            "feature_description": feature_description.strip(),
            "pricing": pricing.strip(),
            "testing_objective": testing_objective.strip(),
        }
        if not product["product_name"] or not product["feature_name"]:
            st.error("Product name and feature name are required.")
            return
        if not product["target_audience"]:
            st.error("Enter at least one target-audience group.")
            return
        try:
            from research_runner import run_research
            with st.spinner("Running the synthetic research pipeline. This may take several minutes depending on your local models..."):
                result = run_research(
                    product=product,
                    num_personas=int(num_personas),
                    start_index=int(start_index),
                    run_name=run_name.strip() or None,
                )
            st.cache_data.clear()
            st.success(f"Research run #{result['research_run_id']} completed successfully.")
            st.write(f"**Saved output:** `{result['output_dir']}`")
            summary = result.get("analytics", {})
            overview = summary.get("overview", {})
            a, b, c, d = st.columns(4)
            a.metric("Synthetic users", overview.get("total_personas", 0))
            b.metric("Interviews", overview.get("completed_interviews", 0))
            c.metric("Evaluations", overview.get("completed_product_tests", 0))
            d.metric("Journeys", overview.get("generated_journeys", 0))
            st.json(summary.get("average_scores_out_of_5", {}))
            st.caption("These are model-generated synthetic outputs, not measured results from real customers.")
        except Exception as exc:
            st.error(f"Research run failed: {exc}")
            st.exception(exc)


def main() -> None:
    init_db()
    with st.sidebar:
        st.markdown("<div style='font-size:1.55rem;font-weight:800;font-family:Manrope;color:#fff'>◈ Synthetic User Lab</div>", unsafe_allow_html=True)
        st.caption("AI-powered product research")
        st.divider()
        page = st.radio(
            "WORKSPACE",
            [
            "Overview",
            "New research",
            "Synthetic users",
            "Interviews",
            "Product evaluations",
            "Journey hypotheses",
            "AI Research Q&A",
            "Research analytics",
            "Reports"
        ],
            label_visibility="visible",
        )
        st.divider()
        st.markdown("**DATA SOURCE**")
        st.caption(f"SQLite · {DB_PATH.name}")
        if st.button("↻ Sync legacy agent JSON", use_container_width=True):
            try:
                count = ingest_from_json_dir()
                st.cache_data.clear()
                st.success(f"Sync completed. {count} records processed.")
                st.rerun()
            except Exception as exc:
                st.error(f"Could not sync JSON outputs: {exc}")
        st.caption("Legacy sync imports root-level JSON outputs. New studies should be started from New research.")

    try:
        products = load_products()
    except Exception as exc:
        st.error(f"Could not load the database: {exc}")
        st.info("Check that db_manager.py and synthetic_feedback.db are in the project directory.")
        return

    if page == "New research":
        render_new_research(products)
        return

    if products.empty:
        st.title("Welcome to Synthetic User Lab")
        st.info("No product records yet. Open **New research** to create your first study.")
        return

    product_options = {
        f"{row.get('product_name', 'Product')} · {row.get('feature_name', 'Feature')} (#{row['id']})": int(row["id"])
        for _, row in products.iterrows()
    }
    with st.sidebar:
        selected_label = st.selectbox("SELECT PRODUCT", list(product_options.keys()))
    product_id = product_options[selected_label]
    product = products.loc[products["id"] == product_id].iloc[0]

    runs = get_research_runs(product_id=product_id)
    if not runs:
        st.title(str(product.get("product_name", "Product research")))
        st.info("No research runs exist for this product. Start one from **New research**.")
        return
    run_labels = {
        f"#{r['id']} · {r['run_name']} · {r['status']} · {r['created_at']}": int(r["id"])
        for r in runs
    }
    with st.sidebar:
        selected_run_label = st.selectbox("SELECT RESEARCH RUN", list(run_labels.keys()))
    research_run_id = run_labels[selected_run_label]
    selected_run = next(r for r in runs if int(r["id"]) == research_run_id)

    try:
        data = load_product_data(product_id, research_run_id)
    except Exception as exc:
        st.error(f"Could not load this research run: {exc}")
        return

    st.sidebar.caption(f"Run status: {selected_run['status']}")
    with st.sidebar:
        st.divider()
        pdf_bytes = generate_pdf_report(
            product_row=product,
            personas_df=data["personas"],
            tests_df=data["tests"],
            interviews_df=data["interviews"],
            journeys_df=data["journeys"],
        )
        st.download_button(
            label="📄 Download PDF Report",
            data=pdf_bytes,
            file_name=f"{str(product.get('product_name', 'report')).replace(' ', '_')}_report.pdf",
            mime="application/pdf",
            use_container_width=True,
        )
    if selected_run["status"] != "completed":
        st.warning(f"This research run is currently marked **{selected_run['status']}**. Some outputs may be incomplete.")

    if page == "Overview":
        render_overview(
        product, data,
        data["personas"],
        data["interviews"],
        data["tests"],
        data["journeys"]    
    )

    elif page == "Synthetic users":
        render_personas(data["personas"])

    elif page == "Interviews":
        render_interviews(data["interviews"])

    elif page == "Product evaluations":
        render_product_testing(data["tests"])

    elif page == "Journey hypotheses":
        render_journeys(data["journeys"])

    elif page == "AI Research Q&A":
        render_ai_questionnaire(
            data,
            product,
            research_run_id
        )

    elif page == "Research analytics":
        render_research_analytics(product, data)

    elif page == "Reports":
        render_reports(product, data)


if __name__ == "__main__":
    main()
