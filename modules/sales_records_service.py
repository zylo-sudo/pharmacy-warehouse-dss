from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from threading import Lock
from typing import Any

from pymongo import ASCENDING, DESCENDING
from pymongo.errors import PyMongoError

from database.mongo_connection import get_database


_performance_indexes_ready = False
_performance_indexes_lock = Lock()


# =========================================================
# Collection helpers
# =========================================================

def _get_sales_records_collection():
    return get_database()["sales_records"]


def _get_branches_collection():
    return get_database()["branches"]


def _get_users_collection():
    return get_database()["users"]


# =========================================================
# General helpers
# =========================================================

def _clean_text(value: Any) -> str:
    return "" if value is None else str(value).strip()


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


def _start_of_day(value: date | datetime) -> datetime:
    if isinstance(value, datetime):
        value = value.date()

    return datetime(
        value.year,
        value.month,
        value.day,
        tzinfo=timezone.utc,
    )


def _end_of_day(value: date | datetime) -> datetime:
    return _start_of_day(value) + timedelta(days=1)


def _normalize_date_filter(value: Any) -> date | None:
    if value in (None, ""):
        return None

    if isinstance(value, datetime):
        return value.date()

    if isinstance(value, date):
        return value

    if isinstance(value, str):
        value = value.strip()

        if not value:
            return None

        for date_format in (
            "%Y-%m-%d",
            "%d-%m-%Y",
            "%d/%m/%Y",
        ):
            try:
                return datetime.strptime(
                    value,
                    date_format,
                ).date()
            except ValueError:
                continue

    return None


# =========================================================
# Indexes
# =========================================================

def create_sales_records_indexes() -> None:
    """Create indexes used by sales-record filtering and sorting."""

    sales_records = _get_sales_records_collection()
    branches = _get_branches_collection()
    users = _get_users_collection()

    branches.create_index(
        [("branch_id", ASCENDING)],
        unique=True,
        name="unique_branch_id",
    )

    users.create_index(
        [("user_id", ASCENDING)],
        unique=True,
        name="unique_user_id",
    )

    sales_records.create_index(
        [("sale_record_id", ASCENDING)],
        unique=True,
        name="unique_sale_record_id",
    )
    sales_records.create_index(
        [("sale_date", DESCENDING)],
        name="sales_record_date",
    )
    sales_records.create_index(
        [("status", ASCENDING), ("sale_date", DESCENDING)],
        name="sales_status_date",
    )
    sales_records.create_index(
        [("branch_id", ASCENDING), ("sale_date", DESCENDING)],
        name="sales_branch_date",
    )
    sales_records.create_index(
        [
            ("status", ASCENDING),
            ("branch_id", ASCENDING),
            ("sale_date", DESCENDING),
        ],
        name="sales_status_branch_date",
    )
    sales_records.create_index(
        [("cashier_id", ASCENDING), ("sale_date", DESCENDING)],
        name="sales_cashier_date",
    )
    sales_records.create_index(
        [("invoice_number", ASCENDING)],
        name="sales_invoice_number",
    )
    sales_records.create_index(
        [("items.medicine_id", ASCENDING)],
        name="sales_item_medicine_id",
    )
    sales_records.create_index(
        [("items.medicine_name", ASCENDING)],
        name="sales_item_medicine_name",
    )


def _ensure_performance_indexes() -> None:
    """Create the two large-screen indexes once per application process."""

    global _performance_indexes_ready

    if _performance_indexes_ready:
        return

    with _performance_indexes_lock:
        if _performance_indexes_ready:
            return

        sales_records = _get_sales_records_collection()
        sales_records.create_index(
            [("status", ASCENDING), ("sale_date", DESCENDING)],
            name="sales_status_date",
            background=True,
        )
        sales_records.create_index(
            [
                ("status", ASCENDING),
                ("branch_id", ASCENDING),
                ("sale_date", DESCENDING),
            ],
            name="sales_status_branch_date",
            background=True,
        )
        _performance_indexes_ready = True


# =========================================================
# Branch filter
# =========================================================

def get_active_branches() -> list[dict]:
    """Return active branches for the branch filter."""

    try:
        cursor = _get_branches_collection().find(
            {"status": "Active"},
            {
                "_id": 0,
                "branch_id": 1,
                "branch_code": 1,
                "branch_name": 1,
            },
        ).sort("branch_name", ASCENDING)

        return list(cursor)

    except PyMongoError as error:
        print(f"Load branches error: {error}")
        return []


# =========================================================
# Aggregation helpers
# =========================================================

def _build_base_match(
    branch_id: int | None = None,
    start_date: date | datetime | str | None = None,
    end_date: date | datetime | str | None = None,
) -> dict[str, Any]:
    """
    Build filters that can be applied before $unwind and $lookup.
    """

    query: dict[str, Any] = {
        "status": "Completed",
    }

    if branch_id not in (None, "", 0, "0"):
        query["branch_id"] = _to_int(branch_id)

    normalized_start = _normalize_date_filter(start_date)
    normalized_end = _normalize_date_filter(end_date)

    if normalized_start or normalized_end:
        sale_date_filter: dict[str, datetime] = {}

        if normalized_start:
            sale_date_filter["$gte"] = _start_of_day(
                normalized_start
            )

        if normalized_end:
            sale_date_filter["$lt"] = _end_of_day(
                normalized_end
            )

        query["sale_date"] = sale_date_filter

    return query


def _build_search_match(search_text: str = "") -> dict[str, Any] | None:
    """
    Build search conditions after item, branch, and cashier data exist.
    """

    search_text = _clean_text(search_text)

    if not search_text:
        return None

    safe_search = re.escape(search_text)
    regex = {
        "$regex": safe_search,
        "$options": "i",
    }

    return {
        "$or": [
            {"invoice_number": regex},
            {"branch.branch_code": regex},
            {"branch.branch_name": regex},
            {"cashier.full_name": regex},
            {"cashier.username": regex},
            {"items.medicine_code": regex},
            {"items.medicine_name": regex},
            {"items.generic_name": regex},
        ]
    }


def _common_unwind_lookup_stages() -> list[dict[str, Any]]:
    """
    Convert each invoice item into one table row and attach branch/cashier.
    """

    return [
        {
            "$set": {
                "items": {
                    "$cond": [
                        {
                            "$and": [
                                {"$isArray": "$items"},
                                {"$gt": [{"$size": {"$ifNull": ["$items", []]}}, 0]},
                            ]
                        },
                        "$items",
                        [
                            {
                                "medicine_id": "$medicine_id",
                                "medicine_code": {"$ifNull": ["$medicine_code", ""]},
                                "medicine_name": "$medicine_name",
                                "generic_name": {"$ifNull": ["$generic_name", ""]},
                                "quantity": "$quantity",
                                "unit_price": "$unit_price",
                                "line_total": {"$ifNull": ["$amount", 0]},
                                "batch_allocations": {
                                    "$ifNull": ["$batch_allocations", []]
                                },
                            }
                        ],
                    ]
                }
            }
        },
        {
            "$unwind": {
                "path": "$items",
                "preserveNullAndEmptyArrays": False,
            }
        },
        {
            "$lookup": {
                "from": "branches",
                "localField": "branch_id",
                "foreignField": "branch_id",
                "as": "branch",
            }
        },
        {
            "$unwind": {
                "path": "$branch",
                "preserveNullAndEmptyArrays": True,
            }
        },
        {
            "$lookup": {
                "from": "users",
                "localField": "cashier_id",
                "foreignField": "user_id",
                "as": "cashier",
            }
        },
        {
            "$unwind": {
                "path": "$cashier",
                "preserveNullAndEmptyArrays": True,
            }
        },
    ]


# =========================================================
# Paginated sales records
# =========================================================

def get_sales_records(
    search_text: str = "",
    branch_id: int | None = None,
    start_date: date | datetime | str | None = None,
    end_date: date | datetime | str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[dict], int]:
    """
    Return one page of medicine-level sales rows.

    The database stores one document per invoice with an items array.
    This function unwinds the items array so each medicine becomes one row.

    Returns:
        (records, total_matching_medicine_lines)
    """

    try:
        _ensure_performance_indexes()
        page = max(_to_int(page, 1), 1)
        page_size = max(_to_int(page_size, 20), 1)
        skip_count = (page - 1) * page_size

        base_match = _build_base_match(
            branch_id=branch_id,
            start_date=start_date,
            end_date=end_date,
        )
        search_match = _build_search_match(search_text)

        # The common unfiltered screen is deliberately kept lookup-free.  With
        # a large synthetic dataset, doing two $lookup operations for every
        # medicine line made opening this page unnecessarily slow.  Branch and
        # cashier names are tiny reference tables and are joined in Python
        # after MongoDB has returned only the requested page.
        pipeline: list[dict[str, Any]] = [
            {
                "$match": base_match
            },
            {
                "$sort": {
                    "sale_date": DESCENDING,
                    "sale_record_id": DESCENDING,
                }
            },
            *_common_unwind_lookup_stages()[:2],
        ]

        if search_match:
            # Text search also needs branch/cashier fields, so perform lookups
            # only when the user has actually entered search text.
            pipeline.extend(_common_unwind_lookup_stages()[2:])
            pipeline.append({"$match": search_match})

        pipeline.extend(
            [
                {
                    "$facet": {
                        "metadata": [
                            {"$count": "total"}
                        ],
                        "records": [
                            {"$skip": skip_count},
                            {"$limit": page_size},
                            {
                                "$project": {
                                    "_id": 0,
                                    "sale_record_id": 1,
                                    "sale_id": 1,
                                    "invoice_number": 1,
                                    "branch_id": 1,
                                    "branch_code": {
                                        "$ifNull": [
                                            "$branch.branch_code",
                                            {"$ifNull": ["$branch_code", ""]},
                                        ]
                                    },
                                    "branch_name": {
                                        "$ifNull": [
                                            "$branch.branch_name",
                                            {"$ifNull": ["$branch_name", ""]},
                                        ]
                                    },
                                    "cashier_id": 1,
                                    "cashier_name": {
                                        "$ifNull": [
                                            "$cashier.full_name",
                                            {
                                                "$ifNull": [
                                                    "$cashier.username",
                                                    {
                                                        "$ifNull": [
                                                            "$cashier_name",
                                                            "",
                                                        ]
                                                    },
                                                ]
                                            },
                                        ]
                                    },
                                    "medicine_id": "$items.medicine_id",
                                    "medicine_code": {
                                        "$ifNull": [
                                            "$items.medicine_code",
                                            "",
                                        ]
                                    },
                                    "medicine_name": {
                                        "$ifNull": [
                                            "$items.medicine_name",
                                            "",
                                        ]
                                    },
                                    "generic_name": {
                                        "$ifNull": [
                                            "$items.generic_name",
                                            "",
                                        ]
                                    },
                                    "quantity": {
                                        "$convert": {
                                            "input": "$items.quantity",
                                            "to": "int",
                                            "onError": 0,
                                            "onNull": 0,
                                        }
                                    },
                                    "unit_price": {
                                        "$convert": {
                                            "input": "$items.unit_price",
                                            "to": "double",
                                            "onError": 0,
                                            "onNull": 0,
                                        }
                                    },
                                    "amount": {
                                        "$convert": {
                                            "input": {
                                                "$ifNull": [
                                                    "$items.line_total",
                                                    {
                                                        "$multiply": [
                                                            {
                                                                "$convert": {
                                                                    "input": "$items.quantity",
                                                                    "to": "double",
                                                                    "onError": 0,
                                                                    "onNull": 0,
                                                                }
                                                            },
                                                            {
                                                                "$convert": {
                                                                    "input": "$items.unit_price",
                                                                    "to": "double",
                                                                    "onError": 0,
                                                                    "onNull": 0,
                                                                }
                                                            },
                                                        ]
                                                    },
                                                ]
                                            },
                                            "to": "double",
                                            "onError": 0,
                                            "onNull": 0,
                                        }
                                    },
                                    "sale_date": 1,
                                    "status": 1,
                                    "payment_method": 1,
                                    "customer_type": 1,
                                }
                            },
                        ],
                    }
                },
            ]
        )

        result = list(
            _get_sales_records_collection().aggregate(
                pipeline,
                allowDiskUse=True,
            )
        )

        if not result:
            return [], 0

        facet = result[0]
        metadata = facet.get("metadata", [])
        total_records = (
            _to_int(metadata[0].get("total"))
            if metadata
            else 0
        )

        branch_map = {
            _to_int(row.get("branch_id")): row
            for row in _get_branches_collection().find(
                {},
                {
                    "_id": 0,
                    "branch_id": 1,
                    "branch_code": 1,
                    "branch_name": 1,
                },
            )
        }
        cashier_map = {
            _to_int(row.get("user_id")): _clean_text(
                row.get("full_name") or row.get("username")
            )
            for row in _get_users_collection().find(
                {},
                {
                    "_id": 0,
                    "user_id": 1,
                    "full_name": 1,
                    "username": 1,
                },
            )
        }

        records = []

        for document in facet.get("records", []):
            document_branch_id = _to_int(document.get("branch_id"))
            branch = branch_map.get(document_branch_id, {})
            document_cashier_id = _to_int(document.get("cashier_id"))
            records.append(
                {
                    "sale_record_id": _to_int(
                        document.get("sale_record_id")
                    ),
                    "sale_id": _to_int(
                        document.get("sale_id")
                    ),
                    "invoice_number": _clean_text(
                        document.get("invoice_number")
                    ),
                    "branch_id": document_branch_id,
                    "branch_code": _clean_text(
                        document.get("branch_code")
                        or branch.get("branch_code")
                    ),
                    "branch_name": _clean_text(
                        document.get("branch_name")
                        or branch.get("branch_name")
                    ),
                    "cashier_id": document_cashier_id,
                    "cashier_name": _clean_text(
                        document.get("cashier_name")
                        or cashier_map.get(document_cashier_id)
                    ),
                    "medicine_id": _to_int(
                        document.get("medicine_id")
                    ),
                    "medicine_code": _clean_text(
                        document.get("medicine_code")
                    ),
                    "medicine_name": _clean_text(
                        document.get("medicine_name")
                    ),
                    "generic_name": _clean_text(
                        document.get("generic_name")
                    ),
                    "quantity": _to_int(
                        document.get("quantity")
                    ),
                    "unit_price": _to_float(
                        document.get("unit_price")
                    ),
                    "amount": _to_float(
                        document.get("amount")
                    ),
                    "sale_date": document.get("sale_date"),
                    "status": _clean_text(
                        document.get("status")
                    ),
                    "payment_method": _clean_text(
                        document.get("payment_method")
                    ),
                    "customer_type": _clean_text(
                        document.get("customer_type")
                    ),
                }
            )

        return records, total_records

    except PyMongoError as error:
        print(f"Load sales records error: {error}")
        return [], 0
    except Exception as error:
        print(f"Unexpected sales records error: {error}")
        return [], 0


# =========================================================
# Summary
# =========================================================

def get_sales_records_summary(
    search_text: str = "",
    branch_id: int | None = None,
    start_date: date | datetime | str | None = None,
    end_date: date | datetime | str | None = None,
) -> dict:
    """
    Calculate summary cards from the invoice-with-items structure.

    Total Invoices:
        Number of unique matching invoices.

    Medicine Lines:
        Number of matching items after $unwind.

    Units Sold:
        Sum of item quantities.

    Total Sales:
        Sum of grand_total once per matching invoice, avoiding duplication
        caused by $unwind.
    """

    empty_summary = {
        "total_records": 0,
        "total_invoices": 0,
        "total_quantity": 0,
        "total_sales": 0.0,
    }

    try:
        # Without text search, summary values can be calculated per invoice.
        # This avoids unwinding every item and avoids all branch/user lookups.
        if not _clean_text(search_text):
            fast_pipeline: list[dict[str, Any]] = [
                {
                    "$match": _build_base_match(
                        branch_id=branch_id,
                        start_date=start_date,
                        end_date=end_date,
                    )
                },
                {
                    "$project": {
                        "medicine_lines": {
                            "$let": {
                                "vars": {"safe_items": {"$ifNull": ["$items", []]}},
                                "in": {
                                    "$cond": [
                                        {"$gt": [{"$size": "$$safe_items"}, 0]},
                                        {"$size": "$$safe_items"},
                                        1,
                                    ]
                                },
                            }
                        },
                        "total_quantity": {
                            "$let": {
                                "vars": {"safe_items": {"$ifNull": ["$items", []]}},
                                "in": {
                                    "$cond": [
                                        {"$gt": [{"$size": "$$safe_items"}, 0]},
                                        {
                                            "$sum": {
                                                "$map": {
                                                    "input": "$$safe_items",
                                                    "as": "item",
                                                    "in": {
                                                        "$convert": {
                                                            "input": "$$item.quantity",
                                                            "to": "int",
                                                            "onError": 0,
                                                            "onNull": 0,
                                                        }
                                                    },
                                                }
                                            }
                                        },
                                        {
                                            "$convert": {
                                                "input": "$quantity",
                                                "to": "int",
                                                "onError": 0,
                                                "onNull": 0,
                                            }
                                        }
                                    ]
                                },
                            }
                        },
                        "invoice_total": {
                            "$convert": {
                                "input": {
                                    "$ifNull": [
                                        "$grand_total",
                                        {"$ifNull": ["$invoice_total", "$subtotal"]},
                                    ]
                                },
                                "to": "double",
                                "onError": 0,
                                "onNull": 0,
                            }
                        },
                    }
                },
                {
                    "$group": {
                        "_id": None,
                        "total_invoices": {"$sum": 1},
                        "total_records": {"$sum": "$medicine_lines"},
                        "total_quantity": {"$sum": "$total_quantity"},
                        "total_sales": {"$sum": "$invoice_total"},
                    }
                },
            ]
            result = list(
                _get_sales_records_collection().aggregate(fast_pipeline)
            )
            if not result:
                return empty_summary
            summary = result[0]
            return {
                "total_records": _to_int(summary.get("total_records")),
                "total_invoices": _to_int(summary.get("total_invoices")),
                "total_quantity": _to_int(summary.get("total_quantity")),
                "total_sales": round(_to_float(summary.get("total_sales")), 2),
            }

        pipeline: list[dict[str, Any]] = [
            {
                "$match": _build_base_match(
                    branch_id=branch_id,
                    start_date=start_date,
                    end_date=end_date,
                )
            },
            *_common_unwind_lookup_stages(),
        ]

        search_match = _build_search_match(search_text)

        if search_match:
            pipeline.append({"$match": search_match})

        pipeline.extend(
            [
                {
                    "$group": {
                        "_id": "$_id",
                        "invoice_number": {
                            "$first": "$invoice_number"
                        },
                        "medicine_lines": {"$sum": 1},
                        "total_quantity": {
                            "$sum": {
                                "$convert": {
                                    "input": "$items.quantity",
                                    "to": "int",
                                    "onError": 0,
                                    "onNull": 0,
                                }
                            }
                        },
                        "invoice_total": {
                            "$first": {
                                "$convert": {
                                    "input": {
                                        "$ifNull": [
                                            "$grand_total",
                                            {
                                                "$ifNull": [
                                                    "$invoice_total",
                                                    "$subtotal",
                                                ]
                                            },
                                        ]
                                    },
                                    "to": "double",
                                    "onError": 0,
                                    "onNull": 0,
                                }
                            }
                        },
                    }
                },
                {
                    "$group": {
                        "_id": None,
                        "total_invoices": {"$sum": 1},
                        "total_records": {
                            "$sum": "$medicine_lines"
                        },
                        "total_quantity": {
                            "$sum": "$total_quantity"
                        },
                        "total_sales": {
                            "$sum": "$invoice_total"
                        },
                    }
                },
                {
                    "$project": {
                        "_id": 0,
                        "total_invoices": 1,
                        "total_records": 1,
                        "total_quantity": 1,
                        "total_sales": {
                            "$round": ["$total_sales", 2]
                        },
                    }
                },
            ]
        )

        result = list(
            _get_sales_records_collection().aggregate(
                pipeline,
                allowDiskUse=True,
            )
        )

        if not result:
            return empty_summary

        summary = result[0]

        return {
            "total_records": _to_int(
                summary.get("total_records")
            ),
            "total_invoices": _to_int(
                summary.get("total_invoices")
            ),
            "total_quantity": _to_int(
                summary.get("total_quantity")
            ),
            "total_sales": round(
                _to_float(summary.get("total_sales")),
                2,
            ),
        }

    except PyMongoError as error:
        print(f"Load sales summary error: {error}")
        return empty_summary
    except Exception as error:
        print(f"Unexpected sales summary error: {error}")
        return empty_summary


def get_sales_summary(
    search_text: str = "",
    branch_id: int | None = None,
    start_date: date | datetime | str | None = None,
    end_date: date | datetime | str | None = None,
) -> dict:
    """Compatibility alias for the Sales Records UI."""

    return get_sales_records_summary(
        search_text=search_text,
        branch_id=branch_id,
        start_date=start_date,
        end_date=end_date,
    )


# =========================================================
# Invoice details
# =========================================================

def get_invoice_records(
    invoice_number: str,
) -> list[dict]:
    """Return all medicine items belonging to one invoice."""

    invoice_number = _clean_text(invoice_number)

    if not invoice_number:
        return []

    try:
        pipeline = [
            {
                "$match": {
                    "invoice_number": invoice_number,
                }
            },
            *_common_unwind_lookup_stages()[:2],
            {
                "$project": {
                    "_id": 0,
                    "sale_record_id": 1,
                    "sale_id": 1,
                    "invoice_number": 1,
                    "branch_id": 1,
                    "cashier_id": 1,
                    "sale_date": 1,
                    "status": 1,
                    "medicine_id": "$items.medicine_id",
                    "medicine_code": "$items.medicine_code",
                    "medicine_name": "$items.medicine_name",
                    "generic_name": "$items.generic_name",
                    "quantity": "$items.quantity",
                    "unit_price": "$items.unit_price",
                    "line_total": "$items.line_total",
                    "amount": "$items.line_total",
                }
            },
            {
                "$sort": {
                    "medicine_name": ASCENDING,
                }
            },
        ]

        return list(
            _get_sales_records_collection().aggregate(pipeline)
        )

    except PyMongoError as error:
        print(f"Load invoice records error: {error}")
        return []


def get_sale_details(
    invoice_number: str,
) -> dict | None:
    """Return one complete invoice with its items."""

    invoice_number = _clean_text(invoice_number)

    if not invoice_number:
        return None

    try:
        pipeline = [
            {
                "$match": {
                    "invoice_number": invoice_number,
                }
            },
            {
                "$lookup": {
                    "from": "branches",
                    "localField": "branch_id",
                    "foreignField": "branch_id",
                    "as": "branch",
                }
            },
            {
                "$unwind": {
                    "path": "$branch",
                    "preserveNullAndEmptyArrays": True,
                }
            },
            {
                "$lookup": {
                    "from": "users",
                    "localField": "cashier_id",
                    "foreignField": "user_id",
                    "as": "cashier",
                }
            },
            {
                "$unwind": {
                    "path": "$cashier",
                    "preserveNullAndEmptyArrays": True,
                }
            },
            {
                "$project": {
                    "_id": 0,
                    "invoice_number": 1,
                    "branch_id": 1,
                    "branch_code": {
                        "$ifNull": [
                            "$branch.branch_code",
                            "",
                        ]
                    },
                    "branch_name": {
                        "$ifNull": [
                            "$branch.branch_name",
                            "",
                        ]
                    },
                    "cashier_id": 1,
                    "cashier_name": {
                        "$ifNull": [
                            "$cashier.full_name",
                            {
                                "$ifNull": [
                                    "$cashier.username",
                                    "",
                                ]
                            },
                        ]
                    },
                    "sale_date": 1,
                    "subtotal": 1,
                    "discount_rate": 1,
                    "discount_amount": 1,
                    "grand_total": 1,
                    "payment_amount": 1,
                    "change_amount": 1,
                    "payment_method": 1,
                    "customer_type": 1,
                    "status": 1,
                    "items": 1,
                }
            },
        ]

        result = list(
            _get_sales_records_collection().aggregate(pipeline)
        )

        if not result:
            return None

        document = result[0]

        if not document.get("items"):
            legacy_documents = list(
                _get_sales_records_collection().find(
                    {"invoice_number": invoice_number},
                    {"_id": 0},
                )
            )
            if legacy_documents:
                first = legacy_documents[0]
                document.update({
                    "branch_id": first.get("branch_id"),
                    "branch_code": first.get("branch_code", ""),
                    "branch_name": first.get("branch_name", ""),
                    "cashier_name": first.get("cashier_name", ""),
                    "sale_date": first.get("sale_date"),
                    "subtotal": first.get("invoice_subtotal", 0),
                    "discount_amount": first.get("invoice_discount", 0),
                    "grand_total": first.get("invoice_total", 0),
                    "payment_amount": first.get("payment_amount", 0),
                    "change_amount": first.get("change_amount", 0),
                    "status": first.get("status", ""),
                    "items": [
                        {
                            "medicine_id": row.get("medicine_id"),
                            "medicine_code": row.get("medicine_code", ""),
                            "medicine_name": row.get("medicine_name", ""),
                            "generic_name": row.get("generic_name", ""),
                            "quantity": row.get("quantity", 0),
                            "unit_price": row.get("unit_price", 0),
                            "line_total": row.get("amount", 0),
                        }
                        for row in legacy_documents
                    ],
                })

        items = []

        for item in document.get("items", []):
            quantity = _to_int(item.get("quantity"))
            unit_price = _to_float(item.get("unit_price"))
            line_total = _to_float(
                item.get(
                    "line_total",
                    quantity * unit_price,
                )
            )

            items.append(
                {
                    "medicine_id": _to_int(
                        item.get("medicine_id")
                    ),
                    "medicine_code": _clean_text(
                        item.get("medicine_code")
                    ),
                    "medicine_name": _clean_text(
                        item.get("medicine_name")
                    ),
                    "generic_name": _clean_text(
                        item.get("generic_name")
                    ),
                    "quantity": quantity,
                    "unit_price": unit_price,
                    "line_total": line_total,
                    "amount": line_total,
                }
            )

        return {
            "invoice_number": _clean_text(
                document.get("invoice_number")
            ),
            "branch_id": _to_int(
                document.get("branch_id")
            ),
            "branch_code": _clean_text(
                document.get("branch_code")
            ),
            "branch_name": _clean_text(
                document.get("branch_name")
            ),
            "cashier_id": _to_int(
                document.get("cashier_id")
            ),
            "cashier_name": _clean_text(
                document.get("cashier_name")
            ),
            "sale_date": document.get("sale_date"),
            "subtotal": _to_float(
                document.get("subtotal")
            ),
            "discount_rate": _to_float(
                document.get("discount_rate")
            ),
            "discount": _to_float(
                document.get("discount_amount")
            ),
            "discount_amount": _to_float(
                document.get("discount_amount")
            ),
            "total_amount": _to_float(
                document.get("grand_total")
            ),
            "grand_total": _to_float(
                document.get("grand_total")
            ),
            "payment_amount": _to_float(
                document.get("payment_amount")
            ),
            "change_amount": _to_float(
                document.get("change_amount")
            ),
            "payment_method": _clean_text(
                document.get("payment_method")
            ),
            "customer_type": _clean_text(
                document.get("customer_type")
            ),
            "status": _clean_text(
                document.get("status")
            ),
            "items": items,
        }

    except PyMongoError as error:
        print(f"Load sale details error: {error}")
        return None


if __name__ == "__main__":
    try:
        create_sales_records_indexes()

        records, total = get_sales_records(
            page=1,
            page_size=20,
        )

        print(f"Showing {len(records)} of {total} medicine lines")

        for row in records[:5]:
            print(row)

        print("\nSummary:")
        print(get_sales_records_summary())

    except Exception as error:
        print(f"Sales records service test error: {error}")
