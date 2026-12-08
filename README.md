# Multi-Branch Pharmacy Warehouse & Decision Support System

A desktop **Pharmacy Warehouse, Multi-Branch Inventory, POS Sales, and Big-Data Decision Support System** built with **Python**, **PyQt6**, **MongoDB**, and **PySpark MLlib (FP-Growth)**.

Developed as a university Database Management & Analysis (CST-8310) project, this application connects central warehouse operations with multiple retail pharmacy branches while providing real-time inventory alerts, expiry management, interactive geographic visualization, and market-basket association rule mining.

---

## Key Features

### Role-Based Access Control
- **Secure Authentication** with `bcrypt` password hashing and branch-status validation.
- **Manager Role**: Full access to executive dashboard, branches, users, suppliers, medicine catalog, central warehouse receiving, stock transfers, inventory decision support, reports, and big-data analytics.
- **Cashier Role**: Scoped to their assigned active branch for POS sales, branch inventory lookup, sales history, and incoming stock transfer confirmations.

### Warehouse & Multi-Branch Inventory
- **Medicine & Category Catalog**: CRUD management with auto-generated codes, dosage/strength metadata, and medicine photo gallery.
- **Central Warehouse Receiving**: Supplier goods-received vouchers, batch tracking, purchase/selling prices, and receipt history.
- **Stock Transfers**: Dispatch stock batches from warehouse to branches (or between branches) with branch-side Receive / Reject workflows and live notifications.
- **Branch Inventory Monitoring**: Paginated MongoDB queries, minimum-stock thresholds per branch, and status classification (*Normal*, *Near Minimum*, *Low Stock*, *Out of Stock*).

### Point of Sale (POS) & Reporting
- **Live Stock-Aware POS**: Excludes expired or zero-stock batches, enforces decimal monetary precision, generates per-branch sequential invoices (`INV-BR01-000001`), and updates branch stock atomically.
- **Sales Records & Receipt Viewer**: Filterable invoice history by branch, date range, payment method, and cashier.
- **Reports & CSV Export**: Sales, branch inventory, warehouse inventory, receipt history, stock transfers, expiry risk, and decision summary reports.

### Decision Support & Big Data Analytics
- **Executive Dashboard**: KPI cards, native PyQt6 sales trend & category donut charts, low-stock/expiry alerts, and an interactive **Folium** branch map of Myanmar (*Yangon, Mandalay, Nay Pyi Taw, Mawlamyine, Taunggyi*).
- **Inventory Decision Support**: Automated restock planning, expiry action tracking (*Expired* / *Near Expiry* / *Valid*), and restock request creation.
- **Big Data Market-Basket Analysis**: On-demand **PySpark MLlib FP-Growth** engine computing frequent itemsets and association rules (**Support**, **Confidence**, **Lift**) to uncover medicine bundle and cross-selling opportunities.

---

## Architecture

```mermaid
flowchart LR
    UI["PyQt6 Desktop UI\n(ui/)"] --> SVC["Service Layer\n(modules/)"]
    SVC --> MONGO["PyMongo Client\n(database/)"]
    MONGO --> DB[("MongoDB\npharmacy_decision_support")]
    SVC --> SPARK["PySpark MLlib FP-Growth\n(on-demand)"]
    DB --> SPARK
    SPARK --> UI
```

---

## Tech Stack

| Layer | Technology |
| --- | --- |
| Desktop UI | Python 3.10+, PyQt6, PyQt6-WebEngine |
| Database | MongoDB, PyMongo (`bson.json_util`) |
| Big Data & Mining | Apache Spark (`pyspark`), Spark MLlib `FPGrowth` |
| Geospatial Map | Folium (rendered in `QWebEngineView`) |
| Security | `bcrypt` password hashing |

---

## Project Structure

```text
Pharmacy_Warehouse/
├── main.py                              # Application entry point
├── requirements.txt                     # Python dependencies
├── .env.example                         # Environment configuration template
├── README.md                            # Project overview & setup guide
├── README_BIG_DATA.md                   # Detailed PySpark & synthetic dataset guide
├── SYSTEM_API_AND_DATA_ANALYSIS.txt     # API, cleaning & data-mining documentation
├── assets/
│   ├── medicine_photos/                 # Medicine product images
│   └── system_photos/                   # Application logo
├── database/
│   └── mongo_connection.py              # Shared MongoDB client & .env loader
├── modules/                             # Business logic, MongoDB services & PySpark engine
├── ui/                                  # PyQt6 windows, dialogs & custom charts
├── scripts/
│   ├── seed_database.py                 # Import seed collections into MongoDB
│   ├── import_medicine_photos.py        # Match & store medicine photos in MongoDB
│   └── generate_big_sales.py            # Generate 100,000+ synthetic sales invoices
└── pharmacy_database/                   # MongoDB Extended JSON seed dataset (~2.6 MB)
```

---

## Prerequisites

- **Python 3.10+**
- **MongoDB** (local Community Server or MongoDB Atlas URI)
- **Java 17** (`JAVA_HOME` configured) — required only when running the **Big Data Analysis** (PySpark FP-Growth) module

---

## Getting Started

### 1. Clone the repository & create a virtual environment

```bash
git clone https://github.com/<your-username>/<your-repo-name>.git
cd <your-repo-name>

python -m venv .venv
```

Activate the virtual environment:

- **Windows (PowerShell):**
  ```powershell
  .\.venv\Scripts\Activate.ps1
  ```
- **macOS / Linux:**
  ```bash
  source .venv/bin/activate
  ```

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

### 2. Configure environment variables

Copy `.env.example` to `.env` and adjust the values if your MongoDB server is not on `localhost:27017`:

```powershell
Copy-Item .env.example .env
```

```env
PHARMACY_MONGODB_URI=mongodb://localhost:27017
PHARMACY_DATABASE_NAME=pharmacy_decision_support
SPARK_MASTER=local[2]
SPARK_DRIVER_MEMORY=2g
```

> `.env` is loaded automatically on startup and is excluded from Git via `.gitignore`.

### 3. Seed the MongoDB database

Import all 16 sample collections from `pharmacy_database/` into MongoDB:

```bash
python -m scripts.seed_database
```

To replace existing collections with a clean copy of the seed data:

```bash
python -m scripts.seed_database --drop
```

### 4. Import medicine photos (optional)

Match the images in `assets/medicine_photos/` to medicine documents in MongoDB:

```bash
python -m scripts.import_medicine_photos
```

### 5. Generate the large synthetic dataset for Big Data Analysis (optional)

The base seed includes ~2,031 sales records to keep the repository lightweight. To benchmark PySpark FP-Growth at scale, generate 100,000 realistic historical invoices across all active branches without affecting live stock:

```bash
python -m scripts.generate_big_sales --invoices 100000 --days 730
```

See [README_BIG_DATA.md](README_BIG_DATA.md) for safe regeneration and export flags.

### 6. Run the application

```bash
python main.py
```

---

## Sample Accounts

The seed dataset (`pharmacy_database/pharmacy_decision_support.users.json`) includes sample users:

- **Manager**: `manager`
- **Cashiers**: `cashier1` through `cashier10` (assigned across the 5 branches)

To create a new Manager account or reset credentials locally, you can manage users from **User Management** inside the Manager workspace or use `modules/user_service.py`.

---

## Additional Documentation

- [Big Data & PySpark Setup Guide](README_BIG_DATA.md)
- [System API, Data Cleaning & Analysis Notes](SYSTEM_API_AND_DATA_ANALYSIS.txt)

---

## License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.
