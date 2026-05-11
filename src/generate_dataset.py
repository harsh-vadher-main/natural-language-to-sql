from __future__ import annotations

import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
DB_PATH = DATA_DIR / "healthcare.duckdb"

DEPARTMENTS = ["Cardiology", "Neurology", "Orthopedics", "Oncology", "Emergency", "Pediatrics", "General Medicine", "Radiology", "Surgery", "ICU"]
DIAGNOSES = ["Hypertension", "Diabetes", "Fracture", "Stroke", "Pneumonia", "Asthma", "Heart Failure", "Migraine", "Appendicitis", "Kidney Disease", "Cancer Screening"]
INSURANCE_TYPES = ["Private", "Government", "Self Pay", "Corporate", "TPA"]
PAYERS = ["Aetna", "UnitedHealth", "BlueCross", "Cigna", "Medicare", "Medicaid", "Star Health", "HDFC Ergo"]
CLAIM_STATUS = ["Approved", "Denied", "Pending", "Under Review"]
VISIT_TYPES = ["Outpatient", "Inpatient", "Emergency", "Telehealth"]
FIRST_NAMES = ["Aarav", "Isha", "Rohan", "Neha", "Vikram", "Priya", "Karan", "Meera"]
LAST_NAMES = ["Patel", "Shah", "Mehta", "Rao", "Nair", "Kapoor"]
CITIES = ["Ahmedabad", "Mumbai", "Delhi", "Bengaluru", "Pune", "Hyderabad", "Chennai", "Jaipur"]
STATES = ["Gujarat", "Maharashtra", "Delhi", "Karnataka", "Telangana", "Tamil Nadu", "Rajasthan"]


def rand_date(start: datetime, end: datetime) -> datetime:
    return start + timedelta(days=random.randint(0, (end - start).days), hours=random.randint(0, 23))

def create_duckdb() -> None:
    if DB_PATH.exists():
        DB_PATH.unlink()
    con = duckdb.connect(str(DB_PATH))
    con.execute("CREATE TABLE patients AS SELECT * FROM read_csv_auto(?)", [str(DATA_DIR / "patients.csv")])
    con.execute("CREATE TABLE doctors AS SELECT * FROM read_csv_auto(?)", [str(DATA_DIR / "doctors.csv")])
    con.execute("CREATE TABLE encounters AS SELECT * FROM read_csv_auto(?)", [str(DATA_DIR / "encounters.csv")])
    con.execute("CREATE TABLE claims AS SELECT * FROM read_csv_auto(?)", [str(DATA_DIR / "claims.csv")])
    con.execute("""
        CREATE VIEW hospital_analytics AS
        SELECT e.encounter_id, e.patient_id, p.patient_name, p.gender, p.city, p.state, p.insurance_type,
               e.doctor_id, d.doctor_name, d.experience_years, e.department, e.visit_type, e.diagnosis,
               CAST(e.admission_date AS DATE) AS admission_date,
               STRFTIME(CAST(e.admission_date AS DATE), '%Y-%m') AS admission_month,
               e.length_of_stay, e.total_charge, e.readmitted_30_days, e.bed_days,
               c.payer, c.claim_status, c.claim_amount, c.paid_amount, c.denied_amount,
               CAST(c.claim_date AS DATE) AS claim_date
        FROM encounters e
        JOIN patients p ON e.patient_id = p.patient_id
        JOIN doctors d ON e.doctor_id = d.doctor_id
        JOIN claims c ON e.encounter_id = c.encounter_id
    """)
    con.close()


def generate() -> None:
    random.seed(42)
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    doctors = []
    with open(DATA_DIR / "doctors.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["doctor_id", "doctor_name", "department", "specialization", "experience_years"])
        for i in range(1, 61):
            dept = random.choice(DEPARTMENTS)
            name = f"Dr. {random.choice(FIRST_NAMES)} {random.choice(LAST_NAMES)}"
            row = [i, name, dept, dept, random.randint(2, 32)]
            doctors.append({"doctor_id": i, "department": dept})
            writer.writerow(row)

    with open(DATA_DIR / "patients.csv", "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["patient_id", "patient_name", "gender", "date_of_birth", "city", "state", "insurance_type"])
        for i in range(1, 1001):
            dob = datetime(random.randint(1932, 2023), random.randint(1, 12), random.randint(1, 28)).date()
            writer.writerow([i, f"Patient {i:04d}", random.choice(["Male", "Female", "Other"]), dob, random.choice(CITIES), random.choice(STATES), random.choice(INSURANCE_TYPES)])

    start = datetime(2024, 1, 1)
    end = datetime(2026, 4, 20)
    with open(DATA_DIR / "encounters.csv", "w", newline="") as fe, open(DATA_DIR / "claims.csv", "w", newline="") as fc:
        encounters = csv.writer(fe)
        claims = csv.writer(fc)
        encounters.writerow(["encounter_id", "patient_id", "doctor_id", "department", "visit_type", "diagnosis", "admission_date", "discharge_date", "length_of_stay", "total_charge", "readmitted_30_days", "bed_days"])
        claims.writerow(["claim_id", "encounter_id", "payer", "claim_status", "claim_amount", "paid_amount", "denied_amount", "claim_date"])
        for eid in range(1, 5001):
            doctor = random.choice(doctors)
            visit_type = random.choices(VISIT_TYPES, weights=[45, 25, 20, 10])[0]
            admission_date = rand_date(start, end)
            los = random.randint(1, 14) if visit_type == "Inpatient" else (random.choice([0, 1, 1, 2, 3]) if visit_type == "Emergency" else 0)
            base = {"Outpatient": random.randint(800, 4500), "Telehealth": random.randint(500, 2500), "Emergency": random.randint(5000, 35000), "Inpatient": random.randint(25000, 180000)}[visit_type]
            total_charge = round(base * random.choice([1, 1, 1.2, 1.5, 2.0]) + los * random.randint(4000, 15000), 2)
            readmitted = random.choices([0, 1], weights=[88, 12])[0] if visit_type in ["Inpatient", "Emergency"] else random.choices([0, 1], weights=[97, 3])[0]
            status = random.choices(CLAIM_STATUS, weights=[70, 10, 12, 8])[0]
            claim_amount = round(total_charge * random.uniform(0.55, 0.95), 2)
            paid_amount = 0 if status != "Approved" else round(claim_amount * random.uniform(0.75, 1.0), 2)
            denied_amount = claim_amount if status == "Denied" else 0
            encounters.writerow([eid, random.randint(1, 1000), doctor["doctor_id"], doctor["department"], visit_type, random.choice(DIAGNOSES), admission_date.date(), (admission_date + timedelta(days=los)).date(), los, total_charge, readmitted, los])
            claims.writerow([eid, eid, random.choice(PAYERS), status, claim_amount, paid_amount, denied_amount, (admission_date + timedelta(days=random.randint(1, 10))).date()])
    create_duckdb()
    print(f"Generated CSV files and DuckDB database at {DB_PATH}")


if __name__ == "__main__":
    generate()
