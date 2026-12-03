import json
import re
import ollama

# Models already used in the project
INTERVIEWER_MODEL = "llama3.2:3b"
INTERVIEWEE_MODEL = "qwen2.5:7b"

PRODUCT_FILE = "product_details.json"
PERSONA_FILE = "generated_personas.json"
OUTPUT_FILE = "interview_responses.json"

NUM_QUESTIONS = 6


def load_json(filename):
    with open(filename, "r", encoding="utf-8") as file:
        return json.load(file)


def save_json(data, filename):
    with open(filename, "w", encoding="utf-8") as file:
        json.dump(data, file, indent=4, ensure_ascii=False)


def ask_model(model, prompt):
    response = ollama.chat(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        options={"temperature": 0.7, "num_ctx": 4096}
    )
    return response["message"]["content"].strip()


def clean_json(text):
    """Extract JSON if the model adds markdown or extra text."""
    text = text.strip()
    text = re.sub(r"^```(?:json)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("The model did not return a JSON object.")
    return json.loads(text[start:end + 1])


def make_interview_questions(product):
    prompt = f"""
You are a product research interviewer.

Product: {product['product_name']}
Description: {product['product_description']}
Feature: {product['feature_name']}
Feature details: {product['feature_description']}
Pricing: {product['pricing']}
Testing objective: {product['testing_objective']}

Create exactly {NUM_QUESTIONS} open-ended interview questions.
Questions should explore the persona's current habits, needs, expectations,
concerns, willingness to use the feature, and reaction to its pricing.
Do not assume the person has actually used the product.

Return only JSON in this format:
{{"questions": ["question 1", "question 2"]}}
"""
    result = clean_json(ask_model(INTERVIEWER_MODEL, prompt))
    questions = result.get("questions", [])
    if not isinstance(questions, list) or not questions:
        raise ValueError("No interview questions were generated.")
    return questions[:NUM_QUESTIONS]


def get_persona_answer(persona, product, question, history):
    prompt = f"""
You are simulating a fictional user for a product-testing project.
This is synthetic research, not a real customer interview.

PERSONA:
{json.dumps(persona, ensure_ascii=False, indent=2)}

PRODUCT:
{json.dumps(product, ensure_ascii=False, indent=2)}

PREVIOUS INTERVIEW:
{json.dumps(history, ensure_ascii=False, indent=2)}

INTERVIEW QUESTION:
{question}

Answer naturally in first person. Stay consistent with the persona's age,
occupation, budget, technology comfort, habits, needs, and concerns.
Do not always be positive. If something is confusing, expensive, or
unnecessary for this persona, say so. Do not claim to have actually used
the product or feature.
Keep the answer around 2-5 sentences.
"""
    return ask_model(INTERVIEWEE_MODEL, prompt)


def summarize_interview(persona, product, transcript):
    prompt = f"""
Summarize this synthetic interview for product research.

Persona:
{json.dumps(persona, ensure_ascii=False)}

Product:
{json.dumps(product, ensure_ascii=False)}

Transcript:
{json.dumps(transcript, ensure_ascii=False, indent=2)}

Return only JSON with these keys:
{{
  "main_needs": ["..."],
  "positive_expectations": ["..."],
  "concerns": ["..."],
  "pricing_reaction": "...",
  "feature_acceptance": "low, medium, or high",
  "suggested_improvements": ["..."],
  "overall_summary": "..."
}}

Do not present simulated opinions as real customer evidence.
"""
    try:
        return clean_json(ask_model(INTERVIEWER_MODEL, prompt))
    except Exception:
        return {
            "main_needs": [],
            "positive_expectations": [],
            "concerns": [],
            "pricing_reaction": "Could not generate summary.",
            "feature_acceptance": "unknown",
            "suggested_improvements": [],
            "overall_summary": "Summary generation failed."
        }


def conduct_interview(persona, product, questions):
    transcript = []
    for number, question in enumerate(questions, start=1):
        answer = get_persona_answer(persona, product, question, transcript)
        transcript.append({
            "question_number": number,
            "question": question,
            "answer": answer
        })

    summary = summarize_interview(persona, product, transcript)
    return {
        "persona_id": persona.get("persona_id", persona.get("id", persona.get("name"))),
        "persona_name": persona.get("name", "Unknown"),
        "transcript": transcript,
        "summary": summary,
        "synthetic_data": True
    }


def main():
    product = load_json(PRODUCT_FILE)
    personas = load_json(PERSONA_FILE)

    if not isinstance(personas, list):
        raise ValueError("generated_personas.json must contain a list of personas.")

    questions = make_interview_questions(product)
    print("\nInterview questions generated.")

    results = []
    for index, persona in enumerate(personas, start=1):
        print(f"Interviewing synthetic persona {index}/{len(personas)}: {persona.get('name', 'Unknown')}")
        results.append(conduct_interview(persona, product, questions))

    save_json({
        "product": product.get("product_name"),
        "questions": questions,
        "interviews": results,
        "synthetic_data": True
    }, OUTPUT_FILE)

    print(f"\nSaved interview results to {OUTPUT_FILE}")


if __name__ == "__main__":
    main()
