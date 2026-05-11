# Natural Language SQL Healthcare Analytics POC

A demo-ready open-source POC where business users ask healthcare analytics questions in plain English and the app converts them into SQL over DuckDB.

## Stack

- Streamlit UI
- DuckDB analytical database
- Synthetic healthcare dataset
- Deterministic NL-to-SQL rule engine
- Optional Ollama LLM integration for advanced SQL generation

## Demo Questions

Try these in the UI:

- total revenue by department
- monthly revenue trend
- readmission rate by department
- top 10 doctors by revenue
- average length of stay by diagnosis
- claim status distribution
- patient count by insurance type
- emergency visits by month
- bed occupancy by department
- show me denied claims by payer

## Setup

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python src/generate_dataset.py
streamlit run app.py
```

## Optional Ollama Setup

Install Ollama and run:

```bash
ollama pull llama3.1
ollama serve
```

Then enable `Use Ollama` from the UI sidebar.

## Business Story

Hospitals usually have data across patients, encounters, claims, doctors, departments, and payers. Business teams depend on analysts for SQL queries. This POC allows hospital operations, finance, and leadership users to ask questions in natural language and instantly get SQL, tables, and charts.

