import json
import re
import ollama

JOURNEY_MODEL = "llama3.2:3b"

PRODUCT_FILE = "product_details.json"
PERSONA_FILE = "generated_personas.json"
INTERVIEW_FILE = "interview_responses.json"
TEST_FILE = "product_testing_results.json"
OUTPUT_FILE = "user_journeys.json"


def load_json(filename):
    with open(filename, "r", encoding="utf-8") as file:
        return json.load(file)


def save_json(data, filename):
    with open(filename, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False)


def ask_model(prompt):
    response = ollama.chat(
        model=JOURNEY_MODEL,
        messages=[{"role": "user", "content": prompt}],
        options={"temperature": 0.6, "num_ctx": 4096}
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


def create_journey(persona, interview, test_result, product):
    prompt = f"""
You are a customer journey mapping agent. Build a journey for a fictional,
synthetic persona considering and attempting to use the product feature.

PRODUCT:
{json.dumps(product, ensure_ascii=False, indent=2)}

PERSONA:
{json.dumps(persona, ensure_ascii=False, indent=2)}

INTERVIEW SUMMARY:
{json.dumps(interview.get("summary", {}), ensure_ascii=False, indent=2)}

SIMULATED PRODUCT TEST:
{json.dumps(test_result, ensure_ascii=False, indent=2)}

Create 5 journey stages:
1. Awareness
2. Consideration
3. First use
4. Feature/task completion
5. Post-use evaluation

Return only JSON:
{{
  "stages": [
    {{
      "stage": "Awareness",
      "user_goal": "...",
      "user_action": "...",
      "thoughts_and_feelings": "...",
      "pain_points": ["..."],
      "opportunities": ["..."]
    }}
  ],
  "overall_experience": "...",
  "drop_off_risk": "low, medium, or high",
  "most_important_improvement": "..."
}}

Use the persona and test evidence provided. These are simulated journeys,
not observations of real customers.
"""
    result = clean_json(ask_model(prompt))
    result["persona_id"] = persona.get("persona_id", persona.get("id", persona.get("name")))
    result["persona_name"] = persona.get("name", "Unknown")
    result["synthetic_data"] = True
    return result


def main():
    product = load_json(PRODUCT_FILE)
    personas = load_json(PERSONA_FILE)
    interview_data = load_json(INTERVIEW_FILE)
    test_data = load_json(TEST_FILE)

    interview_by_name = {
        item.get("persona_name"): item
        for item in interview_data.get("interviews", [])
    }
    test_by_name = {
        item.get("persona_name"): item
        for item in test_data.get("testing_results", [])
    }

    journeys = []
    for index, persona in enumerate(personas, start=1):
        name = persona.get("name", "Unknown")
        print(f"Creating journey {index}/{len(personas)}: {name}")
        interview = interview_by_name.get(name, {"summary": {}})
        test_result = test_by_name.get(name, {})
        try:
            journeys.append(create_journey(persona, interview, test_result, product))
        except Exception as error:
            print(f"Could not create journey for {name}: {error}")

    save_json({
        "product": product.get("product_name"),
        "journeys": journeys,
        "synthetic_data": True
    }, OUTPUT_FILE)

    print(f"\nSaved user journeys to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
