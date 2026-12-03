
import random as rd
import json
import ollama

# ---------------- CONFIGURATION ----------------

PERSONA_MODEL = "llama3.2:3b"
NUM_CTX = 4096

PRODUCT_FILE = "product_details.json"
OUTPUT_FILE = "generated_personas.json"


# ---------------- OCCUPATION ARCHETYPES ----------------

ARCHETYPES = {
    "Business Owner": {
        "age_range": (28, 58),
        "budget": (["Tight", "Value-Conscious", "Flexible"], [0.10, 0.40, 0.50]),
        "tech_savviness": (["High", "Medium", "Low"], [0.20, 0.60, 0.20]),
        "location": (["Tier-1 Metro", "Tier-2 City", "Tier-3 Town"], [0.30, 0.50, 0.20]),
        "decision_style": (["ROI-Focused", "Risk-Averse", "Habitual"], [0.50, 0.30, 0.20]),
        "interests_pool": ["B2B Commerce", "Finance & Taxes", "Logistics", "Local News", "Investments"],
        "dealbreakers_pool": ["Hidden transaction fees", "No human customer support", "Complicated onboarding"]
    },

    "College Student": {
        "age_range": (18, 24),
        "budget": (["Tight", "Value-Conscious", "Flexible"], [0.70, 0.25, 0.05]),
        "tech_savviness": (["High", "Medium", "Low"], [0.80, 0.15, 0.05]),
        "location": (["Tier-1 Metro", "Tier-2 City", "Tier-3 Town"], [0.40, 0.40, 0.20]),
        "decision_style": (["Deal-Hunter", "Trend/Peer-Driven", "Analytical"], [0.50, 0.40, 0.10]),
        "interests_pool": ["Gaming", "EdTech", "Fast Fashion", "Social Media", "Entertainment"],
        "dealbreakers_pool": ["No free tier or student discount", "Mandatory credit card for trial", "Too many ads"]
    },

    "Govt Employee": {
        "age_range": (25, 60),
        "budget": (["Tight", "Value-Conscious", "Flexible"], [0.10, 0.70, 0.20]),
        "tech_savviness": (["High", "Medium", "Low"], [0.10, 0.60, 0.30]),
        "location": (["Tier-1 Metro", "Tier-2 City", "Tier-3 Town"], [0.20, 0.50, 0.30]),
        "decision_style": (["Risk-Averse", "Value-Driven", "Habitual"], [0.50, 0.30, 0.20]),
        "interests_pool": ["News & Politics", "Real Estate", "Fixed Deposits", "Family Healthcare", "Education"],
        "dealbreakers_pool": ["Unclear data privacy", "No official/verified tags", "Frequent UI changes"]
    },

    "Private Employee": {
        "age_range": (22, 55),
        "budget": (["Tight", "Value-Conscious", "Flexible"], [0.20, 0.50, 0.30]),
        "tech_savviness": (["High", "Medium", "Low"], [0.40, 0.50, 0.10]),
        "location": (["Tier-1 Metro", "Tier-2 City", "Tier-3 Town"], [0.60, 0.30, 0.10]),
        "decision_style": (["Efficiency-Driven", "Analytical", "Peer-Recommended"], [0.40, 0.40, 0.20]),
        "interests_pool": ["Productivity Tools", "Personal Finance", "Fitness", "Travel", "E-commerce"],
        "dealbreakers_pool": ["Slow mobile UI", "Spam notifications", "Difficult cancellation process"]
    },

    "Software Engineer": {
        "age_range": (22, 40),
        "budget": (["Tight", "Value-Conscious", "Flexible"], [0.05, 0.35, 0.60]),
        "tech_savviness": (["High", "Medium", "Low"], [0.95, 0.05, 0.00]),
        "location": (["Tier-1 Metro", "Tier-2 City", "Tier-3 Town"], [0.80, 0.15, 0.05]),
        "decision_style": (["Analytical Researcher", "Efficiency-Driven", "Skeptical"], [0.50, 0.30, 0.20]),
        "interests_pool": ["AI & SaaS", "Gadgets", "Stock Market", "Gaming", "Open Source"],
        "dealbreakers_pool": ["No dark mode", "Sketchy app permissions", "Cluttered user interface"]
    },

    "Farmer": {
        "age_range": (20, 65),
        "budget": (["Tight", "Value-Conscious", "Flexible"], [0.50, 0.40, 0.10]),
        "tech_savviness": (["High", "Medium", "Low"], [0.05, 0.35, 0.60]),
        "location": (["Tier-1 Metro", "Tier-2 City", "Tier-3 Town/Rural"], [0.00, 0.10, 0.90]),
        "decision_style": (["Trust/Word-of-Mouth", "Value-Conscious", "Cautious"], [0.60, 0.30, 0.10]),
        "interests_pool": ["Agriculture Tech", "Weather Forecasting", "Local News", "Government Schemes", "Tractors/Machinery"],
        "dealbreakers_pool": ["No regional language support", "Requires high-speed internet", "Complex text-heavy menus"]
    },

    "Labour": {
        "age_range": (18, 60),
        "budget": (["Tight", "Value-Conscious", "Flexible"], [0.80, 0.15, 0.05]),
        "tech_savviness": (["High", "Medium", "Low"], [0.05, 0.30, 0.65]),
        "location": (["Tier-1 Metro", "Tier-2 City", "Tier-3 Town/Rural"], [0.30, 0.30, 0.40]),
        "decision_style": (["Deal-Hunter", "Habitual", "Trust-Driven"], [0.50, 0.30, 0.20]),
        "interests_pool": ["Entertainment/Video", "Daily Wages/Jobs", "Public Transport", "Music", "Food"],
        "dealbreakers_pool": ["App size too large (storage issues)", "Drains battery quickly", "Hidden charges"]
    },

    "Home Maker": {
        "age_range": (25, 60),
        "budget": (["Tight", "Value-Conscious", "Flexible"], [0.20, 0.60, 0.20]),
        "tech_savviness": (["High", "Medium", "Low"], [0.10, 0.60, 0.30]),
        "location": (["Tier-1 Metro", "Tier-2 City", "Tier-3 Town"], [0.30, 0.40, 0.30]),
        "decision_style": (["Value-Conscious", "Word-of-Mouth Driven", "Skeptical"], [0.50, 0.40, 0.10]),
        "interests_pool": ["Quick Commerce", "Home Decor", "Cooking/Recipes", "Family Health", "Social Media"],
        "dealbreakers_pool": ["No Cash-on-Delivery (COD)", "Difficult return policy", "No local language support"]
    }
}


# ---------------- LOAD PRODUCT DETAILS ----------------

def load_product_details():

    try:
        with open(PRODUCT_FILE, "r", encoding="utf-8") as f:
            product = json.load(f)

        required_fields = [
            "product_name",
            "product_description",
            "target_audience",
            "feature_name",
            "feature_description",
            "pricing",
            "testing_objective"
        ]

        for field in required_fields:
            if field not in product:
                raise ValueError(f"Missing product detail: {field}")

        if not isinstance(product["target_audience"], list):
            raise ValueError("target_audience must be a JSON list.")

        return product

    except FileNotFoundError:
        raise FileNotFoundError(
            "product_details.json not found. Place it in the project folder."
        )


# ---------------- OCCUPATION ORDER ----------------

def get_ordered_occupations(start_index=1):

    keys = list(ARCHETYPES.keys())

    if not 1 <= start_index <= len(keys):
        raise ValueError("Invalid starting occupation index.")

    offset = start_index - 1

    return keys[offset:] + keys[:offset]


# ---------------- WEIGHTED RANDOM SELECTION ----------------

def pick_weighted(options_and_weights):

    options, weights = options_and_weights

    return rd.choices(options, weights=weights, k=1)[0]


# ---------------- GENERATE BASE PERSONA ----------------

def generate_base_persona(index, occupation):

    blueprint = ARCHETYPES[occupation]

    min_age, max_age = blueprint["age_range"]

    return {
        "user_id": f"SYN_{index:03d}",
        "occupation": occupation,
        "age": rd.randint(min_age, max_age),

        "location_tier": pick_weighted(blueprint["location"]),

        "budget_tier": pick_weighted(blueprint["budget"]),

        "tech_savviness": pick_weighted(blueprint["tech_savviness"]),

        "decision_style": pick_weighted(blueprint["decision_style"]),

        "interests": rd.sample(blueprint["interests_pool"], k=2),

        "dealbreakers": rd.sample(blueprint["dealbreakers_pool"], k=2)
    }


# ---------------- PERSONA AGENT ----------------

def persona_agent(index, occupation, product, existing_cohort=None, max_retries=3):

    if existing_cohort is None:
        existing_cohort = []

    used_names = {
        p.get("name") for p in existing_cohort
        if "name" in p
    }

    base_profile = generate_base_persona(index, occupation)

    system_prompt = """
    You are an expert UX Research Persona Architect.

    Your task is to create realistic synthetic users for product testing.

    You will receive:
    1. A statistically generated user profile.
    2. Complete product information.
    
    IMPORTANT:
    - The synthetic persona MUST be relevant to the product.
    - Consider the target audience when creating the persona.
    - Consider the user's occupation, age, budget and technology skills.
    - Create realistic product-related needs and expectations.
    - Generate concerns relevant to the actual product and feature.
    - Do not make every user interested in the product.
    - Different users must have different opinions and expectations.
    - Do not change the supplied demographic information.
    - Do not invent product features or prices.
    - Do not claim that the user has already used the product.

    Return ONLY valid JSON in this exact structure:

    {
        "name": "Realistic Indian full name",
        "daily_routine": "Description of daily routine",
        "payment_and_app_habits": "Description of app and payment habits",
        "speaking_tone": "3-5 words describing communication style",
        "initial_mindset": "Initial attitude towards the product",
        "product_relevance": "Why this product or feature may be relevant to this user",
        "product_needs": ["Need 1", "Need 2"],
        "product_specific_interests": ["Interest 1", "Interest 2"],
        "likely_concerns": ["Concern 1", "Concern 2"],
        "feature_expectations": "What the user expects from the feature"
    }
    """

    user_prompt = f"""
    BASE USER PROFILE:

    {json.dumps(base_profile, indent=2, ensure_ascii=False)}

    PRODUCT INFORMATION:

    {json.dumps(product, indent=2, ensure_ascii=False)}

    ALREADY USED NAMES:
    {list(used_names)}

    Create a realistic persona based on BOTH the user profile
    and the product information.

    The user's product needs and concerns must align with:
    - Occupation
    - Age
    - Budget
    - Technology skills
    - Product target audience
    - Product feature
    - Pricing

    Avoid generic descriptions.
    Make the persona useful for future interviews and product testing.
    """

    required_keys = [
        "name",
        "daily_routine",
        "payment_and_app_habits",
        "speaking_tone",
        "initial_mindset",
        "product_relevance",
        "product_needs",
        "product_specific_interests",
        "likely_concerns",
        "feature_expectations"
    ]

    for attempt in range(1, max_retries + 1):

        response = ollama.chat(
            model=PERSONA_MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            format="json",
            options={
                "num_ctx": NUM_CTX,
                "temperature": 0.7
            }
        )

        try:

            enriched_data = json.loads(
                response["message"]["content"]
            )

            # Check required fields
            for key in required_keys:

                if key not in enriched_data:
                    raise ValueError(f"Missing field: {key}")

                if isinstance(enriched_data[key], str):
                    if not enriched_data[key].strip():
                        raise ValueError(f"Empty field: {key}")

                elif isinstance(enriched_data[key], list):
                    if not enriched_data[key] or not all(
                        isinstance(item, str) and item.strip()
                        for item in enriched_data[key]
                    ):
                        raise ValueError(f"Invalid list: {key}")

                else:
                    raise ValueError(f"Invalid data type: {key}")

            # Check duplicate names
            if enriched_data["name"].strip() in used_names:
                raise ValueError("Duplicate name generated.")

            # Check low technology contradictions
            low_tech_words = [
                "crypto", "api", "automate",
                "beta tester", "open source"
            ]

            if base_profile["tech_savviness"] == "Low":

                habits = enriched_data["payment_and_app_habits"].lower()

                if any(word in habits for word in low_tech_words):
                    raise ValueError("Low-tech profile contradiction.")

            # Attach product information to persona
            return {
                **base_profile,
                **enriched_data,
                "product_context": {
                    "product_name": product["product_name"],
                    "feature_name": product["feature_name"],
                    "feature_description": product["feature_description"],
                    "pricing": product["pricing"],
                    "testing_objective": product["testing_objective"]
                }
            }

        except (json.JSONDecodeError, ValueError) as err:

            print(f"Validation failed for {base_profile['user_id']}: {err}")

            user_prompt += f"""

            PREVIOUS OUTPUT FAILED VALIDATION:
            {err}

            Correct the problem and return valid JSON.
            """

    # Fallback if LLM validation fails

    base_profile.update({
        "name": f"User_{base_profile['user_id']}",
        "daily_routine": f"Works a typical schedule as a {occupation}.",
        "payment_and_app_habits": f"Uses apps according to a {base_profile['budget_tier']} budget.",
        "speaking_tone": "Direct and practical",
        "initial_mindset": "Carefully evaluates new products.",
        "product_relevance": "Potentially relevant based on user profile.",
        "product_needs": ["Ease of use", "Value for money"],
        "product_specific_interests": base_profile["interests"],
        "likely_concerns": base_profile["dealbreakers"],
        "feature_expectations": "Expects the feature to be useful and reliable.",
        "product_context": {
            "product_name": product["product_name"],
            "feature_name": product["feature_name"],
            "feature_description": product["feature_description"],
            "pricing": product["pricing"],
            "testing_objective": product["testing_objective"]
        }
    })

    return base_profile


# ---------------- GENERATE PERSONA COHORT ----------------

def generate_persona_cohort(total_users, start_index, product):

    ordered_occupations = get_ordered_occupations(start_index)

    cohort = []

    for i in range(1, total_users + 1):

        occupation = ordered_occupations[
            (i - 1) % len(ordered_occupations)
        ]

        persona = persona_agent(
            index=i,
            occupation=occupation,
            product=product,
            existing_cohort=cohort
        )

        cohort.append(persona)

        print(
            f"[{i}/{total_users}] Generated "
            f"{persona['user_id']} - "
            f"{persona['name']} "
            f"({persona['occupation']}, Age {persona['age']})"
        )

    return cohort


# ---------------- MAIN EXECUTION ----------------

if __name__ == "__main__":

    # Load product details
    product = load_product_details()

    print("\nPRODUCT INFORMATION")
    print("-------------------")
    print("Product:", product["product_name"])
    print("Feature:", product["feature_name"])
    print("Objective:", product["testing_objective"])

    # User configuration
    START_AT = 1
    num_users = 2

    # Generate personas
    generated_personas = generate_persona_cohort(
        total_users=num_users,
        start_index=START_AT,
        product=product
    )

    # Save personas
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:

        json.dump(
            generated_personas,
            f,
            indent=4,
            ensure_ascii=False
        )

    print("\nPERSONA GENERATION COMPLETED!")

    print("Saved to:", OUTPUT_FILE)

    print("\n--- GENERATED PERSONAS ---")

    print(
        json.dumps(
            generated_personas,
            indent=4,
            ensure_ascii=False
        )
    )
