import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_PATH = Path(__file__).parent / "synthetic_feedback.db"


def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path = DB_PATH) -> None:
    """Create all tables if they do not exist."""
    with get_connection(db_path) as conn:
        conn.executescript(
            """
            PRAGMA foreign_keys = ON;

            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_name TEXT NOT NULL,
                product_description TEXT,
                feature_name TEXT NOT NULL,
                feature_description TEXT,
                pricing TEXT,
                testing_objective TEXT,
                target_audience TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(product_name, feature_name)
            );

            CREATE TABLE IF NOT EXISTS personas (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                user_id TEXT,
                name TEXT NOT NULL,
                occupation TEXT,
                age INTEGER,
                location_tier TEXT,
                budget_tier TEXT,
                tech_savviness TEXT,
                decision_style TEXT,
                speaking_tone TEXT,
                initial_mindset TEXT,
                product_relevance TEXT,
                feature_expectations TEXT,
                interests TEXT,
                dealbreakers TEXT,
                product_needs TEXT,
                likely_concerns TEXT,
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE,
                UNIQUE(product_id, name)
            );

            CREATE TABLE IF NOT EXISTS interviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                persona_name TEXT NOT NULL,
                pricing_reaction TEXT,
                feature_acceptance TEXT,
                overall_summary TEXT,
                main_needs TEXT,
                positive_expectations TEXT,
                concerns TEXT,
                suggested_improvements TEXT,
                transcript TEXT,
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE,
                UNIQUE(product_id, persona_name)
            );

            CREATE TABLE IF NOT EXISTS product_tests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                persona_name TEXT NOT NULL,
                task TEXT,
                expected_outcome TEXT,
                simulated_observation TEXT,
                usability_score REAL,
                ease_of_use_score REAL,
                trust_score REAL,
                value_for_money_score REAL,
                task_success TEXT,
                pain_points TEXT,
                positive_points TEXT,
                recommendations TEXT,
                tester_summary TEXT,
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE,
                UNIQUE(product_id, persona_name)
            );

            CREATE TABLE IF NOT EXISTS user_journeys (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                persona_name TEXT NOT NULL,
                overall_experience TEXT,
                drop_off_risk TEXT,
                most_important_improvement TEXT,
                stages TEXT,
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE,
                UNIQUE(product_id, persona_name)
            );

            CREATE TABLE IF NOT EXISTS analytics_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER NOT NULL,
                total_personas INTEGER,
                completed_interviews INTEGER,
                completed_product_tests INTEGER,
                generated_journeys INTEGER,
                avg_usability REAL,
                avg_ease_of_use REAL,
                avg_trust REAL,
                avg_value_for_money REAL,
                raw_json TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
            );
            """
        )


def _load_json(path: Path) -> Optional[Any]:
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def ingest_from_json_dir(base_dir: Path = Path(__file__).parent, db_path: Path = DB_PATH) -> int:
    """Ingest all agent JSON outputs in base_dir into SQLite. Returns product_id."""
    init_db(db_path)

    product_data = _load_json(base_dir / "product_details.json") or {}
    personas_data = _load_json(base_dir / "generated_personas.json") or []
    interviews_data = _load_json(base_dir / "interview_responses.json") or {}
    testing_data = _load_json(base_dir / "product_testing_results.json") or {}
    journeys_data = _load_json(base_dir / "user_journeys.json") or {}
    analytics_data = _load_json(base_dir / "analytics_results.json") or {}

    product_name = product_data.get("product_name") or analytics_data.get("product") or "Unknown Product"
    feature_name = product_data.get("feature_name") or analytics_data.get("feature") or "Default Feature"

    with get_connection(db_path) as conn:
        cur = conn.cursor()

        # Upsert product
        cur.execute(
            """
            INSERT INTO products (
                product_name, product_description, feature_name,
                feature_description, pricing, testing_objective, target_audience
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(product_name, feature_name) DO UPDATE SET
                product_description=excluded.product_description,
                feature_description=excluded.feature_description,
                pricing=excluded.pricing,
                testing_objective=excluded.testing_objective,
                target_audience=excluded.target_audience
            """,
            (
                product_name,
                product_data.get("product_description", ""),
                feature_name,
                product_data.get("feature_description", ""),
                product_data.get("pricing", ""),
                product_data.get("testing_objective", ""),
                json.dumps(product_data.get("target_audience", [])),
            ),
        )
        cur.execute(
            "SELECT id FROM products WHERE product_name = ? AND feature_name = ?",
            (product_name, feature_name),
        )
        product_id = cur.fetchone()["id"]

        # Ingest personas
        for p in personas_data:
            cur.execute(
                """
                INSERT INTO personas (
                    product_id, user_id, name, occupation, age, location_tier,
                    budget_tier, tech_savviness, decision_style, speaking_tone,
                    initial_mindset, product_relevance, feature_expectations,
                    interests, dealbreakers, product_needs, likely_concerns
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(product_id, name) DO UPDATE SET
                    user_id=excluded.user_id,
                    occupation=excluded.occupation,
                    age=excluded.age,
                    location_tier=excluded.location_tier,
                    budget_tier=excluded.budget_tier,
                    tech_savviness=excluded.tech_savviness,
                    decision_style=excluded.decision_style,
                    speaking_tone=excluded.speaking_tone,
                    initial_mindset=excluded.initial_mindset,
                    product_relevance=excluded.product_relevance,
                    feature_expectations=excluded.feature_expectations,
                    interests=excluded.interests,
                    dealbreakers=excluded.dealbreakers,
                    product_needs=excluded.product_needs,
                    likely_concerns=excluded.likely_concerns
                """,
                (
                    product_id,
                    p.get("user_id", ""),
                    p.get("name", "Unknown"),
                    p.get("occupation", ""),
                    p.get("age"),
                    p.get("location_tier", ""),
                    p.get("budget_tier", ""),
                    p.get("tech_savviness", ""),
                    p.get("decision_style", ""),
                    p.get("speaking_tone", ""),
                    p.get("initial_mindset", ""),
                    p.get("product_relevance", ""),
                    p.get("feature_expectations", ""),
                    json.dumps(p.get("interests", [])),
                    json.dumps(p.get("dealbreakers", [])),
                    json.dumps(p.get("product_needs", [])),
                    json.dumps(p.get("likely_concerns", [])),
                ),
            )

        # Ingest interviews
        for iv in interviews_data.get("interviews", []):
            summary = iv.get("summary", {})
            cur.execute(
                """
                INSERT INTO interviews (
                    product_id, persona_name, pricing_reaction, feature_acceptance,
                    overall_summary, main_needs, positive_expectations, concerns,
                    suggested_improvements, transcript
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(product_id, persona_name) DO UPDATE SET
                    pricing_reaction=excluded.pricing_reaction,
                    feature_acceptance=excluded.feature_acceptance,
                    overall_summary=excluded.overall_summary,
                    main_needs=excluded.main_needs,
                    positive_expectations=excluded.positive_expectations,
                    concerns=excluded.concerns,
                    suggested_improvements=excluded.suggested_improvements,
                    transcript=excluded.transcript
                """,
                (
                    product_id,
                    iv.get("persona_name") or iv.get("persona_id", "Unknown"),
                    summary.get("pricing_reaction", "unknown"),
                    summary.get("feature_acceptance", "unknown"),
                    summary.get("overall_summary", ""),
                    json.dumps(summary.get("main_needs", [])),
                    json.dumps(summary.get("positive_expectations", [])),
                    json.dumps(summary.get("concerns", [])),
                    json.dumps(summary.get("suggested_improvements", [])),
                    json.dumps(iv.get("transcript", [])),
                ),
            )

        # Ingest product tests
        for pt in testing_data.get("testing_results", []):
            cur.execute(
                """
                INSERT INTO product_tests (
                    product_id, persona_name, task, expected_outcome,
                    simulated_observation, usability_score, ease_of_use_score,
                    trust_score, value_for_money_score, task_success,
                    pain_points, positive_points, recommendations, tester_summary
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(product_id, persona_name) DO UPDATE SET
                    task=excluded.task,
                    expected_outcome=excluded.expected_outcome,
                    simulated_observation=excluded.simulated_observation,
                    usability_score=excluded.usability_score,
                    ease_of_use_score=excluded.ease_of_use_score,
                    trust_score=excluded.trust_score,
                    value_for_money_score=excluded.value_for_money_score,
                    task_success=excluded.task_success,
                    pain_points=excluded.pain_points,
                    positive_points=excluded.positive_points,
                    recommendations=excluded.recommendations,
                    tester_summary=excluded.tester_summary
                """,
                (
                    product_id,
                    pt.get("persona_name") or pt.get("persona_id", "Unknown"),
                    pt.get("task", ""),
                    pt.get("expected_outcome", ""),
                    pt.get("simulated_observation", ""),
                    pt.get("usability_score"),
                    pt.get("ease_of_use_score"),
                    pt.get("trust_score"),
                    pt.get("value_for_money_score"),
                    pt.get("task_success", "unknown"),
                    json.dumps(pt.get("pain_points", [])),
                    json.dumps(pt.get("positive_points", [])),
                    json.dumps(pt.get("recommendations", [])),
                    pt.get("tester_summary", ""),
                ),
            )

        # Ingest user journeys
        for uj in journeys_data.get("journeys", []):
            cur.execute(
                """
                INSERT INTO user_journeys (
                    product_id, persona_name, overall_experience,
                    drop_off_risk, most_important_improvement, stages
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(product_id, persona_name) DO UPDATE SET
                    overall_experience=excluded.overall_experience,
                    drop_off_risk=excluded.drop_off_risk,
                    most_important_improvement=excluded.most_important_improvement,
                    stages=excluded.stages
                """,
                (
                    product_id,
                    uj.get("persona_name") or uj.get("persona_id", "Unknown"),
                    uj.get("overall_experience", ""),
                    uj.get("drop_off_risk", "unknown"),
                    uj.get("most_important_improvement", ""),
                    json.dumps(uj.get("stages", [])),
                ),
            )

        # Ingest analytics summary
        if analytics_data:
            overview = analytics_data.get("overview", {})
            scores = analytics_data.get("average_scores_out_of_5", {})
            cur.execute("DELETE FROM analytics_runs WHERE product_id = ?", (product_id,))
            cur.execute(
                """
                INSERT INTO analytics_runs (
                    product_id, total_personas, completed_interviews,
                    completed_product_tests, generated_journeys,
                    avg_usability, avg_ease_of_use, avg_trust,
                    avg_value_for_money, raw_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    product_id,
                    overview.get("total_personas", 0),
                    overview.get("completed_interviews", 0),
                    overview.get("completed_product_tests", 0),
                    overview.get("generated_journeys", 0),
                    scores.get("usability"),
                    scores.get("ease_of_use"),
                    scores.get("trust"),
                    scores.get("value_for_money"),
                    json.dumps(analytics_data),
                ),
            )

        conn.commit()
    return product_id


if __name__ == "__main__":
    pid = ingest_from_json_dir()
    print(f"Successfully ingested data into {DB_PATH} (product_id={pid})")
