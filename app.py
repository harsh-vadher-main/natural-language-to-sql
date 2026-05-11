from __future__ import annotations

import time
import os
import re
import duckdb
import pandas as pd
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv

from src.nl_to_sql import generate_sql, is_safe_select, generate_suggestions

# Load environment variables from .env file
load_dotenv()

st.set_page_config(page_title="Data-to-Dashboard NL SQL", page_icon="📊", layout="wide")

CUSTOM_CSS = """
<style>
/* Hide Streamlit header and footer */
header {visibility: hidden;}
#MainMenu {visibility: hidden;}
footer {visibility: hidden;}

/* Global Styles */
.stApp {
    background-color: #f8fafc;
}

/* Typography and Headings */
.main-title {
    font-size: 2.5rem; 
    font-weight: 800; 
    color: #0f172a; 
    margin-bottom: 0.2rem;
    padding-top: 1rem;
}
.subtitle {
    font-size: 1.1rem; 
    color: #475569; 
    margin-bottom: 2rem;
}

/* Success Messages */
.success-msg {
    font-size: 1.1rem; 
    font-weight: 600; 
    color: #0f172a; 
    padding: 1rem; 
    background: #e0f2fe; 
    border-radius: 0.5rem; 
    margin-bottom: 1rem;
    border-left: 4px solid #0284c7;
}

/* SQL Box */
.sql-box {
    background: #0f172a; 
    color: #f8fafc; 
    padding: 1.2rem; 
    border-radius: 0.5rem; 
    font-family: 'Courier New', Courier, monospace; 
    white-space: pre-wrap;
    box-shadow: inset 0 2px 4px 0 rgb(0 0 0 / 0.05);
}

/* Sidebar styling */
[data-testid="stSidebar"] {
    background-color: #ffffff;
    border-right: 1px solid #e2e8f0;
}
</style>
"""
st.markdown(CUSTOM_CSS, unsafe_allow_html=True)

st.markdown('<div class="main-title">📊 Universal Data-to-Dashboard</div>', unsafe_allow_html=True)
st.markdown('<div class="subtitle">Upload any CSV or Excel file, and ask questions in plain English to generate dynamic dashboards.</div>', unsafe_allow_html=True)

with st.sidebar:
    st.header("⚙️ Settings")
    use_gemini = st.toggle("Use Gemini (Free Tier)", value=True)
    gemini_model = st.selectbox("Gemini Model", ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-1.5-flash"])
    st.divider()
    use_groq = st.toggle("Use Groq (Open Source)", value=False)
    groq_model = st.selectbox("Groq Model", ["llama-3.3-70b-versatile", "llama-3.1-8b-instant", "mixtral-8x7b-32768"])

# Fetch API Keys securely from the .env file
gemini_api_key = os.getenv("GEMINI_API_KEY", "")
groq_api_key = os.getenv("GROQ_API_KEY", "")

st.markdown("---")
# 1. File Type Selection
st.markdown("### 1. Select Data Profile")
data_type = st.radio(
    "What kind of data are you uploading?",
    ["Structured Data (CSV, Excel)", "Unstructured Document (PDF)"],
    horizontal=True
)

if data_type == "Structured Data (CSV, Excel)":
    allowed_types = ["csv", "xlsx"]
else:
    allowed_types = ["pdf"]

# 2. File Upload
st.markdown("### 2. Upload Files")
uploaded_files = st.file_uploader(f"Upload {', '.join(allowed_types).upper()} files", type=allowed_types, accept_multiple_files=True)

if uploaded_files:
    # 2. Ingestion & Animation (Cache to prevent re-reading on chat)
    file_names = [f.name for f in uploaded_files]
    if "uploaded_file_names" not in st.session_state or st.session_state.uploaded_file_names != file_names:
        with st.spinner("Reading and analyzing your files..."):
            try:
                # Setup in-memory DuckDB
                con = duckdb.connect(":memory:")
                st.session_state.con = con
                schema_strings = []
                
                for uploaded_file in uploaded_files:
                    uploaded_file.seek(0)
                    if uploaded_file.name.endswith(".csv") or uploaded_file.name.endswith(".txt"):
                        df = pd.read_csv(uploaded_file)
                    elif uploaded_file.name.endswith(".xlsx"):
                        df = pd.read_excel(uploaded_file)
                    elif uploaded_file.name.endswith(".pdf"):
                        import PyPDF2
                        reader = PyPDF2.PdfReader(uploaded_file)
                        raw_text = ""
                        for page in reader.pages:
                            raw_text += page.extract_text() + "\n"
                        
                        from src.nl_to_sql import extract_table_from_text
                        import json
                        
                        with st.spinner(f"Extracting structured data from {uploaded_file.name} using AI..."):
                            json_str = extract_table_from_text(
                                raw_text,
                                use_gemini=use_gemini, gemini_api_key=gemini_api_key, gemini_model=gemini_model,
                                use_groq=use_groq, groq_api_key=groq_api_key, groq_model=groq_model
                            )
                            
                            if "[" in json_str and "]" in json_str:
                                json_str = json_str[json_str.find("["):json_str.rfind("]")+1]
                                
                            data_list = json.loads(json_str)
                            df = pd.DataFrame(data_list)
                    else:
                        continue
                    
                    # Clean table name
                    table_name = re.sub(r'[^a-zA-Z0-9_]', '_', uploaded_file.name.split('.')[0]).lower()
                    
                    # Store df locally to register
                    con.register(table_name, df)
                    
                    # Extract schema
                    schema_df = con.execute(f"DESCRIBE {table_name}").df()
                    columns_info = [f"{row['column_name']} ({row['column_type']})" for _, row in schema_df.iterrows()]
                    schema_strings.append(f"Table '{table_name}': {', '.join(columns_info)}")
                
                st.session_state.schema_string = "\n\n".join(schema_strings)
                st.session_state.uploaded_file_names = file_names
                st.session_state.chat_history = []
                
                # Calculate metrics for structured data
                if data_type == "Structured Data (CSV, Excel)":
                    total_rows = 0
                    total_cols = 0
                    for t in schema_strings:
                        table_name = t.split("'")[1]
                        rows = con.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
                        total_rows += rows
                        cols_count = len(t.split("(")) - 1
                        total_cols += cols_count
                    st.session_state.total_rows = total_rows
                    st.session_state.total_cols = total_cols
                    st.session_state.is_structured = True
                else:
                    st.session_state.is_structured = False
                
                # Generate suggestions
                st.session_state.suggestions = generate_suggestions(
                    st.session_state.schema_string,
                    use_gemini=use_gemini, gemini_api_key=gemini_api_key, gemini_model=gemini_model,
                    use_groq=use_groq, groq_api_key=groq_api_key, groq_model=groq_model
                )
                time.sleep(1) # Fake animation delay for effect
            except Exception as e:
                st.error(f"Error reading files: {e}")
                st.stop()
    
    con = st.session_state.con

    st.markdown('<div class="success-msg">✅ Indeed!! I have read your files and I am ready to turn your data into insights.</div>', unsafe_allow_html=True)
    
    if st.session_state.get("is_structured", False):
        col1, col2, col3 = st.columns(3)
        col1.metric("Tables Loaded", len(file_names))
        col2.metric("Total Rows", f"{st.session_state.total_rows:,}")
        col3.metric("Total Columns", st.session_state.total_cols)
        st.markdown("<br>", unsafe_allow_html=True)
    
    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []
        
    if "current_question" not in st.session_state:
        st.session_state.current_question = None

    # 3. Chat Interface
    question = st.chat_input("Ask a question about your data (e.g., 'show me revenue by category')")
    
    # Display suggestions if they exist
    if st.session_state.get("suggestions") and not question:
        st.markdown("**💡 Try asking:**")
        cols = st.columns(len(st.session_state.suggestions))
        for i, sugg in enumerate(st.session_state.suggestions):
            if cols[i].button(sugg, use_container_width=True):
                question = sugg

    if question:
        st.session_state.show_report = False # Reset report on new question
        with st.spinner("Thinking..."):
            # Pass schema and history to the SQL generator
            try:
                result = generate_sql(
                    question, 
                    schema=st.session_state.schema_string, 
                    history=st.session_state.chat_history,
                    use_gemini=use_gemini, 
                    gemini_api_key=gemini_api_key, 
                    gemini_model=gemini_model,
                    use_groq=use_groq,
                    groq_api_key=groq_api_key,
                    groq_model=groq_model
                )
                sql = result.sql
                source = result.source
            except Exception as e:
                st.error(f"AI Error: {e}")
                st.stop()
            
            if not is_safe_select(sql):
                st.error("Unsafe SQL blocked. Only SELECT queries are allowed.")
                st.stop()
            
            try:
                res_df = con.execute(sql).df()
            except Exception as exc:
                st.warning(f"⚠️ SQL execution failed. Attempting self-healing... ({exc})")
                error_msg = str(exc)
                try:
                    result = generate_sql(
                        question, 
                        schema=st.session_state.schema_string, 
                        history=st.session_state.chat_history,
                        error_feedback=error_msg,
                        use_gemini=use_gemini, gemini_api_key=gemini_api_key, gemini_model=gemini_model,
                        use_groq=use_groq, groq_api_key=groq_api_key, groq_model=groq_model
                    )
                    sql = result.sql
                    source = result.source + " (Self-Healed)"
                    res_df = con.execute(sql).df()
                except Exception as final_exc:
                    st.error(f"❌ SQL execution failed after self-healing attempt: {final_exc}")
                    st.stop()
            # Store results in session state to persist across button clicks
            st.session_state.current_sql = sql
            st.session_state.current_source = source
            st.session_state.current_df = res_df
            st.session_state.current_question = question
            
            # Append to history
            st.session_state.chat_history.append({"role": "user", "content": question})
            st.session_state.chat_history.append({"role": "assistant", "content": sql})
            
            # Keep history trimmed to last 100 questions (200 messages)
            if len(st.session_state.chat_history) > 200:
                st.session_state.chat_history = st.session_state.chat_histy[-200:]

    # Display full chat history
    for i, msg in enumerate(st.session_state.chat_history):
        if msg["role"] == "user":
            with st.chat_message("user"):
                st.write(msg["content"])
        else:
            with st.chat_message("assistant"):
                st.subheader("Generated SQL")
                st.markdown(f'<div class="sql-box">{msg["content"]}</div>', unsafe_allow_html=True)
                
                # If this is the LAST assistant message, also show the Data Result and View Report button
                if i == len(st.session_state.chat_history) - 1 and "current_df" in st.session_state:
                    st.caption(f"Source: {st.session_state.current_source}")
                    st.subheader("Data Result")
                    st.dataframe(st.session_state.current_df, use_container_width=True)
                    
                    if st.button("📊 View Report", type="primary"):
                        st.session_state.show_report = True

    # 4. Dashboard Report Phase
    if st.session_state.get("show_report", False) and "current_df" in st.session_state:
        res_df = st.session_state.current_df
        st.markdown("---")
        st.markdown(f"### 📈 Dashboard Report: {st.session_state.current_question}")
        
        if res_df.empty or len(res_df.columns) < 2:
            st.info("Not enough data to generate visual charts.")
        else:
            cols = list(res_df.columns)
            num_cols = [c for c in cols if pd.api.types.is_numeric_dtype(res_df[c])]
            txt_cols = [c for c in cols if not pd.api.types.is_numeric_dtype(res_df[c])]
            
            x_col = None
            y_col = None
            if txt_cols and num_cols:
                x_col = txt_cols[0]
                y_col = num_cols[0]
            elif len(num_cols) >= 2:
                # If everything is numeric (like hour of day vs total orders)
                x_col = num_cols[0]
                y_col = num_cols[1]
                
            if x_col and y_col:
                c1, c2 = st.columns(2)
                
                # Chart 1: Bar chart
                bar_df = res_df.head(15) # Limit bars for readability
                # Don't color by x_col if it's numeric to avoid continuous scale clutter
                color_col = x_col if x_col in txt_cols else None
                fig1 = px.bar(bar_df, x=x_col, y=y_col, title=f"{y_col} by {x_col}", color=color_col)
                c1.plotly_chart(fig1, use_container_width=True)
                
                # Chart 2: Pie chart (only if x is categorical or has few unique values)
                if res_df[x_col].nunique() <= 24:
                    fig2 = px.pie(bar_df, names=x_col, values=y_col, title=f"Distribution of {y_col}", hole=0.4)
                    c2.plotly_chart(fig2, use_container_width=True)
                else:
                    # Scatter plot fallback for high cardinality numeric data
                    fig2 = px.scatter(bar_df, x=x_col, y=y_col, title=f"Scatter of {y_col} vs {x_col}")
                    c2.plotly_chart(fig2, use_container_width=True)
                
                # Chart 3: Line chart (if applicable or if x is numeric like 'hour')
                if (x_col in num_cols) or any(kw in x_col.lower() for kw in ['date', 'month', 'year', 'day', 'time', 'hour']):
                    st.markdown("#### Trend Analysis")
                    line_df = res_df.sort_values(by=x_col)
                    fig3 = px.line(line_df, x=x_col, y=y_col, markers=True, title=f"Trend over {x_col}")
                    st.plotly_chart(fig3, use_container_width=True)
            else:
                st.warning("Could not automatically determine chart axes. The query needs to return at least two distinct columns.")