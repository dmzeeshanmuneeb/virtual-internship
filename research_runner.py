"""Run the complete synthetic product-research workflow.

This module orchestrates the existing project agents without changing their
implementations. Every execution gets its own output directory and database
research_run_id, so separate studies do not overwrite one another.

Usage:
    python research_runner.py --product product_details.json --personas 5

Or from Python:
    from research_runner import run_research
    result = run_research(product_details, num_personas=5)
"""

from __future__ import annotations

import argparse
import json
import traceback
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import db_manager

PROJECT_DIR = Path(__file__).resolve().parent
OUTPUT_ROOT = PROJECT_DIR / "research_outputs"
REQUIRED_PRODUCT_FIELDS = (
    "product_name",
    "product_description",
    "target_audience",
    "feature_name",
    "feature_description",
    "pricing",
    "testing_objective",
)


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False)


def _validate_product(product: Dict[str, Any]) -> None:
    if not isinstance(product, dict):
        raise TypeError("product must be a dictionary loaded from product_details.json")

    missing = [field for field in REQUIRED_PRODUCT_FIELDS if field not in product]
    if missing:
        raise ValueError("Missing product fields: " + ", ".join(missing))

    if not isinstance(product["target_audience"], list):
        raise ValueError("target_audience must be a JSON list")

    for field in ("product_name", "feature_name"):
        if not str(product[field]).strip():
            raise ValueError(f"{field} cannot be empty")


def _get_or_create_product(product: Dict[str, Any], db_path: Path) -> int:
    """Insert/update the product record and return its database ID."""
    db_manager.init_db(db_path)
    with db_manager.get_connection(db_path) as conn:
        conn.execute(
            """INSERT INTO products (
                   product_name, product_description, feature_name,
                   feature_description, pricing, testing_objective, target_audience
               ) VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(product_name, feature_name) DO UPDATE SET
                   product_description=excluded.product_description,
                   feature_description=excluded.feature_description,
                   pricing=excluded.pricing,
                   testing_objective=excluded.testing_objective,
                   target_audience=excluded.target_audience""",
            (
                product["product_name"],
                product.get("product_description", ""),
                product["feature_name"],
                product.get("feature_description", ""),
                product.get("pricing", ""),
                product.get("testing_objective", ""),
                json.dumps(product.get("target_audience", []), ensure_ascii=False),
            ),
        )
        row = conn.execute(
            "SELECT id FROM products WHERE product_name=? AND feature_name=?",
            (product["product_name"], product["feature_name"]),
        ).fetchone()
        return int(row["id"])


def _average(values: List[float]) -> float:
    return round(sum(values) / len(values), 2) if values else 0


def _build_analytics(
    product: Dict[str, Any],
    personas: List[Dict[str, Any]],
    interviews: List[Dict[str, Any]],
    tests: List[Dict[str, Any]],
    journeys: List[Dict[str, Any]],
    research_run_id: int,
) -> Dict[str, Any]:
    """Calculate the same summary metrics as the existing analytics agent."""
    usability = [item.get("usability_score", 0) or 0 for item in tests]
    ease = [item.get("ease_of_use_score", 0) or 0 for item in tests]
    trust = [item.get("trust_score", 0) or 0 for item in tests]
    value = [item.get("value_for_money_score", 0) or 0 for item in tests]

    success_counts = Counter(item.get("task_success", "unknown") for item in tests)
    dropoff_counts = Counter(item.get("drop_off_risk", "unknown") for item in journeys)

    pain_points: List[str] = []
    recommendations: List[str] = []
    concerns: List[str] = []

    for item in tests:
        pain_points.extend(item.get("pain_points", []) or [])
        recommendations.extend(item.get("recommendations", []) or [])
    for item in interviews:
        concerns.extend(item.get("summary", {}).get("concerns", []) or [])

    return {
        "product": product.get("product_name"),
        "feature": product.get("feature_name"),
        "research_run_id": research_run_id,
        "synthetic_data": True,
        "overview": {
            "total_personas": len(personas),
            "completed_interviews": len(interviews),
            "completed_product_tests": len(tests),
            "generated_journeys": len(journeys),
        },
        "average_scores_out_of_5": {
            "usability": _average(usability),
            "ease_of_use": _average(ease),
            "trust": _average(trust),
            "value_for_money": _average(value),
        },
        "task_success_distribution": dict(success_counts),
        "journey_drop_off_risk_distribution": dict(dropoff_counts),
        "most_common_pain_points": [
            {"point": item, "count": count}
            for item, count in Counter(pain_points).most_common(10)
        ],
        "most_common_interview_concerns": [
            {"concern": item, "count": count}
            for item, count in Counter(concerns).most_common(10)
        ],
        "common_recommendations": [
            {"recommendation": item, "count": count}
            for item, count in Counter(recommendations).most_common(10)
        ],
    }


def run_research(
    product: Dict[str, Any],
    num_personas: int = 2,
    start_index: int = 1,
    run_name: Optional[str] = None,
    output_root: Path = OUTPUT_ROOT,
    db_path: Path = db_manager.DB_PATH,
) -> Dict[str, Any]:
    """Execute all current research agents and persist one isolated run.

    Args:
        product: Product details matching product_details.json's structure.
        num_personas: Number of synthetic personas to generate.
        start_index: Starting occupation archetype index used by persona_generate.
        run_name: Optional human-readable name for this research run.
        output_root: Parent directory for run-specific JSON output folders.
        db_path: SQLite database path. Defaults to db_manager.DB_PATH.

    Returns a dictionary containing product_id, research_run_id, output_dir,
    and the generated research data.
    """
    _validate_product(product)
    if not isinstance(num_personas, int) or num_personas < 1:
        raise ValueError("num_personas must be a positive integer")

    # Import the existing agents only when a run is requested. This keeps the
    # database/dashboard able to import this module without loading Ollama.
    import persona_generate
    import interview_agent
    import product_testing_agent
    import journey_agent
    import analytics_agent

    db_path = Path(db_path)
    output_root = Path(output_root)
    product_id = _get_or_create_product(product, db_path)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    display_name = run_name or f"Research {timestamp}"
    config = {
    "num_personas": num_personas,
    "start_index": start_index,
    "pipeline_version": 1,
    }
    research_run_id = db_manager.create_research_run(
        product_id=product_id,
        run_name=display_name,
        config=config,
        db_path=db_path,
        source="research_runner",
    )

    run_dir = output_root / f"run_{research_run_id}"
    run_dir.mkdir(parents=True, exist_ok=True)

    # Keep a copy of the exact product specification used for this run.
    _write_json(run_dir / "product_details.json", product)
    db_manager.update_research_run_status(research_run_id, "running", db_path)

    try:
        print("\n[1/6] Generating synthetic personas...")
        personas = persona_generate.generate_persona_cohort(
            total_users=num_personas,
            start_index=start_index,
            product=product,
        )
        _write_json(run_dir / "generated_personas.json", personas)

        print("\n[2/6] Conducting synthetic interviews...")
        questions = interview_agent.make_interview_questions(product)
        interviews = [
            interview_agent.conduct_interview(persona, product, questions)
            for persona in personas
        ]
        interview_data = {
            "product": product.get("product_name"),
            "questions": questions,
            "interviews": interviews,
            "research_run_id": research_run_id,
            "synthetic_data": True,
        }
        _write_json(run_dir / "interview_responses.json", interview_data)

        print("\n[3/6] Running simulated product evaluations...")
        interview_by_name = {item.get("persona_name"): item for item in interviews}
        tests = []
        for index, persona in enumerate(personas, start=1):
            persona_name = persona.get("name", "Unknown")
            print(f"Evaluating persona {index}/{len(personas)}: {persona_name}")
            interview = interview_by_name.get(persona_name, {"summary": {}})
            try:
                tests.append(
                    product_testing_agent.test_product_for_persona(
                        persona, interview, product
                    )
                )
            except Exception as error:
                print(f"[WARNING] Product evaluation failed for {persona_name}: {error}")
                tests.append({
                    "persona_id": persona.get("persona_id", persona.get("id", persona_name)),
                    "persona_name": persona_name,
                    "task": f"Evaluate {product['feature_name']}",
                    "usability_score": 3,
                    "ease_of_use_score": 3,
                    "trust_score": 3,
                    "value_for_money_score": 3,
                    "task_success": "unknown",
                    "pain_points": [],
                    "positive_points": [],
                    "recommendations": [],
                    "tester_summary": "Testing output could not be generated.",
                    "synthetic_data": True,
                    "generation_error": str(error),
                })
        testing_data = {
            "product": product.get("product_name"),
            "feature": product.get("feature_name"),
            "testing_results": tests,
            "research_run_id": research_run_id,
            "synthetic_data": True,
        }
        _write_json(run_dir / "product_testing_results.json", testing_data)

        print("\n[4/6] Creating journey hypotheses...")
        test_by_name = {item.get("persona_name"): item for item in tests}
        journeys = []
        for index, persona in enumerate(personas, start=1):
            persona_name = persona.get("name", "Unknown")
            print(f"Creating journey {index}/{len(personas)}: {persona_name}")
            interview = interview_by_name.get(persona_name, {"summary": {}})
            test_result = test_by_name.get(persona_name, {})
            try:
                journeys.append(
                    journey_agent.create_journey(persona, interview, test_result, product)
                )
            except Exception as error:
                print(f"[WARNING] Journey generation failed for {persona_name}: {error}")

        journey_data = {
            "product": product.get("product_name"),
            "journeys": journeys,
            "research_run_id": research_run_id,
            "synthetic_data": True,
        }
        _write_json(run_dir / "user_journeys.json", journey_data)

        
        print("\n[5/6] Generating advanced research analytics...")

        analytics = analytics_agent.run_analytics(
            product_file=run_dir / "product_details.json",
            persona_file=run_dir / "generated_personas.json",
            interview_file=run_dir / "interview_responses.json",
            test_file=run_dir / "product_testing_results.json",
            journey_file=run_dir / "user_journeys.json",
            output_file=run_dir / "analytics_results.json"
        )

        # Attach the research run ID to the analytics output.
        analytics["research_run_id"] = research_run_id

        # Save the final run-specific analytics.
        _write_json(
            run_dir / "analytics_results.json",
            analytics
        )


        print("\n[6/6] Saving this research run to SQLite...")
        db_manager.ingest_from_json_dir(
            base_dir=run_dir,
            db_path=db_path,
            research_run_id=research_run_id,
        )
        db_manager.update_research_run_status(research_run_id, "completed", db_path)

        print(f"\nResearch run {research_run_id} completed successfully.")
        print(f"Outputs saved in: {run_dir}")
        return {
            "product_id": product_id,
            "research_run_id": research_run_id,
            "run_name": display_name,
            "output_dir": str(run_dir),
            "personas": personas,
            "interviews": interview_data,
            "product_tests": testing_data,
            "journeys": journey_data,
            "analytics": analytics,
        }

    except Exception:
        db_manager.update_research_run_status(research_run_id, "failed", db_path)
        error_log = traceback.format_exc()
        (run_dir / "error.log").write_text(error_log, encoding="utf-8")
        raise


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run synthetic personas, interviews, product tests, journeys and analytics."
    )
    parser.add_argument(
        "--product", default=str(PROJECT_DIR / "product_details.json"),
        help="Path to a product_details.json file",
    )
    parser.add_argument("--personas", type=int, default=2, help="Number of synthetic personas")
    parser.add_argument("--start-index", type=int, default=1, help="Starting occupation archetype index")
    parser.add_argument("--name", default=None, help="Optional research run name")
    parser.add_argument("--output-dir", default=str(OUTPUT_ROOT), help="Directory for run output folders")
    parser.add_argument("--db", default=str(db_manager.DB_PATH), help="SQLite database path")
    args = parser.parse_args()

    product_path = Path(args.product).expanduser().resolve()
    if not product_path.exists():
        parser.error(f"Product file not found: {product_path}")

    with product_path.open("r", encoding="utf-8") as file:
        product = json.load(file)

    result = run_research(
        product=product,
        num_personas=args.personas,
        start_index=args.start_index,
        run_name=args.name,
        output_root=Path(args.output_dir).expanduser().resolve(),
        db_path=Path(args.db).expanduser().resolve(),
    )
    print("\nRun summary:")
    print(json.dumps({
        "product_id": result["product_id"],
        "research_run_id": result["research_run_id"],
        "run_name": result["run_name"],
        "output_dir": result["output_dir"],
        "overview": result["analytics"]["overview"],
        "average_scores_out_of_5": result["analytics"]["average_scores_out_of_5"],
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
