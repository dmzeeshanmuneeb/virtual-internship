import json
import re
import ollama

TESTER_MODEL = "llama3.2:3b"

PRODUCT_FILE = "product_details.json"
PERSONA_FILE = "generated_personas.json"
INTERVIEW_FILE = "interview_responses.json"
OUTPUT_FILE = "product_testing_results.json"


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


def test_product_for_persona(persona, interview, product):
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
    result = clean_json(ask_model(prompt))

    score_fields = [
        "usability_score", "ease_of_use_score",
        "trust_score", "value_for_money_score"
    ]
    for field in score_fields:
        try:
            result[field] = max(1, min(5, int(result.get(field, 3))))
        except (TypeError, ValueError):
            result[field] = 3

    result["persona_id"] = persona.get("persona_id", persona.get("id", persona.get("name")))
    result["persona_name"] = persona.get("name", "Unknown")
    result["synthetic_data"] = True
    return result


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
        try:
            results.append(test_product_for_persona(persona, interview, product))
        except Exception as error:
            print(f"Could not test {name}: {error}")
            results.append({
                "persona_id": persona.get("persona_id", persona.get("id", name)),
                "persona_name": name,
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
                "synthetic_data": True
            })

    save_json({
        "product": product.get("product_name"),
        "feature": product.get("feature_name"),
        "testing_results": results,
        "synthetic_data": True
    }, OUTPUT_FILE)

    print(f"\nSaved product testing results to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
