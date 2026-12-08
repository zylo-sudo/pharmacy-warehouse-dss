import re
from datetime import date, datetime, time, timedelta, timezone

from pymongo import ASCENDING
from pymongo.errors import PyMongoError

from database.mongo_connection import get_database


# =========================================================
# Collection helpers
# =========================================================

def _get_branches_collection():
    db = get_database()
    return db["branches"]


def _get_branch_stock_collection():
    db = get_database()
    return db["branch_stock"]


def _get_branch_medicine_settings_collection():
    db = get_database()
    return db["branch_medicine_settings"]


def _get_medicines_collection():
    db = get_database()
    return db["medicines"]


# =========================================================
# Indexes
# =========================================================

def create_branch_inventory_indexes() -> None:
    """
    Create indexes used by branch inventory queries.
    """

    branches = _get_branches_collection()
    branch_stock = _get_branch_stock_collection()
    medicines = _get_medicines_collection()
    branch_settings = _get_branch_medicine_settings_collection()

    branches.create_index(
        [("branch_id", ASCENDING)],
        unique=True,
        name="unique_branch_id",
    )

    medicines.create_index(
        [("medicine_id", ASCENDING)],
        unique=True,
        name="unique_medicine_id",
    )

    branch_stock.create_index(
        [("branch_stock_id", ASCENDING)],
        unique=True,
        name="unique_branch_stock_id",
    )

    branch_stock.create_index(
        [
            ("branch_id", ASCENDING),
            ("medicine_id", ASCENDING),
            ("batch_number", ASCENDING),
        ],
        unique=True,
        name="unique_branch_medicine_batch",
    )

    branch_stock.create_index(
        [("branch_id", ASCENDING)],
        name="branch_stock_branch_lookup",
    )

    branch_stock.create_index(
        [("medicine_id", ASCENDING)],
        name="branch_stock_medicine_lookup",
    )

    branch_stock.create_index(
        [("expiry_date", ASCENDING)],
        name="branch_stock_expiry_lookup",
    )

    branch_settings.create_index(
        [("branch_id", ASCENDING), ("medicine_id", ASCENDING)],
        unique=True,
        name="unique_branch_medicine_setting",
    )


# =========================================================
# Utility helpers
# =========================================================

def _clean_text(value) -> str:
    if value is None:
        return ""

    return str(value).strip()


def _to_integer(value, default: int = 0) -> int:
    try:
        return int(value)

    except (TypeError, ValueError):
        return default


def _to_float(value, default: float = 0.0) -> float:
    try:
        return float(value)

    except (TypeError, ValueError):
        return default


def _normalize_datetime(value):
    """
    Convert a MongoDB date value into a timezone-aware datetime.
    """

    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)

        return value

    if isinstance(value, date):
        return datetime.combine(
            value,
            time.min,
            tzinfo=timezone.utc,
        )

    if isinstance(value, str):
        value = value.strip()

        if not value:
            return None

        try:
            parsed = datetime.fromisoformat(value)

            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)

            return parsed

        except ValueError:
            return None

    return None


def _matches_search(
    search_text: str,
    values: list,
) -> bool:
    """
    Perform case-insensitive search across branch inventory fields.
    """

    if not search_text:
        return True

    pattern = re.compile(
        re.escape(search_text),
        re.IGNORECASE,
    )

    for value in values:
        if pattern.search(_clean_text(value)):
            return True

    return False


def _default_summary() -> dict:
    return {
        "medicine_count": 0,
        "batch_count": 0,
        "total_quantity": 0,
        "low_stock_count": 0,
        "expired_count": 0,
    }


# =========================================================
# Active branches
# =========================================================

def get_active_branches() -> list[dict]:
    """
    Load active branches for the branch filter.
    """

    try:
        branches = _get_branches_collection()

        documents = branches.find(
            {"status": "Active"},
            {
                "_id": 0,
                "branch_id": 1,
                "branch_code": 1,
                "branch_name": 1,
            },
        ).sort("branch_name", ASCENDING)

        return list(documents)

    except PyMongoError as error:
        print(f"Error loading branches: {error}")
        return []

    except Exception as error:
        print(f"Error loading branches: {error}")
        return []


# =========================================================
# Branch inventory
# =========================================================

# =========================================================
# Branch inventory pagination
# =========================================================

def get_branch_inventory(
    branch_id: int | None = None,
    search_text: str = "",
    page: int = 1,
    page_size: int = 20,
    stock_status: str = "All",
    expiry_status: str = "All",
) -> tuple[list[dict], int]:
    """
    Return one branch-inventory page and total matching row count.
    """

    try:
        branch_stock = _get_branch_stock_collection()

        page = max(_to_integer(page, 1), 1)
        page_size = max(_to_integer(page_size, 20), 1)
        skip_count = (page - 1) * page_size
        search_text = _clean_text(search_text)
        stock_status = _clean_text(stock_status) or "All"
        expiry_status = _clean_text(expiry_status) or "All"

        valid_stock_statuses = {
            "All",
            "Available",
            "Low Stock",
            "Out of Stock",
        }
        valid_expiry_statuses = {
            "All",
            "Valid",
            "Near Expiry",
            "Expired",
        }

        if stock_status not in valid_stock_statuses:
            stock_status = "All"

        if expiry_status not in valid_expiry_statuses:
            expiry_status = "All"

        today_start = datetime.combine(
            datetime.now(timezone.utc).date(),
            time.min,
            tzinfo=timezone.utc,
        )
        near_expiry_end = today_start.replace(
            hour=23,
            minute=59,
            second=59,
            microsecond=999999,
        )
        near_expiry_end = near_expiry_end + timedelta(days=90)

        pipeline = []

        if branch_id is not None:
            try:
                branch_id = int(branch_id)
            except (TypeError, ValueError):
                return [], 0

            # Match branch IDs even if MongoDB stored one side as a string
            # and the other side as a number.
            pipeline.append(
                {
                    "$match": {
                        "$expr": {
                            "$eq": [
                                {"$toString": "$branch_id"},
                                {"$toString": branch_id},
                            ]
                        }
                    }
                }
            )

        pipeline.extend(
            [
                {
                    "$lookup": {
                        "from": "branches",
                        "let": {"stock_branch_id": "$branch_id"},
                        "pipeline": [
                            {
                                "$match": {
                                    "$expr": {
                                        "$eq": [
                                            {"$toString": "$branch_id"},
                                            {"$toString": "$$stock_branch_id"},
                                        ]
                                    }
                                }
                            },
                            {
                                "$project": {
                                    "_id": 0,
                                    "branch_id": 1,
                                    "branch_code": 1,
                                    "branch_name": 1,
                                }
                            },
                            {"$limit": 1},
                        ],
                        "as": "branch",
                    }
                },
                {"$unwind": "$branch"},
                {
                    "$lookup": {
                        "from": "medicines",
                        "let": {"stock_medicine_id": "$medicine_id"},
                        "pipeline": [
                            {
                                "$match": {
                                    "$expr": {
                                        "$eq": [
                                            {"$toString": "$medicine_id"},
                                            {"$toString": "$$stock_medicine_id"},
                                        ]
                                    }
                                }
                            },
                            {
                                "$project": {
                                    "_id": 0,
                                    "medicine_id": 1,
                                    "medicine_code": 1,
                                    "medicine_name": 1,
                                    "generic_name": 1,
                                    "unit": 1,
                                }
                            },
                            {"$limit": 1},
                        ],
                        "as": "medicine",
                    }
                },
                {"$unwind": "$medicine"},
                {
                    "$addFields": {
                        "_quantity_number": {
                            "$convert": {
                                "input": "$quantity_available",
                                "to": "int",
                                "onError": 0,
                                "onNull": 0,
                            }
                        },
                    }
                },
            ]
        )

        if search_text:
            regex = {
                "$regex": re.escape(search_text),
                "$options": "i",
            }

            pipeline.append(
                {
                    "$match": {
                        "$or": [
                            {"branch.branch_code": regex},
                            {"branch.branch_name": regex},
                            {"medicine.medicine_code": regex},
                            {"medicine.medicine_name": regex},
                            {"medicine.generic_name": regex},
                            {"batch_number": regex},
                        ]
                    }
                }
            )

        status_conditions = []

        if stock_status == "Available":
            status_conditions.append(
                {"_quantity_number": {"$gt": 10}}
            )
        elif stock_status == "Low Stock":
            status_conditions.append(
                {
                    "_quantity_number": {
                        "$gt": 0,
                        "$lte": 10,
                    }
                }
            )
        elif stock_status == "Out of Stock":
            status_conditions.append(
                {"_quantity_number": {"$lte": 0}}
            )

        if expiry_status == "Valid":
            status_conditions.append(
                {"expiry_date": {"$gt": near_expiry_end}}
            )
        elif expiry_status == "Near Expiry":
            status_conditions.append(
                {
                    "expiry_date": {
                        "$gte": today_start,
                        "$lte": near_expiry_end,
                    }
                }
            )
        elif expiry_status == "Expired":
            status_conditions.append(
                {"expiry_date": {"$lt": today_start}}
            )

        if status_conditions:
            pipeline.append(
                {
                    "$match": {
                        "$and": status_conditions,
                    }
                }
            )

        pipeline.extend(
            [
                {
                    "$sort": {
                        "branch.branch_name": 1,
                        "medicine.medicine_name": 1,
                        "expiry_date": 1,
                        "branch_stock_id": 1,
                    }
                },
                {
                    "$facet": {
                        "metadata": [
                            {
                                "$count": "total"
                            }
                        ],
                        "records": [
                            {
                                "$skip": skip_count
                            },
                            {
                                "$limit": page_size
                            },
                            {
                                "$lookup": {
                                    "from": "branch_medicine_settings",
                                    "let": {
                                        "branch_id": "$branch_id",
                                        "medicine_id": "$medicine_id",
                                    },
                                    "pipeline": [
                                        {
                                            "$match": {
                                                "$expr": {
                                                    "$and": [
                                                        {"$eq": [{"$toString": "$branch_id"}, {"$toString": "$$branch_id"}]},
                                                        {"$eq": [{"$toString": "$medicine_id"}, {"$toString": "$$medicine_id"}]},
                                                    ]
                                                }
                                            }
                                        },
                                        {"$limit": 1},
                                        {"$project": {"_id": 0, "minimum_stock": 1}},
                                    ],
                                    "as": "minimum_setting",
                                }
                            },
                            {
                                "$lookup": {
                                    "from": "branch_stock",
                                    "let": {
                                        "branch_id": "$branch_id",
                                        "medicine_id": "$medicine_id",
                                    },
                                    "pipeline": [
                                        {
                                            "$match": {
                                                "$expr": {
                                                    "$and": [
                                                        {"$eq": [{"$toString": "$branch_id"}, {"$toString": "$$branch_id"}]},
                                                        {"$eq": [{"$toString": "$medicine_id"}, {"$toString": "$$medicine_id"}]},
                                                        {"$ne": ["$minimum_stock", None]},
                                                    ]
                                                }
                                            }
                                        },
                                        {"$sort": {"updated_at": -1, "branch_stock_id": -1}},
                                        {"$limit": 1},
                                        {"$project": {"_id": 0, "minimum_stock": 1}},
                                    ],
                                    "as": "legacy_minimum",
                                }
                            },
                            {
                                "$addFields": {
                                    "_minimum_stock": {
                                        "$ifNull": [
                                            {"$arrayElemAt": ["$minimum_setting.minimum_stock", 0]},
                                            {"$arrayElemAt": ["$legacy_minimum.minimum_stock", 0]},
                                        ]
                                    },
                                }
                            },
                            {
                                "$project": {
                                    "_id": 0,
                                    "branch_stock_id": 1,
                                    "branch_id": 1,
                                    "branch_code": "$branch.branch_code",
                                    "branch_name": "$branch.branch_name",
                                    "medicine_id": 1,
                                    "medicine_code": "$medicine.medicine_code",
                                    "medicine_name": "$medicine.medicine_name",
                                    "generic_name": "$medicine.generic_name",
                                    "unit": "$medicine.unit",
                                    "batch_number": 1,
                                    "expiry_date": 1,
                                    "quantity_available": 1,
                                    "purchase_price": 1,
                                    "selling_price": 1,
                                    "minimum_stock": "$_minimum_stock",
                                    "updated_at": 1,
                                }
                            }
                        ],
                    }
                },
            ]
        )

        result = list(branch_stock.aggregate(pipeline))

        if not result:
            return [], 0

        facet = result[0]

        records = facet.get("records", [])
        metadata = facet.get("metadata", [])

        total_records = metadata[0]["total"] if metadata else 0

        for record in records:
            record["branch_stock_id"] = _to_integer(record.get("branch_stock_id"))
            record["branch_id"] = _to_integer(record.get("branch_id"))
            record["medicine_id"] = _to_integer(record.get("medicine_id"))
            record["quantity_available"] = _to_integer(
                record.get("quantity_available")
            )
            record["purchase_price"] = _to_float(
                record.get("purchase_price")
            )
            record["selling_price"] = _to_float(
                record.get("selling_price")
            )
            if record.get("minimum_stock") is not None:
                record["minimum_stock"] = _to_integer(
                    record.get("minimum_stock")
                )

        return records, total_records

    except Exception as error:
        print(f"Error loading branch inventory: {error}")
        return [], 0
    


# =========================================================
# Branch inventory summary
# =========================================================

def get_branch_inventory_summary(
    branch_id: int | None = None,
) -> dict:
    """Calculate branch inventory summary using MongoDB aggregation."""

    try:
        branch_stock = _get_branch_stock_collection()

        pipeline = []

        if branch_id is not None:
            try:
                branch_id = int(branch_id)
            except (TypeError, ValueError):
                return _default_summary()

            pipeline.append(
                {
                    "$match": {
                        "branch_id": branch_id,
                    }
                }
            )

        today_start = datetime.combine(
            datetime.now(timezone.utc).date(),
            time.min,
            tzinfo=timezone.utc,
        )

        pipeline.extend(
            [
                {
                    "$addFields": {
                        "_quantity": {
                            "$convert": {
                                "input": "$quantity_available",
                                "to": "int",
                                "onError": 0,
                                "onNull": 0,
                            }
                        },
                        "_legacy_minimum": {
                            "$convert": {
                                "input": "$minimum_stock",
                                "to": "int",
                                "onError": None,
                                "onNull": None,
                            }
                        },
                    }
                },
                {
                    "$group": {
                        "_id": {
                            "branch_id": "$branch_id",
                            "medicine_id": "$medicine_id",
                        },
                        "batch_count": {"$sum": 1},
                        "total_quantity": {"$sum": "$_quantity"},
                        "usable_quantity": {
                            "$sum": {
                                "$cond": [
                                    {"$gte": ["$expiry_date", today_start]},
                                    "$_quantity",
                                    0,
                                ]
                            }
                        },
                        "legacy_minimum": {"$max": "$_legacy_minimum"},
                        "expired_count": {
                            "$sum": {
                                "$cond": [
                                    {"$lt": ["$expiry_date", today_start]},
                                    1,
                                    0,
                                ]
                            }
                        },
                    }
                },
                {
                    "$lookup": {
                        "from": "branch_medicine_settings",
                        "let": {
                            "branch_id": "$_id.branch_id",
                            "medicine_id": "$_id.medicine_id",
                        },
                        "pipeline": [
                            {
                                "$match": {
                                    "$expr": {
                                        "$and": [
                                            {"$eq": ["$branch_id", "$$branch_id"]},
                                            {"$eq": ["$medicine_id", "$$medicine_id"]},
                                        ]
                                    }
                                }
                            },
                            {"$limit": 1},
                            {"$project": {"_id": 0, "minimum_stock": 1}},
                        ],
                        "as": "minimum_setting",
                    }
                },
                {
                    "$addFields": {
                        "minimum_stock": {
                            "$convert": {
                                "input": {
                                    "$ifNull": [
                                        {"$arrayElemAt": ["$minimum_setting.minimum_stock", 0]},
                                        "$legacy_minimum",
                                    ]
                                },
                                "to": "int",
                                "onError": None,
                                "onNull": None,
                            }
                        }
                    }
                },
                {
                    "$group": {
                        "_id": None,
                        "medicine_count": {"$sum": 1},
                        "batch_count": {"$sum": "$batch_count"},
                        "total_quantity": {"$sum": "$total_quantity"},
                        "expired_count": {"$sum": "$expired_count"},
                        "low_stock_count": {
                            "$sum": {
                                "$cond": [
                                    {
                                        "$and": [
                                            {"$ne": ["$minimum_stock", None]},
                                            {"$lte": ["$usable_quantity", "$minimum_stock"]},
                                        ]
                                    },
                                    1,
                                    0,
                                ]
                            }
                        },
                    }
                },
                {"$project": {"_id": 0}},
            ]
        )

        result = list(branch_stock.aggregate(pipeline))

        if not result:
            return _default_summary()

        summary = result[0]

        return {
            "medicine_count": _to_integer(
                summary.get("medicine_count")
            ),
            "batch_count": _to_integer(
                summary.get("batch_count")
            ),
            "total_quantity": _to_integer(
                summary.get("total_quantity")
            ),
            "low_stock_count": _to_integer(
                summary.get("low_stock_count")
            ),
            "expired_count": _to_integer(
                summary.get("expired_count")
            ),
        }

    except PyMongoError as error:
        print(f"Error loading branch inventory summary: {error}")
        return _default_summary()

    except Exception as error:
        print(f"Error loading branch inventory summary: {error}")
        return _default_summary()


# =========================================================
# Test
# =========================================================

if __name__ == "__main__":
    try:
        create_branch_inventory_indexes()

        print("Branch inventory indexes created successfully.")

        print("\nActive branches:")

        active_branches = get_active_branches()

        for branch in active_branches:
            print(branch)

        print("\nBranch inventory summary:")
        print(get_branch_inventory_summary())

        print("\nBranch inventory:")

        inventory = get_branch_inventory()

        if not inventory:
            print("No branch inventory found.")

        for row in inventory:
            print(row)

    except Exception as error:
        print(f"Branch inventory service test error: {error}")
