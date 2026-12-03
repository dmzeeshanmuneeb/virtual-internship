# Synthetic User Research Toolkit

Generate synthetic user personas for a product feature, simulate interviews, usability tests and user journeys with local LLMs, then explore the results in a Streamlit dashboard.

> **Important:** all data is AI-generated. This toolkit produces *hypotheses* to explore early in product development. It is **not** a replacement for research with real users.

## How it works

```
product_details.json
        │
        ▼
 persona_generate.py   → synthetic personas (weighted archetypes + LLM enrichment)
        │
        ▼
 interview_agent.py    → 6-question simulated interview + summary per persona
        │
        ▼
 product_testing_agent.py → simulated usability test (scores 1–5, pain points)
        │
        ▼
 journey_agent.py      → 5-stage user journey + drop-off risk
        │
        ▼
 analytics_agent.py    → scores, themes, sentiment, insights, data-quality report
        │
        ▼
 db_manager.py         → SQLite storage
        │
        ▼
 dashboard.py          → Streamlit dashboard
```

`research_runner.py` runs the whole pipeline in one command. Each run gets its own output folder and database `research_run_id`, so separate studies never overwrite each other.

## Requirements

- Python 3.11+
- [Ollama](https://ollama.com) installed and running locally
- The two models used by the agents:

```bash
ollama pull llama3.2:3b
ollama pull qwen2.5:7b
```

## Setup

```bash
git clone https://github.com/dmzeeshanmuneeb/virtual-internship.git
cd virtual-internship
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

## Define your product

Edit `product_details.json`:

```json
{
    "product_name": "E-commerce Application",
    "product_description": "An online shopping application for purchasing products.",
    "target_audience": ["College Students", "Working Professionals"],
    "feature_name": "Express Checkout",
    "feature_description": "Allows users to save card details for one-click payments.",
    "pricing": "₹15 convenience fee per order",
    "testing_objective": "Evaluate usability, convenience, payment security and user acceptance."
}
```

All seven fields are required, and `target_audience` must be a list.

## Run a study

```bash
python research_runner.py --personas 30 --name "My study"
```

| Option | Default | Description |
|--------|---------|-------------|
| `--product` | `product_details.json` | Path to the product file |
| `--personas` | `2` | Number of synthetic personas |
| `--start-index` | `1` | Occupation archetype to start from |
| `--name` | timestamp | Name for this run |
| `--output-dir` | `research_outputs/` | Where run folders are written |
| `--db` | `synthetic_feedback.db` | SQLite database path |

Results are saved to `research_outputs/run_<id>/` and to the database.

To run a single stage on its own, use the root-level scripts (for example `python product_testing_agent.py`). They read and write the JSON files in the project folder.

## View the dashboard

```bash
streamlit run dashboard.py
```

## Data quality safeguards

- Model output is validated (scores must be integers 1–5; `task_success` must be `success`, `partial` or `failure`). Failed generations are retried up to 3 times.
- Tests that still fail are marked `generation_failed` with empty scores and are **excluded** from all averages.
- The analytics output includes a `data_quality` section listing failed tests and warnings.
- Fewer than 30 valid tests is flagged as exploratory only.

## Limitations

- Synthetic personas are not measured real customers and have not been validated against real user data.
- Output quality depends on the local models used (small models produce more generic results).
- Sentiment analysis is a simple keyword heuristic.
- Persona archetypes are currently hardcoded and India-focused (see `ARCHETYPES` in `persona_generate.py`).
- Treat recommendations as hypotheses to validate with real users.

## Project structure

| File | Purpose |
|------|---------|
| `research_runner.py` | Runs the full pipeline for one study |
| `persona_generate.py` | Creates synthetic personas |
| `interview_agent.py` | Simulated interviews |
| `product_testing_agent.py` | Simulated usability tests |
| `journey_agent.py` | User journey mapping |
| `analytics_agent.py` | Aggregates results into insights |
| `db_manager.py` | SQLite storage layer |
| `dashboard.py` | Streamlit dashboard |
| `product_details.json` | Product under test |