import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from datetime import datetime, timezone


# ============================================================
# CONFIGURATION
# ============================================================

PRODUCT_FILE = "product_details.json"
PERSONA_FILE = "generated_personas.json"
INTERVIEW_FILE = "interview_responses.json"
TEST_FILE = "product_testing_results.json"
JOURNEY_FILE = "user_journeys.json"
OUTPUT_FILE = "analytics_results.json"

FAILED_STATUS = "generation_failed"
MIN_RELIABLE_SAMPLE = 30  # below this, results are only exploratory

SCORE_FIELDS = {
    "usability": "usability_score",
    "ease_of_use": "ease_of_use_score",
    "trust": "trust_score",
    "value_for_money": "value_for_money_score"
}

POSITIVE_WORDS = {
    "easy", "excellent", "good", "great", "fast", "useful",
    "simple", "smooth", "convenient", "helpful", "clear",
    "satisfied", "trustworthy", "love", "enjoy", "secure",
    "efficient", "intuitive", "reliable", "affordable"
}

NEGATIVE_WORDS = {
    "difficult", "confusing", "slow", "bad", "poor",
    "complicated", "frustrating", "expensive", "unclear",
    "problem", "issue", "error", "fail", "failed",
    "unreliable", "unsafe", "uncomfortable", "annoying",
    "disappointed", "delay", "delayed", "insecure"
}


# ============================================================
# JSON UTILITIES
# ============================================================

def load_json(filename):
    path = Path(filename)

    if not path.exists():
        raise FileNotFoundError(f"Required file not found: {path}")

    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def save_json(data, filename):
    path = Path(filename)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False)


def as_list(data, key=None):
    """Normalize JSON objects and lists into a list."""

    if isinstance(data, list):
        return data

    if isinstance(data, dict):
        if key and isinstance(data.get(key), list):
            return data[key]

        return [data]

    return []


def average(values):
    valid = []

    for value in values:
        try:
            number = float(value)

            if 0 <= number <= 5:
                valid.append(number)

        except (TypeError, ValueError):
            continue

    return round(sum(valid) / len(valid), 2) if valid else 0


def extract_strings(value):
    """Extract textual values from nested JSON structures."""

    results = []

    if isinstance(value, str):
        if value.strip():
            results.append(value.strip())

    elif isinstance(value, list):
        for item in value:
            results.extend(extract_strings(item))

    elif isinstance(value, dict):
        for item in value.values():
            results.extend(extract_strings(item))

    return results


def normalize_text(value):
    if isinstance(value, str):
        return value.strip()

    return str(value).strip()


# ============================================================
# DATA QUALITY
# ============================================================

def is_failed_test(test):
    """A test is failed if generation failed or it has no valid scores."""

    if normalize_text(test.get("task_success", "")).lower() == FAILED_STATUS:
        return True

    return not any(
        isinstance(test.get(field), (int, float))
        for field in SCORE_FIELDS.values()
    )


def split_tests(tests):
    """Return (valid_tests, failed_tests)."""

    valid, failed = [], []

    for test in tests:
        (failed if is_failed_test(test) else valid).append(test)

    return valid, failed


def build_data_quality(total_tests, valid_tests, failed_tests):
    valid_count = len(valid_tests)

    warnings = []

    if failed_tests:
        warnings.append(
            f"{len(failed_tests)} of {total_tests} product tests failed to "
            "generate and were excluded from all averages."
        )

    if valid_count < MIN_RELIABLE_SAMPLE:
        warnings.append(
            f"Only {valid_count} valid test(s). Fewer than "
            f"{MIN_RELIABLE_SAMPLE} is too small to detect reliable "
            "patterns; treat results as exploratory."
        )

    return {
        "total_tests": total_tests,
        "valid_tests": valid_count,
        "failed_tests": len(failed_tests),
        "failed_personas": [
            item.get("persona_name", "Unknown") for item in failed_tests
        ],
        "minimum_reliable_sample": MIN_RELIABLE_SAMPLE,
        "sample_size_adequate": valid_count >= MIN_RELIABLE_SAMPLE,
        "warnings": warnings
    }


# ============================================================
# SENTIMENT ANALYSIS
# ============================================================

def analyze_sentiment(text):
    """
    Simple keyword-based sentiment estimate.

    This is a heuristic, not a trained sentiment model.
    """

    if not text:
        return "neutral"

    words = set(re.findall(r"[a-zA-Z]+", text.lower()))

    positive = len(words.intersection(POSITIVE_WORDS))
    negative = len(words.intersection(NEGATIVE_WORDS))

    if positive > negative:
        return "positive"

    if negative > positive:
        return "negative"

    return "neutral"


def build_sentiment_analysis(interviews, tests):
    sentiment_counts = Counter()

    for item in interviews:
        summary = item.get("summary", {})
        transcript = item.get("transcript", [])

        texts = extract_strings(summary)
        texts.extend(extract_strings(transcript))

        for text in texts:
            sentiment_counts[analyze_sentiment(text)] += 1

    # Only valid tests are analysed. The text fields below are the ones the
    # product testing agent actually produces.
    for item in tests:
        texts = []

        for key in (
            "tester_summary", "simulated_observation",
            "feedback", "overall_feedback", "user_feedback"
        ):
            texts.extend(extract_strings(item.get(key, "")))

        for text in texts:
            sentiment_counts[analyze_sentiment(text)] += 1

    total = sum(sentiment_counts.values())

    percentages = {
        label: round(count / total * 100, 2) if total else 0
        for label, count in sentiment_counts.items()
    }

    for label in ("positive", "neutral", "negative"):
        percentages.setdefault(label, 0)

    return {
        "method": "keyword_based_heuristic",
        "total_text_samples": total,
        "counts": {
            label: sentiment_counts.get(label, 0)
            for label in ("positive", "neutral", "negative")
        },
        "percentages": percentages
    }


# ============================================================
# EVALUATION ANALYSIS
# ============================================================

def build_scorecard(tests):
    scorecard = {}

    for dimension, field in SCORE_FIELDS.items():
        valid = []

        for item in tests:
            try:
                number = float(item.get(field))

                if 0 <= number <= 5:
                    valid.append(number)

            except (TypeError, ValueError):
                continue

        scorecard[dimension] = {
            "average": average(valid),
            "responses": len(valid),
            "distribution": {
                str(score): sum(1 for value in valid if value == score)
                for score in range(1, 6)
            }
        }

    return scorecard


def build_persona_comparison(tests):
    comparison = defaultdict(lambda: defaultdict(list))

    for item in tests:
        persona = (
            item.get("persona_name")
            or item.get("persona_id")
            or "Unknown persona"
        )

        for dimension, field in SCORE_FIELDS.items():
            try:
                value = float(item.get(field))

                if 0 <= value <= 5:
                    comparison[str(persona)][dimension].append(value)

            except (TypeError, ValueError):
                continue

    results = []

    for persona, scores in comparison.items():
        results.append({
            "persona": persona,
            "scores": {
                dimension: average(values)
                for dimension, values in scores.items()
            }
        })

    return results


# ============================================================
# RECURRING THEMES
# ============================================================

def collect_items(records, field):
    items = []

    for record in records:
        value = record.get(field, [])

        if isinstance(value, str):
            value = [value]

        if isinstance(value, list):
            for item in value:
                if isinstance(item, str) and item.strip():
                    items.append(item.strip())

    return items


def build_common_themes(items, label, limit=10):
    counts = Counter(items)

    return [
        {
            label: item,
            "count": count
        }
        for item, count in counts.most_common(limit)
    ]


# ============================================================
# JOURNEY ANALYSIS
# ============================================================

def build_journey_analysis(journeys):
    risk_counts = Counter()
    stage_counts = Counter()

    for journey in journeys:
        risk = normalize_text(
            journey.get("drop_off_risk", "unknown")
        ).lower()

        risk_counts[risk] += 1

        stages = journey.get("stages", [])

        if isinstance(stages, list):
            for stage in stages:
                if isinstance(stage, dict):
                    name = (
                        stage.get("stage")
                        or stage.get("name")
                        or "Unknown stage"
                    )

                    stage_counts[str(name)] += 1

    return {
        "drop_off_risk_distribution": dict(risk_counts),
        "most_common_stages": [
            {"stage": stage, "count": count}
            for stage, count in stage_counts.most_common(10)
        ],
        "total_journeys": len(journeys)
    }


# ============================================================
# PRODUCT INSIGHTS
# ============================================================

def generate_insights(scorecard, pain_points, concerns, journeys, data_quality):
    insights = []

    if data_quality["failed_tests"]:
        insights.append({
            "type": "data_quality",
            "category": "failed_tests",
            "finding": (
                f"{data_quality['failed_tests']} product test(s) failed to "
                "generate and were excluded from the results."
            ),
            "priority": "high"
        })

    if not data_quality["sample_size_adequate"]:
        insights.append({
            "type": "data_quality",
            "category": "sample_size",
            "finding": (
                f"Only {data_quality['valid_tests']} valid test(s); "
                f"at least {data_quality['minimum_reliable_sample']} are "
                "recommended before drawing conclusions."
            ),
            "priority": "medium"
        })

    for dimension, details in scorecard.items():
        score = details["average"]

        if details["responses"] == 0:
            continue

        if score < 2.5:
            insights.append({
                "type": "critical",
                "category": dimension,
                "finding": (
                    f"{dimension.replace('_', ' ').title()} "
                    f"has a low average score of {score}/5."
                ),
                "priority": "high"
            })

        elif score < 3.5:
            insights.append({
                "type": "improvement",
                "category": dimension,
                "finding": (
                    f"{dimension.replace('_', ' ').title()} "
                    f"may need improvement. Average score: {score}/5."
                ),
                "priority": "medium"
            })

    if pain_points:
        top = pain_points[0]

        insights.append({
            "type": "recurring_problem",
            "category": "user_pain_points",
            "finding": (
                f"'{top['point']}' was reported "
                f"{top['count']} time(s)."
            ),
            "priority": "high" if top["count"] > 1 else "medium"
        })

    if concerns:
        top = concerns[0]

        insights.append({
            "type": "interview_concern",
            "category": "user_concerns",
            "finding": (
                f"'{top['concern']}' appeared "
                f"{top['count']} time(s) in interview summaries."
            ),
            "priority": "medium"
        })

    high_risk = sum(
        count for risk, count
        in journeys["drop_off_risk_distribution"].items()
        if risk in {"high", "critical"}
    )

    if high_risk:
        insights.append({
            "type": "journey_risk",
            "category": "user_journey",
            "finding": (
                f"{high_risk} journey(s) were classified "
                "as high or critical drop-off risk."
            ),
            "priority": "high"
        })

    return insights


def generate_recommendations(insights, pain_points, common_recommendations):
    recommendations = []

    priority_order = {
        "high": 1,
        "medium": 2,
        "low": 3
    }

    for insight in insights:
        recommendations.append({
            "recommendation": insight["finding"],
            "reason": insight["category"],
            "priority": insight["priority"],
            "source": "research_analysis"
        })

    for item in common_recommendations:
        recommendations.append({
            "recommendation": item["recommendation"],
            "reason": "Repeated recommendation from product evaluations",
            "priority": "medium",
            "source": "synthetic_user_feedback",
            "frequency": item["count"]
        })

    # Remove duplicate recommendations.
    unique = {}

    for item in recommendations:
        key = item["recommendation"].lower()

        if key not in unique:
            unique[key] = item

    results = list(unique.values())

    results.sort(
        key=lambda item: priority_order.get(item["priority"], 3)
    )

    return results[:15]


# ============================================================
# MAIN ANALYTICS PIPELINE
# ============================================================

def run_analytics(
    product_file=PRODUCT_FILE,
    persona_file=PERSONA_FILE,
    interview_file=INTERVIEW_FILE,
    test_file=TEST_FILE,
    journey_file=JOURNEY_FILE,
    output_file=OUTPUT_FILE
):
    product = load_json(product_file)
    persona_data = load_json(persona_file)
    interview_data = load_json(interview_file)
    test_data = load_json(test_file)
    journey_data = load_json(journey_file)

    personas = as_list(persona_data, "personas")
    interviews = as_list(interview_data, "interviews")
    all_tests = as_list(test_data, "testing_results")
    journeys = as_list(journey_data, "journeys")

    # Failed tests are separated first, so they never reach any metric.
    tests, failed_tests = split_tests(all_tests)
    data_quality = build_data_quality(len(all_tests), tests, failed_tests)

    # Scores
    scorecard = build_scorecard(tests)

    average_scores = {
        dimension: details["average"]
        for dimension, details in scorecard.items()
    }

    # Task outcomes (valid tests only)
    success_counts = Counter(
        normalize_text(item.get("task_success", "unknown")).lower()
        for item in tests
    )

    # Pain points and recommendations
    all_pain_points = collect_items(tests, "pain_points")
    all_recommendations = collect_items(tests, "recommendations")

    all_concerns = []

    for item in interviews:
        summary = item.get("summary", {})

        if isinstance(summary, dict):
            all_concerns.extend(
                collect_items([summary], "concerns")
            )

    common_pain_points = build_common_themes(
        all_pain_points, "point"
    )

    common_concerns = build_common_themes(
        all_concerns, "concern"
    )

    common_recommendations = build_common_themes(
        all_recommendations, "recommendation"
    )

    # Journey analysis
    journey_analysis = build_journey_analysis(journeys)

    # Sentiment analysis
    sentiment = build_sentiment_analysis(interviews, tests)

    # Persona comparison
    persona_comparison = build_persona_comparison(tests)

    # Product insights
    insights = generate_insights(
        scorecard,
        common_pain_points,
        common_concerns,
        journey_analysis,
        data_quality
    )

    recommendations = generate_recommendations(
        insights,
        common_pain_points,
        common_recommendations
    )

    # Executive summary
    product_name = product.get("product_name", "Unknown product")
    feature_name = product.get("feature_name", "Unknown feature")

    executive_summary = {
        "product": product_name,
        "feature": feature_name,
        "personas_generated": len(personas),
        "interviews_completed": len(interviews),
        "product_tests_completed": len(tests),
        "product_tests_failed": len(failed_tests),
        "journeys_generated": len(journeys),
        "overall_findings": len(insights),
        "high_priority_findings": sum(
            1 for item in insights
            if item["priority"] == "high"
        ),
        "top_pain_point": (
            common_pain_points[0]["point"]
            if common_pain_points else None
        ),
        "overall_interpretation": (
            "Exploratory results only. Sample size is too small for "
            "reliable conclusions."
            if not data_quality["sample_size_adequate"] else
            "Research produced potential product improvements."
            if insights else
            "Insufficient evidence for strong product conclusions."
        )
    }

    limitations = [
        "Synthetic personas do not represent measured real customers.",
        "Sentiment classification uses simple keyword matching.",
        "Recommendations are hypotheses requiring validation."
    ]
    limitations.extend(data_quality["warnings"])

    analytics = {
        "product": product_name,
        "feature": feature_name,
        "synthetic_data": True,
        "generated_at": datetime.now(timezone.utc).isoformat(),

        # Existing output structure retained for compatibility.
        # "completed_product_tests" now counts VALID tests only.
        "overview": {
            "total_personas": len(personas),
            "completed_interviews": len(interviews),
            "completed_product_tests": len(tests),
            "failed_product_tests": len(failed_tests),
            "generated_journeys": len(journeys)
        },

        "average_scores_out_of_5": average_scores,

        "task_success_distribution": dict(success_counts),

        "journey_drop_off_risk_distribution": (
            journey_analysis["drop_off_risk_distribution"]
        ),

        "most_common_pain_points": common_pain_points,
        "most_common_interview_concerns": common_concerns,
        "common_recommendations": common_recommendations,

        # New analytics.
        "data_quality": data_quality,
        "scorecard": scorecard,
        "persona_comparison": persona_comparison,
        "sentiment_analysis": sentiment,
        "journey_analysis": journey_analysis,
        "executive_summary": executive_summary,
        "key_insights": insights,
        "prioritized_recommendations": recommendations,

        "methodology": {
            "data_type": "AI-generated synthetic research",
            "sentiment_method": "Keyword-based heuristic",
            "scores_scale": "1 to 5",
            "failed_test_handling": (
                "Tests that failed to generate are excluded from all "
                "averages and counts, and reported under data_quality."
            ),
            "limitations": limitations
        }
    }

    save_json(analytics, output_file)

    print("\nAnalytics generated successfully.")
    print(f"Saved to: {output_file}")

    if data_quality["warnings"]:
        print("\nData quality warnings:")
        for warning in data_quality["warnings"]:
            print(f"  - {warning}")

    print("\nExecutive summary:")
    print(json.dumps(executive_summary, indent=4))

    print("\nAverage scores:")
    print(json.dumps(average_scores, indent=4))

    print("\nPrioritized recommendations:")
    print(json.dumps(recommendations, indent=4))

    return analytics


def main():
    run_analytics()


if __name__ == "__main__":
    main()