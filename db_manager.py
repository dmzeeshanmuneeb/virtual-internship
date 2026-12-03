"""Database layer for the Synthetic User Research platform.

Features
--------
- Keeps the existing product and research data.
- Adds research runs so repeated studies of the same product do not overwrite
  earlier personas, interviews, product tests, journeys, or analytics.
- Keeps the original ingest_from_json_dir() call working.

For a new study, call create_research_run(product_id, ...) and then pass the
returned ID to ingest_from_json_dir(..., research_run_id=run_id).
"""

import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

DB_PATH = Path(__file__).parent / "synthetic_feedback.db"


# ---------------------------------------------------------------------------
# Connections and small helpers
# ---------------------------------------------------------------------------
def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table_name,),
    ).fetchone()
    return row is not None


def _columns(conn: sqlite3.Connection, table_name: str) -> set:
    if not _table_exists(conn, table_name):
        return set()
    return {row["name"] for row in conn.execute(f'PRAGMA table_info("{table_name}")')}


def _load_json(path: Path) -> Optional[Any]:
    if not path.exists():
        return None
    with open(path, "r", encoding="utf-8") as file:
        return json.load(file)


def _json(value: Any) -> str:
    return json.dumps(value if value is not None else [], ensure_ascii=False)


def _create_core_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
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

        CREATE TABLE IF NOT EXISTS research_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_uid TEXT NOT NULL UNIQUE,
            product_id INTEGER NOT NULL,
            run_name TEXT NOT NULL DEFAULT 'Research run',
            status TEXT NOT NULL DEFAULT 'created',
            source TEXT NOT NULL DEFAULT 'application',
            config_json TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            completed_at TIMESTAMP,
            FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
        );
        """
    )


def _migrate_research_tables(conn: sqlite3.Connection) -> None:
    """Rebuild old tables with run-scoped uniqueness, preserving row IDs."""
    definitions = {
        "personas": {
            "create": """CREATE TABLE personas_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                research_run_id INTEGER NOT NULL,
                product_id INTEGER NOT NULL,
                user_id TEXT, name TEXT NOT NULL, occupation TEXT, age INTEGER,
                location_tier TEXT, budget_tier TEXT, tech_savviness TEXT,
                decision_style TEXT, speaking_tone TEXT, initial_mindset TEXT,
                product_relevance TEXT, feature_expectations TEXT, interests TEXT,
                dealbreakers TEXT, product_needs TEXT, likely_concerns TEXT,
                FOREIGN KEY (research_run_id) REFERENCES research_runs(id) ON DELETE CASCADE,
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE,
                UNIQUE(research_run_id, name)
            )""",
            "columns": ["id", "product_id", "user_id", "name", "occupation", "age", "location_tier", "budget_tier", "tech_savviness", "decision_style", "speaking_tone", "initial_mindset", "product_relevance", "feature_expectations", "interests", "dealbreakers", "product_needs", "likely_concerns"],
        },
        "interviews": {
            "create": """CREATE TABLE interviews_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                research_run_id INTEGER NOT NULL, product_id INTEGER NOT NULL,
                persona_name TEXT NOT NULL, pricing_reaction TEXT,
                feature_acceptance TEXT, overall_summary TEXT, main_needs TEXT,
                positive_expectations TEXT, concerns TEXT, suggested_improvements TEXT,
                transcript TEXT,
                FOREIGN KEY (research_run_id) REFERENCES research_runs(id) ON DELETE CASCADE,
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE,
                UNIQUE(research_run_id, persona_name)
            )""",
            "columns": ["id", "product_id", "persona_name", "pricing_reaction", "feature_acceptance", "overall_summary", "main_needs", "positive_expectations", "concerns", "suggested_improvements", "transcript"],
        },
        "product_tests": {
            "create": """CREATE TABLE product_tests_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                research_run_id INTEGER NOT NULL, product_id INTEGER NOT NULL,
                persona_name TEXT NOT NULL, task TEXT, expected_outcome TEXT,
                simulated_observation TEXT, usability_score REAL,
                ease_of_use_score REAL, trust_score REAL, value_for_money_score REAL,
                task_success TEXT, pain_points TEXT, positive_points TEXT,
                recommendations TEXT, tester_summary TEXT,
                FOREIGN KEY (research_run_id) REFERENCES research_runs(id) ON DELETE CASCADE,
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE,
                UNIQUE(research_run_id, persona_name)
            )""",
            "columns": ["id", "product_id", "persona_name", "task", "expected_outcome", "simulated_observation", "usability_score", "ease_of_use_score", "trust_score", "value_for_money_score", "task_success", "pain_points", "positive_points", "recommendations", "tester_summary"],
        },
        "user_journeys": {
            "create": """CREATE TABLE user_journeys_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                research_run_id INTEGER NOT NULL, product_id INTEGER NOT NULL,
                persona_name TEXT NOT NULL, overall_experience TEXT,
                drop_off_risk TEXT, most_important_improvement TEXT, stages TEXT,
                FOREIGN KEY (research_run_id) REFERENCES research_runs(id) ON DELETE CASCADE,
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE,
                UNIQUE(research_run_id, persona_name)
            )""",
            "columns": ["id", "product_id", "persona_name", "overall_experience", "drop_off_risk", "most_important_improvement", "stages"],
        },
    }

    # A legacy run groups the records that existed before run history was added.
    legacy_run_ids: Dict[int, int] = {}
    for product in conn.execute("SELECT id FROM products").fetchall():
        product_id = product["id"]
        row = conn.execute(
            "SELECT id FROM research_runs WHERE product_id=? AND source='legacy_migration' ORDER BY id LIMIT 1",
            (product_id,),
        ).fetchone()
        if row:
            legacy_run_ids[product_id] = row["id"]
        else:
            cur = conn.execute(
                "INSERT INTO research_runs (run_uid, product_id, run_name, status, source) VALUES (?, ?, ?, ?, ?)",
                (str(uuid.uuid4()), product_id, "Existing data (before run history)", "completed", "legacy_migration"),
            )
            legacy_run_ids[product_id] = cur.lastrowid

    for table, spec in definitions.items():
        if not _table_exists(conn, table):
            conn.execute(spec["create"].replace(f"{table}_new", table))
            continue
        if "research_run_id" in _columns(conn, table):
            continue

        conn.execute(f'DROP TABLE IF EXISTS "{table}_new"')
        conn.execute(spec["create"])
        old_columns = _columns(conn, table)
        common = [column for column in spec["columns"] if column in old_columns]
        select_columns = ", ".join(f'"{column}"' for column in common)
        rows = conn.execute(f'SELECT {select_columns} FROM "{table}"').fetchall()
        for row in rows:
            values = dict(row)
            product_id = values["product_id"]
            target_columns = ["research_run_id"] + common
            target_values = [legacy_run_ids[product_id]] + [values[c] for c in common]
            placeholders = ", ".join("?" for _ in target_columns)
            conn.execute(
                f'INSERT INTO "{table}_new" ({", ".join(target_columns)}) VALUES ({placeholders})',
                target_values,
            )
        conn.execute(f'DROP TABLE "{table}"')
        conn.execute(f'ALTER TABLE "{table}_new" RENAME TO "{table}"')

    # Analytics is append-only. Its existing rows are retained and assigned to
    # the legacy run for their product.
    if not _table_exists(conn, "analytics_runs"):
        conn.execute(
            """CREATE TABLE analytics_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                research_run_id INTEGER NOT NULL, product_id INTEGER NOT NULL,
                total_personas INTEGER, completed_interviews INTEGER,
                completed_product_tests INTEGER, generated_journeys INTEGER,
                avg_usability REAL, avg_ease_of_use REAL, avg_trust REAL,
                avg_value_for_money REAL, raw_json TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (research_run_id) REFERENCES research_runs(id) ON DELETE CASCADE,
                FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE
            )"""
        )
    elif "research_run_id" not in _columns(conn, "analytics_runs"):
        conn.execute("ALTER TABLE analytics_runs ADD COLUMN research_run_id INTEGER")
        for product_id, run_id in legacy_run_ids.items():
            conn.execute(
                "UPDATE analytics_runs SET research_run_id=? WHERE product_id=? AND research_run_id IS NULL",
                (run_id, product_id),
            )

    conn.execute("CREATE INDEX IF NOT EXISTS idx_runs_product ON research_runs(product_id, created_at)")
    for table in ("personas", "interviews", "product_tests", "user_journeys", "analytics_runs"):
        conn.execute(f"CREATE INDEX IF NOT EXISTS idx_{table}_run ON {table}(research_run_id)")


def init_db(db_path: Path = DB_PATH) -> None:
    """Create tables and safely migrate an existing pre-run-history database."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    # Must be disabled before beginning the migration transaction because some
    # tables are rebuilt. It is re-enabled after commit.
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("BEGIN")
        _create_core_tables(conn)
        _migrate_research_tables(conn)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Research-run API
# ---------------------------------------------------------------------------
def create_research_run(
    product_id: int,
    run_name: str = "Research run",
    config: Optional[Dict[str, Any]] = None,
    db_path: Path = DB_PATH,
    source: str = "application",
) -> int:
    """Create a fresh run for a product and return its integer ID."""
    init_db(db_path)
    with get_connection(db_path) as conn:
        product = conn.execute("SELECT id FROM products WHERE id=?", (product_id,)).fetchone()
        if not product:
            raise ValueError(f"Product ID {product_id} does not exist")
        cur = conn.execute(
            """INSERT INTO research_runs (run_uid, product_id, run_name, status, source, config_json)
               VALUES (?, ?, ?, 'created', ?, ?)""",
            (str(uuid.uuid4()), product_id, run_name, source, json.dumps(config or {})),
        )
        return int(cur.lastrowid)


def get_research_runs(product_id: Optional[int] = None, db_path: Path = DB_PATH) -> List[Dict[str, Any]]:
    init_db(db_path)
    with get_connection(db_path) as conn:
        if product_id is None:
            rows = conn.execute(
                """SELECT r.*, p.product_name, p.feature_name FROM research_runs r
                   JOIN products p ON p.id=r.product_id ORDER BY r.created_at DESC, r.id DESC"""
            ).fetchall()
        else:
            rows = conn.execute(
                """SELECT r.*, p.product_name, p.feature_name FROM research_runs r
                   JOIN products p ON p.id=r.product_id WHERE r.product_id=?
                   ORDER BY r.created_at DESC, r.id DESC""",
                (product_id,),
            ).fetchall()
        return [dict(row) for row in rows]


def update_research_run_status(
    research_run_id: int, status: str, db_path: Path = DB_PATH
) -> None:
    allowed = {"created", "running", "completed", "failed"}
    if status not in allowed:
        raise ValueError(f"status must be one of: {', '.join(sorted(allowed))}")
    init_db(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            "UPDATE research_runs SET status=?, completed_at=CASE WHEN ? IN ('completed','failed') THEN CURRENT_TIMESTAMP ELSE NULL END WHERE id=?",
            (status, status, research_run_id),
        )


def _resolve_run_id(conn: sqlite3.Connection, product_id: int, research_run_id: Optional[int]) -> int:
    if research_run_id is not None:
        row = conn.execute(
            "SELECT id FROM research_runs WHERE id=? AND product_id=?",
            (research_run_id, product_id),
        ).fetchone()
        if not row:
            raise ValueError("research_run_id does not belong to the selected product")
        return int(research_run_id)

    # Backwards-compatible sync: keep updating the same latest non-migration
    # run instead of creating a new run every time the dashboard syncs JSON.
    row = conn.execute(
        """SELECT id FROM research_runs WHERE product_id=? AND source!='legacy_migration'
           ORDER BY id DESC LIMIT 1""",
        (product_id,),
    ).fetchone()
    if row:
        return int(row["id"])
    cur = conn.execute(
        "INSERT INTO research_runs (run_uid, product_id, run_name, status, source) VALUES (?, ?, ?, ?, ?)",
        (str(uuid.uuid4()), product_id, "Imported JSON data", "completed", "json_sync"),
    )
    return int(cur.lastrowid)


# ---------------------------------------------------------------------------
# JSON ingestion
# ---------------------------------------------------------------------------
def ingest_from_json_dir(
    base_dir: Path = Path(__file__).parent,
    db_path: Path = DB_PATH,
    research_run_id: Optional[int] = None,
) -> int:
    """Ingest agent JSON files and return product_id.

    Pass a newly-created research_run_id for a separate historical run. If it
    is omitted, ingestion reuses the latest non-legacy run for compatibility
    with the existing dashboard's manual JSON-sync button.
    """
    init_db(db_path)
    base_dir = Path(base_dir)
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
        cur.execute(
            """INSERT INTO products (product_name, product_description, feature_name,
                   feature_description, pricing, testing_objective, target_audience)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(product_name, feature_name) DO UPDATE SET
                   product_description=excluded.product_description,
                   feature_description=excluded.feature_description,
                   pricing=excluded.pricing, testing_objective=excluded.testing_objective,
                   target_audience=excluded.target_audience""",
            (product_name, product_data.get("product_description", ""), feature_name,
             product_data.get("feature_description", ""), product_data.get("pricing", ""),
             product_data.get("testing_objective", ""), _json(product_data.get("target_audience", []))),
        )
        product_id = int(conn.execute(
            "SELECT id FROM products WHERE product_name=? AND feature_name=?",
            (product_name, feature_name),
        ).fetchone()["id"])
        run_id = _resolve_run_id(conn, product_id, research_run_id)

        for p in personas_data:
            cur.execute(
                """INSERT INTO personas (research_run_id, product_id, user_id, name, occupation, age,
                       location_tier, budget_tier, tech_savviness, decision_style, speaking_tone,
                       initial_mindset, product_relevance, feature_expectations, interests,
                       dealbreakers, product_needs, likely_concerns)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(research_run_id, name) DO UPDATE SET
                       user_id=excluded.user_id, occupation=excluded.occupation, age=excluded.age,
                       location_tier=excluded.location_tier, budget_tier=excluded.budget_tier,
                       tech_savviness=excluded.tech_savviness, decision_style=excluded.decision_style,
                       speaking_tone=excluded.speaking_tone, initial_mindset=excluded.initial_mindset,
                       product_relevance=excluded.product_relevance,
                       feature_expectations=excluded.feature_expectations, interests=excluded.interests,
                       dealbreakers=excluded.dealbreakers, product_needs=excluded.product_needs,
                       likely_concerns=excluded.likely_concerns""",
                (run_id, product_id, p.get("user_id", ""), p.get("name", "Unknown"),
                 p.get("occupation", ""), p.get("age"), p.get("location_tier", ""),
                 p.get("budget_tier", ""), p.get("tech_savviness", ""),
                 p.get("decision_style", ""), p.get("speaking_tone", ""),
                 p.get("initial_mindset", ""), p.get("product_relevance", ""),
                 p.get("feature_expectations", ""), _json(p.get("interests", [])),
                 _json(p.get("dealbreakers", [])), _json(p.get("product_needs", [])),
                 _json(p.get("likely_concerns", []))),
            )

        for iv in interviews_data.get("interviews", []):
            summary = iv.get("summary", {})
            cur.execute(
                """INSERT INTO interviews (research_run_id, product_id, persona_name, pricing_reaction,
                       feature_acceptance, overall_summary, main_needs, positive_expectations,
                       concerns, suggested_improvements, transcript)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(research_run_id, persona_name) DO UPDATE SET
                       pricing_reaction=excluded.pricing_reaction, feature_acceptance=excluded.feature_acceptance,
                       overall_summary=excluded.overall_summary, main_needs=excluded.main_needs,
                       positive_expectations=excluded.positive_expectations, concerns=excluded.concerns,
                       suggested_improvements=excluded.suggested_improvements, transcript=excluded.transcript""",
                (run_id, product_id, iv.get("persona_name") or iv.get("persona_id", "Unknown"),
                 summary.get("pricing_reaction", "unknown"), summary.get("feature_acceptance", "unknown"),
                 summary.get("overall_summary", ""), _json(summary.get("main_needs", [])),
                 _json(summary.get("positive_expectations", [])), _json(summary.get("concerns", [])),
                 _json(summary.get("suggested_improvements", [])), _json(iv.get("transcript", []))),
            )

        for pt in testing_data.get("testing_results", []):
            cur.execute(
                """INSERT INTO product_tests (research_run_id, product_id, persona_name, task,
                       expected_outcome, simulated_observation, usability_score, ease_of_use_score,
                       trust_score, value_for_money_score, task_success, pain_points, positive_points,
                       recommendations, tester_summary)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(research_run_id, persona_name) DO UPDATE SET
                       task=excluded.task, expected_outcome=excluded.expected_outcome,
                       simulated_observation=excluded.simulated_observation,
                       usability_score=excluded.usability_score, ease_of_use_score=excluded.ease_of_use_score,
                       trust_score=excluded.trust_score, value_for_money_score=excluded.value_for_money_score,
                       task_success=excluded.task_success, pain_points=excluded.pain_points,
                       positive_points=excluded.positive_points, recommendations=excluded.recommendations,
                       tester_summary=excluded.tester_summary""",
                (run_id, product_id, pt.get("persona_name") or pt.get("persona_id", "Unknown"),
                 pt.get("task", ""), pt.get("expected_outcome", ""), pt.get("simulated_observation", ""),
                 pt.get("usability_score"), pt.get("ease_of_use_score"), pt.get("trust_score"),
                 pt.get("value_for_money_score"), pt.get("task_success", "unknown"),
                 _json(pt.get("pain_points", [])), _json(pt.get("positive_points", [])),
                 _json(pt.get("recommendations", [])), pt.get("tester_summary", "")),
            )

        for uj in journeys_data.get("journeys", []):
            cur.execute(
                """INSERT INTO user_journeys (research_run_id, product_id, persona_name,
                       overall_experience, drop_off_risk, most_important_improvement, stages)
                   VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(research_run_id, persona_name) DO UPDATE SET
                       overall_experience=excluded.overall_experience, drop_off_risk=excluded.drop_off_risk,
                       most_important_improvement=excluded.most_important_improvement, stages=excluded.stages""",
                (run_id, product_id, uj.get("persona_name") or uj.get("persona_id", "Unknown"),
                 uj.get("overall_experience", ""), uj.get("drop_off_risk", "unknown"),
                 uj.get("most_important_improvement", ""), _json(uj.get("stages", []))),
            )

        if analytics_data:
            overview = analytics_data.get("overview", {})
            scores = analytics_data.get("average_scores_out_of_5", {})
            cur.execute(
                """INSERT INTO analytics_runs (research_run_id, product_id, total_personas,
                       completed_interviews, completed_product_tests, generated_journeys,
                       avg_usability, avg_ease_of_use, avg_trust, avg_value_for_money, raw_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (run_id, product_id, overview.get("total_personas", 0),
                 overview.get("completed_interviews", 0), overview.get("completed_product_tests", 0),
                 overview.get("generated_journeys", 0), scores.get("usability"),
                 scores.get("ease_of_use"), scores.get("trust"), scores.get("value_for_money"),
                 json.dumps(analytics_data, ensure_ascii=False)),
            )
        conn.commit()
    return product_id


if __name__ == "__main__":
    pid = ingest_from_json_dir()
    print(f"Successfully ingested data into {DB_PATH} (product_id={pid})")
