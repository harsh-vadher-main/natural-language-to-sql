from __future__ import annotations

import re
import json
import requests
from groq import Groq
from dataclasses import dataclass
from typing import Optional
import google.generativeai as genai

@dataclass
class SQLResult:
    sql: str
    source: str

def clean_sql(sql: str) -> str:
    # Extract from markdown block if present
    match = re.search(r"```(?:sql)?\s*(.*?)```", sql, re.DOTALL | re.IGNORECASE)
    if match:
        sql = match.group(1)
        
    # Remove single-line comments
    sql = re.sub(r"--.*", "", sql)
    
    sql = sql.strip()
    if not sql.endswith(";"):
        sql += ";"
    return sql

def is_safe_select(sql: str) -> bool:
    normalized = re.sub(r"\s+", " ", sql.strip().lower())
    blocked = ["insert ", "update ", "delete ", "drop ", "alter ", "copy ", "attach ", "detach ", "pragma ", "create "]
    starts_valid = normalized.startswith("select") or normalized.startswith("with")
    return starts_valid and not any(word in normalized for word in blocked)

def groq_sql(question: str, schema: str, api_key: str, history: list[dict], model: str, error_feedback: str = "") -> str:
    if not api_key:
        raise ValueError("Please provide a Groq API Key in the sidebar.")
        
    client = Groq(api_key=api_key)
    
    system_prompt = f"""You are a data analyst. Generate DuckDB SQL only.
Use the tables with the following schema:
{schema}

Rules:
- Return only SQL, no markdown.
- Use DuckDB syntax.
- Prefer LIMIT 100 for detailed rows.
- Never use INSERT, UPDATE, DELETE, DROP."""

    if error_feedback:
        system_prompt += f"\n\nIMPORTANT: Your previous SQL query failed with this error: {error_feedback}. Please fix the syntax and provide the corrected DuckDB SQL."

    messages = [{"role": "system", "content": system_prompt}]
    for msg in history:
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": question})

    try:
        response = client.chat.completions.create(
            model=model,
            messages=messages,
            temperature=0.0
        )
        sql = clean_sql(response.choices[0].message.content)
        if not is_safe_select(sql):
            raise ValueError("Generated SQL is not a safe SELECT statement.")
        return sql
    except Exception as e:
        raise ValueError(f"Groq Error: {e}")

def gemini_sql(question: str, 
               schema: str, 
               api_key: str, 
               history: list[dict], 
               model_name: str = "gemini-2.5-flash", error_feedback: str = "") -> str:
    if not api_key:
        raise ValueError("Please provide a Gemini API Key in the sidebar.")
        
    genai.configure(api_key=api_key)
    model = genai.GenerativeModel(model_name)
    
    system_prompt = f"""You are a data analyst. Generate DuckDB SQL only.
Use the tables with the following schema:
{schema}

Rules:
- Return only SQL, no markdown.
- Use DuckDB syntax.
- Prefer LIMIT 100 for detailed rows.
- Never use INSERT, UPDATE, DELETE, DROP."""

    if error_feedback:
        system_prompt += f"\n\nIMPORTANT: Your previous SQL query failed with this error: {error_feedback}. Please fix the syntax and provide the corrected DuckDB SQL."

    contents = []
    # Gemini requires explicit alternating history, but we can just prepend history into a single turn for simplicity, or format it
    for msg in history:
        role = "user" if msg["role"] == "user" else "model"
        contents.append({"role": role, "parts": [msg["content"]]})
        
    # Append the system prompt context to the final user question
    final_prompt = f"System Rules:\n{system_prompt}\n\nQuestion: {question}"
    contents.append({"role": "user", "parts": [final_prompt]})
    
    response = model.generate_content(contents)
    sql = clean_sql(response.text)
    if not is_safe_select(sql):
        raise ValueError("Generated SQL is not a safe SELECT statement.")
    return sql

def generate_sql(question: str, 
                 schema: str = "", 
                 history: list[dict] = None, 
                 error_feedback: str = "",
                 use_gemini: bool = False, gemini_api_key: str = "", gemini_model: str = "gemini-2.5-flash",
                 use_groq: bool = False, groq_api_key: str = "", groq_model: str = "llama-3.3-70b-versatile") -> SQLResult:
    if history is None:
        history = []
        
    if use_groq:
        if not groq_api_key:
            raise ValueError("Please enter your Groq API Key in the sidebar.")
        sql = groq_sql(question, schema, api_key=groq_api_key, history=history, model=groq_model, error_feedback=error_feedback)
        return SQLResult(sql=sql, source=f"Groq model: {groq_model}")
        
    if use_gemini:
        if not gemini_api_key:
            raise ValueError("Please enter your Gemini API Key in the sidebar.")
        sql = gemini_sql(question, schema, api_key=gemini_api_key, history=history, model_name=gemini_model, error_feedback=error_feedback)
        return SQLResult(sql=sql, source=f"Gemini model: {gemini_model}")

    # Fallback if AI is not enabled
    fallback = "SELECT * FROM uploaded_data LIMIT 100;"
    return SQLResult(sql=clean_sql(fallback), source="Fallback (No rules matched / LLM disabled)")

def generate_suggestions(schema: str, use_gemini: bool = False, gemini_api_key: str = "", gemini_model: str = "gemini-2.5-flash",
                         use_groq: bool = False, groq_api_key: str = "", groq_model: str = "llama-3.3-70b-versatile") -> list[str]:
    prompt = f"""Based on the following database schema, generate exactly 3 highly relevant and insightful business questions a user could ask. 
Schema:
{schema}

Rules:
- Return ONLY the 3 questions, one per line.
- Do not number them.
- Do not use quotes.
- Make them short and punchy."""
    
    try:
        if use_groq and groq_api_key:
            client = Groq(api_key=groq_api_key)
            response = client.chat.completions.create(
                model=groq_model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.7
            )
            text = response.choices[0].message.content
        elif use_gemini and gemini_api_key:
            genai.configure(api_key=gemini_api_key)
            model = genai.GenerativeModel(gemini_model)
            response = model.generate_content(prompt)
            text = response.text
        else:
            return ["Show me all data", "Count total rows", "What are the columns?"]
            
        questions = [q.strip("- *1234567890. '\"") for q in text.split("\n") if q.strip()]
        return questions[:3]
    except Exception as e:
        print(f"Suggestion Error: {e}")
        return ["Show me all data", "Count total rows", "What are the columns?"]

def extract_table_from_text(raw_text: str, use_gemini: bool = False, gemini_api_key: str = "", gemini_model: str = "gemini-2.5-flash",
                            use_groq: bool = False, groq_api_key: str = "", groq_model: str = "llama-3.3-70b-versatile") -> str:
    prompt = f"""You are a data extraction engine.
I am providing you with unstructured text extracted from a PDF.
Your job is to identify the main entities (e.g. people, hospitals, transactions, records) and extract all of their details into a structured tabular format.

Return ONLY a valid JSON array of objects. Do not include markdown formatting like ```json.
Example output format:
[
  {{"Name": "John Doe", "Age": 45, "Condition": "Healthy"}},
  {{"Name": "Jane Smith", "Age": 32, "Condition": "Flu"}}
]

Text to process:
{raw_text}
"""
    try:
        # Default to Gemini if enabled due to context window size
        if use_gemini and gemini_api_key:
            genai.configure(api_key=gemini_api_key)
            model = genai.GenerativeModel(gemini_model)
            response = model.generate_content(prompt)
            return response.text.strip(" \n`json")
        elif use_groq and groq_api_key:
            client = Groq(api_key=groq_api_key)
            response = client.chat.completions.create(
                model=groq_model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.1
            )
            return response.choices[0].message.content.strip(" \n`json")
        else:
            raise ValueError("No AI enabled for extraction.")
    except Exception as e:
        raise ValueError(f"AI Extraction Error: {e}")