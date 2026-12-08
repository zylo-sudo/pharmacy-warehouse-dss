from __future__ import annotations

import os
import sys
from collections import defaultdict
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from itertools import combinations
from threading import Lock
from time import monotonic
from typing import Any

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import PyMongoError

from database.mongo_connection import get_database

ANALYSIS_FIX_VERSION = "2026.08.19-fast-dashboard-with-on-demand-fp-growth"

_spark_session = None
_spark_lock = Lock()
_dashboard_cache: dict[tuple, tuple[tuple, float, dict]] = {}
_dashboard_cache_lock = Lock()
_fp_cache: dict[tuple, tuple[tuple, float, dict]] = {}
_CACHE_SECONDS = 300


class SparkSetupError(RuntimeError):
    """Raised when Java or PySpark is unavailable on the computer."""


def _to_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _to_float(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _normalise_date(value: date | datetime | str | None) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    for date_format in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(str(value).strip(), date_format).date()
        except ValueError:
            continue
    return None


def _normalise_datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value.replace(tzinfo=None)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(
                tzinfo=None
            )
        except ValueError:
            return None
    return None


def _build_match(
    branch_id: int | None = None,
    start_date: date | datetime | str | None = None,
    end_date: date | datetime | str | None = None,
) -> dict[str, Any]:
    query: dict[str, Any] = {"status": "Completed"}
    if branch_id not in (None, "", 0, "0"):
        query["branch_id"] = _to_int(branch_id)

    start = _normalise_date(start_date)
    end = _normalise_date(end_date)
    if start or end:
        date_filter: dict[str, datetime] = {}
        if start:
            date_filter["$gte"] = datetime(
                start.year, start.month, start.day, tzinfo=timezone.utc
            )
        if end:
            next_day = end + timedelta(days=1)
            date_filter["$lt"] = datetime(
                next_day.year, next_day.month, next_day.day, tzinfo=timezone.utc
            )
        query["sale_date"] = date_filter
    return query


def _get_spark():
    global _spark_session
    if _spark_session is not None:
        return _spark_session
    with _spark_lock:
        if _spark_session is not None:
            return _spark_session
        try:
            # Spark launches separate Python worker processes.  On Windows the
            # `python` command on PATH can point at a different installation
            # from the interpreter running this PyQt application.  Force both
            # the driver and workers to use this exact executable.
            python_executable = os.path.abspath(sys.executable)
            os.environ["PYSPARK_PYTHON"] = python_executable
            os.environ["PYSPARK_DRIVER_PYTHON"] = python_executable
            os.environ.setdefault("SPARK_LOCAL_IP", "127.0.0.1")

            from pyspark.sql import SparkSession

            _spark_session = (
                SparkSession.builder.appName("PharmacyDecisionSupport")
                # Two workers are enough for a laptop demonstration and are
                # more reliable than creating one worker per logical CPU.
                .master(os.getenv("SPARK_MASTER", "local[2]"))
                .config("spark.driver.memory", os.getenv("SPARK_DRIVER_MEMORY", "2g"))
                .config("spark.driver.host", "127.0.0.1")
                .config("spark.driver.bindAddress", "127.0.0.1")
                .config("spark.pyspark.python", python_executable)
                .config("spark.pyspark.driver.python", python_executable)
                .config("spark.sql.session.timeZone", "UTC")
                .config("spark.ui.enabled", "false")
                .getOrCreate()
            )
            _spark_session.sparkContext.setLogLevel("WARN")
            return _spark_session
        except (ImportError, RuntimeError, OSError) as error:
            raise SparkSetupError(
                "PySpark could not start. Install Java 17 and the packages in "
                "requirements.txt, then restart the application. "
                f"Technical detail: {error}"
            ) from error


def stop_spark_session() -> None:
    global _spark_session
    with _spark_lock:
        if _spark_session is not None:
            _spark_session.stop()
            _spark_session = None


def create_analysis_indexes() -> None:
    collection = get_database()["sales_records"]
    collection.create_index(
        [("status", ASCENDING), ("branch_id", ASCENDING), ("sale_date", DESCENDING)],
        name="analysis_status_branch_date",
    )
    collection.create_index(
        [("items.medicine_id", ASCENDING)], name="analysis_medicine_id"
    )


def get_active_branches() -> list[dict]:
    try:
        return list(
            get_database()["branches"]
            .find(
                {"status": "Active"},
                {"_id": 0, "branch_id": 1, "branch_code": 1, "branch_name": 1},
            )
            .sort("branch_name", ASCENDING)
        )
    except PyMongoError as error:
        print(f"Analysis branch load error: {error}")
        return []


def _medicine_key(item: dict) -> str:
    name = str(item.get("medicine_name") or "").strip()
    if not name:
        return ""
    return f"{item.get('medicine_id', '')}|{item.get('medicine_code', '')}|{name}"


def _display_name(key: str) -> str:
    return key.split("|", 2)[-1]


def _load_sales_rows(
    branch_id: int | None,
    start_date: date | datetime | str | None,
    end_date: date | datetime | str | None,
) -> tuple[list[tuple], list[tuple], list[tuple]]:
    """Extract MongoDB documents once, grouping legacy line records by invoice."""
    projection = {
        "_id": 1,
        "invoice_number": 1,
        "branch_id": 1,
        "sale_date": 1,
        "grand_total": 1,
        "subtotal": 1,
        "items": 1,
        "medicine_id": 1,
        "medicine_code": 1,
        "medicine_name": 1,
        "quantity": 1,
        "unit_price": 1,
        "line_total": 1,
    }
    # Invoice numbers are sequential PER BRANCH, so the transaction key
    # must include branch_id. Otherwise BR01-000001 and BR02-000001
    # would incorrectly become one purchase basket.
    invoices: dict[tuple[int | None, str], dict] = {}
    cursor = get_database()["sales_records"].find(
        _build_match(branch_id, start_date, end_date), projection
    ).batch_size(2000)
    for sale in cursor:
        sale_branch_id = _to_int(sale.get("branch_id"))
        invoice_number = str(sale.get("invoice_number") or sale.get("_id"))
        transaction_key = (sale_branch_id, invoice_number)

        invoice = invoices.setdefault(
            transaction_key,
            {
                "invoice_number": invoice_number,
                "branch_id": sale_branch_id,
                "sale_date": _normalise_datetime(sale.get("sale_date")),
                "revenue": _to_float(
                    sale.get("grand_total", sale.get("subtotal", 0))
                ),
                "items": [],
            },
        )
        items = sale.get("items")
        if not isinstance(items, list) or not items:
            items = [
                {
                    "medicine_id": sale.get("medicine_id"),
                    "medicine_code": sale.get("medicine_code"),
                    "medicine_name": sale.get("medicine_name"),
                    "quantity": sale.get("quantity", 1),
                    "unit_price": sale.get("unit_price", 0),
                    "line_total": sale.get("line_total", 0),
                }
            ]
        invoice["items"].extend(items)

    medicine_ids = {
        _to_int(item.get("medicine_id"))
        for invoice in invoices.values()
        for item in invoice["items"]
        if item.get("medicine_id") is not None
    }
    medicine_categories = {
        _to_int(medicine.get("medicine_id")): _to_int(
            medicine.get("category_id")
        )
        for medicine in get_database()["medicines"].find(
            {"medicine_id": {"$in": list(medicine_ids)}},
            {"_id": 0, "medicine_id": 1, "category_id": 1},
        )
    }
    category_names = {
        _to_int(category.get("category_id")): str(
            category.get("category_name") or ""
        ).strip()
        for category in get_database()["medicine_categories"].find(
            {"category_id": {"$in": list(medicine_categories.values())}},
            {"_id": 0, "category_id": 1, "category_name": 1},
        )
    }

    invoice_rows: list[tuple] = []
    item_rows: list[tuple] = []
    basket_rows: list[tuple] = []
    for _transaction_key, invoice in invoices.items():
        invoice_number = invoice["invoice_number"]
        sale_date = invoice["sale_date"]
        if sale_date is None:
            continue
        invoice_rows.append(
            (invoice_number, invoice["branch_id"], sale_date, float(invoice["revenue"]))
        )
        basket: set[str] = set()
        for item in invoice["items"]:
            key = _medicine_key(item)
            if not key:
                continue
            quantity = max(0, _to_int(item.get("quantity")))
            line_total = _to_float(item.get("line_total"))
            if not line_total:
                line_total = quantity * _to_float(item.get("unit_price"))
            item_rows.append(
                (
                    invoice_number,
                    _to_int(item.get("medicine_id")),
                    str(item.get("medicine_code") or ""),
                    _display_name(key),
                    quantity,
                    float(line_total),
                    str(
                        item.get("category_name")
                        or category_names.get(
                            medicine_categories.get(_to_int(item.get("medicine_id")), 0),
                            "",
                        )
                        or "Uncategorized"
                    ),
                )
            )
            basket.add(key)
        if basket:
            basket_rows.append((invoice_number, sorted(basket)))
    return invoice_rows, item_rows, basket_rows


def _empty_overview() -> dict:
    return {
        "total_revenue": 0.0,
        "total_invoices": 0,
        "units_sold": 0,
        "average_invoice": 0.0,
        "top_medicines": [],
        "category_sales": [],
        "top_branch": None,
        "branch_sales": [],
        "daily_sales": [],
        "sales_period": "daily",
        "engine": "PySpark",
    }


def _analyse_overview(invoice_rows: list[tuple], item_rows: list[tuple]) -> dict:
    """Calculate dashboard totals in one local pass.

    Spark MLlib is still used for FP-Growth.  Small grouped dashboard results
    do not benefit from repeatedly creating two Spark DataFrames and launching
    several separate jobs, especially on Windows.  A single pass is much
    faster for the roughly 100k invoices used by this desktop application.
    """
    if not invoice_rows:
        return _empty_overview()
    overview = _empty_overview()
    total_revenue = sum(row[3] for row in invoice_rows)
    overview.update(
        {
            "total_revenue": round(total_revenue, 2),
            "total_invoices": len(invoice_rows),
            "average_invoice": round(total_revenue / len(invoice_rows), 2),
        }
    )

    medicine_totals: dict[tuple, dict] = {}
    current_invoice = None
    medicines_seen_in_invoice: set[tuple] = set()
    category_totals: dict[str, dict] = defaultdict(
        lambda: {"quantity": 0, "revenue": 0.0}
    )
    for invoice_number, medicine_id, code, name, quantity, revenue, category in item_rows:
        if invoice_number != current_invoice:
            current_invoice = invoice_number
            medicines_seen_in_invoice.clear()
        medicine_key = (medicine_id, code, name)
        totals = medicine_totals.setdefault(
            medicine_key, {"quantity": 0, "revenue": 0.0, "invoice_count": 0}
        )
        totals["quantity"] += quantity
        totals["revenue"] += revenue
        category_totals[category]["quantity"] += quantity
        category_totals[category]["revenue"] += revenue
        if medicine_key not in medicines_seen_in_invoice:
            totals["invoice_count"] += 1
            medicines_seen_in_invoice.add(medicine_key)

    overview["units_sold"] = sum(
        totals["quantity"] for totals in medicine_totals.values()
    )
    if medicine_totals:
        top_rows = sorted(
            medicine_totals.items(),
            key=lambda entry: (
                entry[1]["quantity"],
                entry[1]["revenue"],
                entry[1]["invoice_count"],
            ),
            reverse=True,
        )[:10]
        overview["top_medicines"] = [
            {
                "medicine_id": key[0],
                "medicine_code": key[1],
                "medicine_name": key[2],
                "quantity": int(totals["quantity"]),
                "revenue": round(totals["revenue"], 2),
                "invoice_count": totals["invoice_count"],
            }
            for key, totals in top_rows
        ]

    overview["category_sales"] = [
        {
            "category_name": category,
            "quantity": int(totals["quantity"]),
            "revenue": round(totals["revenue"], 2),
        }
        for category, totals in sorted(
            category_totals.items(),
            key=lambda entry: entry[1]["revenue"],
            reverse=True,
        )
    ]

    branch_names = {
        _to_int(row.get("branch_id")): str(row.get("branch_name") or "")
        for row in get_database()["branches"].find(
            {}, {"_id": 0, "branch_id": 1, "branch_name": 1}
        )
    }
    branch_totals: dict[int, dict] = defaultdict(
        lambda: {"revenue": 0.0, "invoices": 0}
    )
    first_date = min(row[2] for row in invoice_rows)
    last_date = max(row[2] for row in invoice_rows)
    use_months = (last_date - first_date).days > 45
    trend_totals: dict[str, dict] = defaultdict(
        lambda: {"revenue": 0.0, "invoices": 0}
    )
    for _, branch_id, sale_date, revenue in invoice_rows:
        branch_totals[branch_id]["revenue"] += revenue
        branch_totals[branch_id]["invoices"] += 1
        period = sale_date.strftime("%Y-%m" if use_months else "%Y-%m-%d")
        trend_totals[period]["revenue"] += revenue
        trend_totals[period]["invoices"] += 1

    overview["branch_sales"] = [
        {
            "branch_id": branch_id,
            "branch_name": branch_names.get(branch_id, f"Branch {branch_id}"),
            "revenue": round(totals["revenue"], 2),
            "invoices": totals["invoices"],
        }
        for branch_id, totals in sorted(
            branch_totals.items(),
            key=lambda entry: entry[1]["revenue"],
            reverse=True,
        )
    ]
    if overview["branch_sales"]:
        overview["top_branch"] = overview["branch_sales"][0]
    else:
        overview["top_branch"] = None
    overview["daily_sales"] = [
        {
            "date": period,
            "revenue": round(trend_totals[period]["revenue"], 2),
            "invoices": trend_totals[period]["invoices"],
        }
        for period in sorted(trend_totals)
    ]
    overview["sales_period"] = "monthly" if use_months else "daily"
    return overview


def _sales_version() -> tuple:
    """Cheap insert-aware version token used for the short dashboard cache."""
    collection = get_database()["sales_records"]
    latest = collection.find_one({}, {"_id": 1}, sort=[("_id", DESCENDING)])
    return (
        collection.estimated_document_count(),
        str(latest.get("_id")) if latest else "",
    )


def _analyse_frequent_pairs(
    basket_rows: list[tuple],
    min_support: float | None,
    min_confidence: float | None,
    max_rules: int | None,
) -> dict:
    """Calculate the pair rules shown by the UI without starting Spark.

    The manager screen displays medicine pairs only, so a direct basket pass
    avoids the much more expensive full FP-Growth rule expansion while
    preserving support, confidence, lift, and pair frequency values.
    """
    transaction_count = len(basket_rows)
    item_counts: defaultdict[str, int] = defaultdict(int)
    pair_counts: defaultdict[tuple[str, str], int] = defaultdict(int)

    for _invoice_number, basket in basket_rows:
        unique_items = sorted(set(basket))
        for item in unique_items:
            item_counts[item] += 1
        for first, second in combinations(unique_items, 2):
            pair_counts[(first, second)] += 1

    unique_count = len(item_counts)
    if not transaction_count:
        return {
            "transaction_count": 0,
            "unique_medicine_count": 0,
            "rule_count": 0,
            "rules": [],
            "auto_support": 0.0,
            "auto_confidence": 0.0,
            "analysis_version": ANALYSIS_FIX_VERSION,
            "engine": "Fast frequent-pair analysis",
        }

    auto_support = (
        min(max(_to_float(min_support), 0.000001), 1.0)
        if min_support is not None
        else min(
            1.0,
            max(
                2 / transaction_count,
                0.005 if transaction_count >= 1000 else 0.002,
            ),
        )
    )
    auto_confidence = (
        min(max(_to_float(min_confidence), 0.0), 1.0)
        if min_confidence is not None
        else 0.20
    )

    rules: list[dict] = []
    for (first, second), pair_count in pair_counts.items():
        support = pair_count / transaction_count
        if support < auto_support:
            continue
        first_confidence = pair_count / item_counts[first]
        second_confidence = pair_count / item_counts[second]
        pair_lift = support / (
            (item_counts[first] / transaction_count)
            * (item_counts[second] / transaction_count)
        )

        for antecedent, consequent, confidence in (
            (first, second, first_confidence),
            (second, first, second_confidence),
        ):
            if confidence < auto_confidence:
                continue
            rules.append(
                {
                    "antecedent": _display_name(antecedent),
                    "consequent": _display_name(consequent),
                    "support": round(support, 4),
                    "confidence": round(confidence, 4),
                    "lift": round(pair_lift, 4),
                    "pair_invoices": pair_count,
                    "recommendation": (
                        "Strong bundle opportunity"
                        if pair_lift >= 1.2 and confidence >= 0.5
                        else "Consider cross-selling"
                        if pair_lift > 1.0
                        else "Repeated pair — weak association"
                    ),
                }
            )

    rules.sort(
        key=lambda row: (
            row["pair_invoices"],
            row["support"],
            row["confidence"],
            row["lift"],
        ),
        reverse=True,
    )
    if max_rules is not None:
        rules = rules[: max(1, _to_int(max_rules, 100))]

    return {
        "transaction_count": transaction_count,
        "unique_medicine_count": unique_count,
        "rule_count": len(rules),
        "rules": rules,
        "auto_support": auto_support,
        "auto_confidence": auto_confidence,
        "analysis_version": ANALYSIS_FIX_VERSION,
        "engine": "Fast frequent-pair analysis",
    }


def _analyse_fp_growth(
    spark,
    basket_rows: list[tuple],
    min_support: float | None,
    min_confidence: float | None,
    max_rules: int,
) -> dict:
    transaction_count = len(basket_rows)
    unique_count = len({item for _, basket in basket_rows for item in basket})
    if not transaction_count:
        return {
            "transaction_count": 0,
            "unique_medicine_count": 0,
            "rule_count": 0,
            "rules": [],
            "auto_support": 0.0,
            "auto_confidence": 0.0,
            "analysis_version": ANALYSIS_FIX_VERSION,
            "engine": "PySpark MLlib FP-Growth",
        }

    from pyspark.ml.fpm import FPGrowth
    from pyspark.sql.types import ArrayType, StringType, StructField, StructType

    auto_support = (
        min(max(_to_float(min_support), 0.000001), 1.0)
        if min_support is not None
        else min(1.0, max(2 / transaction_count, 0.005 if transaction_count >= 1000 else 0.002))
    )
    auto_confidence = (
        min(max(_to_float(min_confidence), 0.0), 1.0)
        if min_confidence is not None
        else 0.20
    )
    schema = StructType(
        [
            StructField("invoice_number", StringType(), False),
            StructField("items", ArrayType(StringType(), False), False),
        ]
    )
    baskets = spark.createDataFrame(basket_rows, schema).repartition(
        max(1, min(spark.sparkContext.defaultParallelism, 8))
    )
    model = FPGrowth(
        itemsCol="items", minSupport=auto_support, minConfidence=auto_confidence
    ).fit(baskets)
    pair_frequencies = {
        frozenset(row["items"]): int(row["freq"])
        for row in model.freqItemsets.where("size(items) = 2").collect()
    }
    association_rules = model.associationRules
    raw_rules_df = association_rules.orderBy(
        association_rules.lift.desc(),
        association_rules.confidence.desc(),
    )

    # When max_rules is None (the normal Frequent Purchase Patterns view),
    # return every one-to-one association rule discovered by FP-Growth.
    # A numeric max_rules is still supported for compatibility/API callers.
    if max_rules is not None:
        raw_rules_df = raw_rules_df.limit(max(1, _to_int(max_rules, 100)))

    raw_rules = raw_rules_df.collect()

    rules = []
    for row in raw_rules:
        antecedent = list(row["antecedent"])
        consequent = list(row["consequent"])
        if len(antecedent) != 1 or len(consequent) != 1:
            continue
        pair_count = pair_frequencies.get(
            frozenset((antecedent[0], consequent[0])), 0
        )
        support = pair_count / transaction_count if transaction_count else 0.0
        confidence = float(row["confidence"])
        lift = float(row["lift"])
        rules.append(
            {
                "antecedent": _display_name(antecedent[0]),
                "consequent": _display_name(consequent[0]),
                "support": round(support, 4),
                "confidence": round(confidence, 4),
                "lift": round(lift, 4),
                "pair_invoices": int(pair_count),
                "recommendation": (
                    "Strong bundle opportunity"
                    if lift >= 1.2 and confidence >= 0.5
                    else "Consider cross-selling"
                    if lift > 1.0
                    else "Repeated pair — weak association"
                ),
            }
        )
    rules.sort(
        key=lambda row: (
            row.get("pair_invoices", 0),
            row.get("support", 0),
            row.get("confidence", 0),
        ),
        reverse=True,
    )

    return {
        "transaction_count": transaction_count,
        "unique_medicine_count": unique_count,
        "rule_count": len(rules),
        "rules": rules,
        "auto_support": auto_support,
        "auto_confidence": auto_confidence,
        "analysis_version": ANALYSIS_FIX_VERSION,
        "engine": "PySpark MLlib FP-Growth",
    }


def get_analysis_dashboard(
    branch_id: int | None = None,
    start_date: date | datetime | str | None = None,
    end_date: date | datetime | str | None = None,
    min_support: float | None = None,
    min_confidence: float | None = None,
) -> dict:
    cache_key = (
        _to_int(branch_id) if branch_id not in (None, "", 0, "0") else None,
        str(start_date or ""),
        str(end_date or ""),
        min_support,
        min_confidence,
    )
    version = _sales_version()
    now = monotonic()
    with _dashboard_cache_lock:
        cached = _dashboard_cache.get(cache_key)
        if cached and cached[0] == version and now - cached[1] <= _CACHE_SECONDS:
            return deepcopy(cached[2])

    invoice_rows, item_rows, _basket_rows = _load_sales_rows(
        branch_id, start_date, end_date
    )
    overview = _analyse_overview(invoice_rows, item_rows)

    # The dashboard displays totals, rankings, and trends only. FP-Growth is
    # launched separately from the Frequent Purchase Patterns tab because it
    # starts Spark and is substantially more expensive on large datasets.
    result = {
        "overview": overview,
        "apriori": {
            "analysis_version": ANALYSIS_FIX_VERSION,
            "engine": "PySpark MLlib FP-Growth (on demand)",
        },
    }
    with _dashboard_cache_lock:
        _dashboard_cache[cache_key] = (version, monotonic(), deepcopy(result))
    return result


def get_sales_overview(
    branch_id: int | None = None,
    start_date: date | datetime | str | None = None,
    end_date: date | datetime | str | None = None,
    medicine_limit: int = 10,
) -> dict:
    del medicine_limit
    invoice_rows, item_rows, _ = _load_sales_rows(branch_id, start_date, end_date)
    return _analyse_overview(invoice_rows, item_rows)


def get_fp_growth_analysis(
    branch_id: int | None = None,
    start_date: date | datetime | str | None = None,
    end_date: date | datetime | str | None = None,
    min_support: float | None = None,
    min_confidence: float | None = None,
    max_rules: int | None = None,
) -> dict:
    """Return the fast pair analysis used by Frequent Purchase Patterns."""
    cache_key = (
        "frequent-pairs",
        _to_int(branch_id) if branch_id not in (None, "", 0, "0") else None,
        str(start_date or ""),
        str(end_date or ""),
        min_support,
        min_confidence,
        max_rules,
    )
    version = _sales_version()
    now = monotonic()
    with _dashboard_cache_lock:
        cached = _fp_cache.get(cache_key)
        if cached and cached[0] == version and now - cached[1] <= _CACHE_SECONDS:
            return deepcopy(cached[2])

    _, _, basket_rows = _load_sales_rows(branch_id, start_date, end_date)
    result = _analyse_frequent_pairs(
        basket_rows,
        min_support,
        min_confidence,
        max_rules,
    )
    with _dashboard_cache_lock:
        _fp_cache[cache_key] = (version, monotonic(), deepcopy(result))
    return result


def get_apriori_rules(
    branch_id: int | None = None,
    start_date: date | datetime | str | None = None,
    end_date: date | datetime | str | None = None,
    min_support: float | None = None,
    min_confidence: float | None = None,
    max_rules: int | None = None,
) -> dict:
    """Compatibility name: analysis is performed by Spark FP-Growth."""
    spark = _get_spark()
    _, _, basket_rows = _load_sales_rows(branch_id, start_date, end_date)
    return _analyse_fp_growth(spark, basket_rows, min_support, min_confidence, max_rules)
