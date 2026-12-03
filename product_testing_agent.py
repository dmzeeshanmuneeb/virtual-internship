import json
import re
import ollama

TESTER_MODEL = "llama3.2:3b"
MAX_RETRIES = 3

PRODUCT_FILE = "product_details.json"
PERSONA_FILE = "generated_personas.json"
INTERVIEW_FILE = "interview_responses.json"
OUTPUT_FILE = "product_testing_results.json"

SCORE_FIELDS = [
    "usability_score", "ease_of_use_score",
    "trust_score", "value_for_money_score"
]


def load_json(filename):
    with open(filename, "r", encoding="utf-8") as file:
        return json.load(file)


def save_json(data, filename):
    with open(filename, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False)


def ask_model(prompt):
    response = ollama.chat(
        model=TESTER_MODEL,
        messages=[{"role": "user", "content": prompt}],
        format="json",
        options={"temperature": 0.5, "num_ctx": 4096}
    )
    return response["message"]["content"].strip()


def clean_json(text):
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("The model did not return JSON.")
    return json.loads(text[start:end + 1])


def build_failed_result(persona, product, error):
    """Marker for a test that could not be generated.

    Scores are None (not 3) so failed tests never pollute the averages.
    """
    persona_name = persona.get("name", "Unknown")
    result = {
        "persona_id": persona.get(
            "persona_id", persona.get("id", persona_name)
        ),
        "persona_name": persona_name,
        "task": f"Evaluate {product['feature_name']}",
        "task_success": "generation_failed",
        "pain_points": [],
        "positive_points": [],
        "recommendations": [],
        "tester_summary": "Testing output could not be generated.",
        "synthetic_data": True,
        "generation_error": str(error),
    }
    for field in SCORE_FIELDS:
        result[field] = None
    return result


def _build_prompt(persona, interview, product, previous_error=None):
    prompt = f"""
You are a product usability testing agent. Create a simulated test evaluation
for the product feature using the supplied fictional persona and interview.

PRODUCT:
{json.dumps(product, ensure_ascii=False, indent=2)}

PERSONA:
{json.dumps(persona, ensure_ascii=False, indent=2)}

SYNTHETIC INTERVIEW SUMMARY:
{json.dumps(interview.get("summary", {}), ensure_ascii=False, indent=2)}

FEATURE:
{product['feature_name']} - {product['feature_description']}

Create a realistic evaluation. Do not claim that a real person performed
the test. Scores must be integers from 1 to 5:
1 = very poor, 5 = excellent.

Return only JSON in this exact general structure:
{{
  "task": "A task the persona is asked to complete",
  "expected_outcome": "What successful completion looks like",
  "simulated_observation": "What this persona would likely experience",
  "usability_score": 1,
  "ease_of_use_score": 1,
  "trust_score": 1,
  "value_for_money_score": 1,
  "task_success": "success, partial, or failure",
  "pain_points": ["..."],
  "positive_points": ["..."],
  "recommendations": ["..."],
  "tester_summary": "..."
}}

Base the evaluation on the persona's characteristics and interview.
Be balanced; do not give every persona high scores.
"""
    if previous_error:
        prompt += f"""
YOUR PREVIOUS ANSWER FAILED: {previous_error}
Return ONLY a valid JSON object, with no extra text.
"""
    return prompt


def _validate_result(result):
    """Raise ValueError if the model output is unusable."""
    for field in SCORE_FIELDS:
        try:
            value = int(result[field])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"Missing or invalid score: {field}")
        if not 1 <= value <= 5:
            raise ValueError(f"Score out of range (1-5): {field}")
        result[field] = value

    allowed = {"success", "partial", "failure"}
    success = str(result.get("task_success", "")).strip().lower()
    if success not in allowed:
        raise ValueError("task_success must be success, partial or failure")
    result["task_success"] = success


def test_product_for_persona(persona, interview, product):
    last_error = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            prompt = _build_prompt(persona, interview, product, last_error)
            result = clean_json(ask_model(prompt))
            _validate_result(result)

            result["persona_id"] = persona.get(
                "persona_id", persona.get("id", persona.get("name"))
            )
            result["persona_name"] = persona.get("name", "Unknown")
            result["synthetic_data"] = True
            return result

        except Exception as error:
            last_error = error
            print(
                f"[retry {attempt}/{MAX_RETRIES}] Test failed for "
                f"{persona.get('name', 'Unknown')}: {error}"
            )

    return build_failed_result(persona, product, last_error)


def main():
    product = load_json(PRODUCT_FILE)
    personas = load_json(PERSONA_FILE)
    interview_data = load_json(INTERVIEW_FILE)

    interviews = interview_data.get("interviews", [])
    interview_by_name = {item.get("persona_name"): item for item in interviews}

    results = []
    for index, persona in enumerate(personas, start=1):
        name = persona.get("name", "Unknown")
        print(f"Testing feature for persona {index}/{len(personas)}: {name}")
        interview = interview_by_name.get(name, {"summary": {}})
        results.append(test_product_for_persona(persona, interview, product))

    failed = sum(1 for r in results if r["task_success"] == "generation_failed")
    if failed:
        print(f"\n[WARNING] {failed}/{len(results)} tests failed to generate.")

    save_json({
        "product": product.get("product_name"),
        "feature": product.get("feature_name"),
        "testing_results": results,
        "synthetic_data": True
    }, OUTPUT_FILE)

    print(f"\nSaved product testing results to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()