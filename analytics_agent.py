import json
from collections import Counter

PRODUCT_FILE = "product_details.json"
PERSONA_FILE = "generated_personas.json"
INTERVIEW_FILE = "interview_responses.json"
TEST_FILE = "product_testing_results.json"
JOURNEY_FILE = "user_journeys.json"
OUTPUT_FILE = "analytics_results.json"


def load_json(filename):
    with open(filename, "r", encoding="utf-8") as file:
        return json.load(file)


def save_json(data, filename):
    with open(filename, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False)


def average(values):
    return round(sum(values) / len(values), 2) if values else 0


def main():
    product = load_json(PRODUCT_FILE)
    personas = load_json(PERSONA_FILE)
    interview_data = load_json(INTERVIEW_FILE)
    test_data = load_json(TEST_FILE)
    journey_data = load_json(JOURNEY_FILE)

    interviews = interview_data.get("interviews", [])
    tests = test_data.get("testing_results", [])
    journeys = journey_data.get("journeys", [])

    usability = [item.get("usability_score", 0) for item in tests]
    ease = [item.get("ease_of_use_score", 0) for item in tests]
    trust = [item.get("trust_score", 0) for item in tests]
    value = [item.get("value_for_money_score", 0) for item in tests]

    success_counts = Counter(item.get("task_success", "unknown") for item in tests)
    dropoff_counts = Counter(item.get("drop_off_risk", "unknown") for item in journeys)

    all_pain_points = []
    all_recommendations = []
    all_concerns = []

    for item in tests:
        all_pain_points.extend(item.get("pain_points", []))
        all_recommendations.extend(item.get("recommendations", []))

    for item in interviews:
        all_concerns.extend(item.get("summary", {}).get("concerns", []))

    # Count repeated text items so common themes appear first.
    common_pain_points = Counter(all_pain_points).most_common(10)
    common_concerns = Counter(all_concerns).most_common(10)
    common_recommendations = Counter(all_recommendations).most_common(10)

    analytics = {
        "product": product.get("product_name"),
        "feature": product.get("feature_name"),
        "synthetic_data": True,
        "overview": {
            "total_personas": len(personas),
            "completed_interviews": len(interviews),
            "completed_product_tests": len(tests),
            "generated_journeys": len(journeys)
        },
        "average_scores_out_of_5": {
            "usability": average(usability),
            "ease_of_use": average(ease),
            "trust": average(trust),
            "value_for_money": average(value)
        },
        "task_success_distribution": dict(success_counts),
        "journey_drop_off_risk_distribution": dict(dropoff_counts),
        "most_common_pain_points": [
            {"point": item, "count": count} for item, count in common_pain_points
        ],
        "most_common_interview_concerns": [
            {"concern": item, "count": count} for item, count in common_concerns
        ],
        "common_recommendations": [
            {"recommendation": item, "count": count}
            for item, count in common_recommendations
        ]
    }

    save_json(analytics, OUTPUT_FILE)
    print(f"\nSaved analytics to {OUTPUT_FILE}")
    print("\nProject overview:")
    print(json.dumps(analytics["overview"], indent=4))
    print("\nAverage scores:")
    print(json.dumps(analytics["average_scores_out_of_5"], indent=4))


if __name__ == "__main__":
    main()
