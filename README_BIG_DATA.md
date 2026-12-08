# Pharmacy Big Data Setup

This version keeps the existing PyQt6 pharmacy screens and MongoDB services,
but the analysis module now uses PySpark and Spark MLlib FP-Growth.

## 1. Requirements

- Python 3.10 or newer
- MongoDB running locally or a MongoDB Atlas connection
- Java 17 (set `JAVA_HOME` on Windows)

Spark and the Python worker communicate locally. If Windows Defender Firewall
asks for access to `python.exe` or `java.exe`, allow access on **Private
networks**.

From the project directory:

```bash
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
```

Set the connection in Windows PowerShell when MongoDB is not local:

```powershell
$env:PHARMACY_MONGODB_URI="mongodb://localhost:27017"
$env:PHARMACY_DATABASE_NAME="pharmacy_decision_support"
```

## 2. Generate the large dataset

Back up the MongoDB database first. The generator reads the existing active
branches, medicines, cashiers and current selling prices, then inserts 100,000
historical invoices without reducing live inventory.

```bash
python -m scripts.generate_big_sales --invoices 100000 --days 730
```

Safe re-generation removes only records previously created by this generator:

```bash
python -m scripts.generate_big_sales --invoices 100000 --days 730 --replace-synthetic
```

To export MongoDB Extended JSON instead of inserting records:

```bash
python -m scripts.generate_big_sales --invoices 100000 --days 730 --no-insert --export big_sales.jsonl
```

## 3. Run the system

```bash
python main.py
```

Open **Big Data Analysis** as Manager. Spark starts only when this page runs its
analysis, so ordinary sales and inventory screens are not delayed by Spark.

Architecture: **MongoDB → PySpark DataFrames → MLlib FP-Growth → PyQt6 dashboard**.

The generated data contains deliberate repeated medicine combinations so the
FP-Growth results show meaningful support, confidence and lift values.
