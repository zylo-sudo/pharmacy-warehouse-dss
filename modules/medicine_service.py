import re
from datetime import datetime, timezone

from pymongo import ASCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError

from database.mongo_connection import get_database


# =========================================================
# Collection helpers
# =========================================================

def _get_categories_collection():
    db = get_database()
    return db["medicine_categories"]


def _get_medicines_collection():
    db = get_database()
    return db["medicines"]


def _get_counters_collection():
    db = get_database()
    return db["counters"]


def _get_sales_records_collection():
    db = get_database()
    return db["sales_records"]


# =========================================================
# Indexes
# =========================================================

def create_medicine_indexes() -> None:
    """
    Create MongoDB indexes needed by medicine categories
    and medicines.
    """

    categories = _get_categories_collection()
    medicines = _get_medicines_collection()

    categories.create_index(
        [("category_id", ASCENDING)],
        unique=True,
        name="unique_category_id",
    )

    categories.create_index(
        [("category_name", ASCENDING)],
        unique=True,
        name="unique_category_name",
    )

    categories.create_index(
        [("category_prefix", ASCENDING)],
        unique=True,
        name="unique_category_prefix",
    )

    medicines.create_index(
        [("medicine_id", ASCENDING)],
        unique=True,
        name="unique_medicine_id",
    )

    medicines.create_index(
        [("medicine_code", ASCENDING)],
        unique=True,
        name="unique_medicine_code",
    )

    medicines.create_index(
        [("category_id", ASCENDING)],
        name="medicine_category_id",
    )

    medicines.create_index(
        [("medicine_name", ASCENDING)],
        name="medicine_name",
    )

    medicines.create_index(
        [
            ("medicine_name", "text"),
            ("generic_name", "text"),
            ("medicine_code", "text"),
        ],
        name="medicine_search_text",
    )


# =========================================================
# Counter helpers
# =========================================================

def _get_next_medicine_id() -> int:
    counters = _get_counters_collection()

    result = counters.find_one_and_update(
        {"_id": "medicine_id"},
        {"$inc": {"sequence_value": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )

    return int(result["sequence_value"])


def _get_next_category_id() -> int:
    counters = _get_counters_collection()

    result = counters.find_one_and_update(
        {"_id": "category_id"},
        {"$inc": {"sequence_value": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )

    return int(result["sequence_value"])


# =========================================================
# Validation helpers
# =========================================================

def _clean_text(value) -> str:
    if value is None:
        return ""

    return str(value).strip()


def _normalize_prefix(value) -> str:
    prefix = _clean_text(value).upper()

    # Keep letters and numbers only.
    return re.sub(r"[^A-Z0-9]", "", prefix)


def _validate_medicine_data(data: dict) -> tuple[bool, str]:
    required_fields = [
        "category_id",
        "medicine_name",
        "generic_name",
        "batch_prefix",
        "dosage_form",
        "strength",
        "unit",
        "warehouse_min_stock",
        "status",
    ]

    for field in required_fields:
        if field not in data:
            return False, f"Missing required field: {field}"

    try:
        category_id = int(data["category_id"])
    except (TypeError, ValueError):
        return False, "Invalid medicine category."

    if category_id <= 0:
        return False, "Invalid medicine category."

    if not _clean_text(data["medicine_name"]):
        return False, "Medicine name is required."

    if not _clean_text(data["generic_name"]):
        return False, "Generic name is required."

    if not _normalize_prefix(data["batch_prefix"]):
        return False, "Batch prefix is required."

    if not _clean_text(data["dosage_form"]):
        return False, "Dosage form is required."

    if not _clean_text(data["strength"]):
        return False, "Strength is required."

    if not _clean_text(data["unit"]):
        return False, "Unit is required."

    try:
        minimum_stock = int(data["warehouse_min_stock"])
    except (TypeError, ValueError):
        return False, "Warehouse minimum stock must be a number."

    if minimum_stock < 0:
        return False, "Warehouse minimum stock cannot be negative."

    status = _clean_text(data["status"])

    if status not in ("Active", "Inactive"):
        return False, "Status must be Active or Inactive."

    return True, ""


# =========================================================
# Category functions
# =========================================================

def get_categories() -> list[dict]:
    """
    Return all medicine categories sorted by category name.
    """

    try:
        categories = _get_categories_collection()

        documents = categories.find(
            {},
            {
                "_id": 0,
                "category_id": 1,
                "category_name": 1,
                "category_prefix": 1,
            },
        ).sort("category_name", ASCENDING)

        return list(documents)

    except PyMongoError as error:
        print(f"Category loading error: {error}")
        return []


def add_category(
    category_name: str,
    category_prefix: str,
) -> tuple[bool, str]:
    """
    Add a medicine category.

    This function may be useful for initial MongoDB category setup,
    even if the current UI does not yet contain a category form.
    """

    category_name = _clean_text(category_name)
    category_prefix = _normalize_prefix(category_prefix)

    if not category_name:
        return False, "Category name is required."

    if not category_prefix:
        return False, "Category prefix is required."

    try:
        categories = _get_categories_collection()

        category_id = _get_next_category_id()
        now = datetime.now(timezone.utc)

        categories.insert_one(
            {
                "category_id": category_id,
                "category_name": category_name,
                "category_prefix": category_prefix,
                "created_at": now,
                "updated_at": now,
            }
        )

        return True, "Medicine category added successfully."

    except DuplicateKeyError:
        return False, "Category name or prefix already exists."

    except PyMongoError as error:
        return False, f"Could not add category: {error}"


def generate_next_medicine_code(category_id: int) -> str:
    """
    Generate the next medicine code for the selected category.

    Example:
        category prefix = TAB
        existing codes = TAB001, TAB002
        next code = TAB003
    """

    try:
        category_id = int(category_id)

        categories = _get_categories_collection()
        medicines = _get_medicines_collection()

        category = categories.find_one(
            {"category_id": category_id},
            {
                "_id": 0,
                "category_prefix": 1,
            },
        )

        if category is None:
            return ""

        prefix = _normalize_prefix(category.get("category_prefix"))

        if not prefix:
            return ""

        pattern = re.compile(
            rf"^{re.escape(prefix)}(\d+)$",
            re.IGNORECASE,
        )

        last_number = 0

        matching_medicines = medicines.find(
            {
                "medicine_code": {
                    "$regex": rf"^{re.escape(prefix)}\d+$",
                    "$options": "i",
                }
            },
            {
                "_id": 0,
                "medicine_code": 1,
            },
        )

        for medicine in matching_medicines:
            medicine_code = _clean_text(
                medicine.get("medicine_code")
            ).upper()

            match = pattern.match(medicine_code)

            if match:
                number = int(match.group(1))
                last_number = max(last_number, number)

        return f"{prefix}{last_number + 1:04d}"

    except (TypeError, ValueError):
        return ""

    except PyMongoError as error:
        print(f"Medicine code generation error: {error}")
        return ""


# =========================================================
# Medicine query functions
# =========================================================

def get_medicines(search_text: str = "") -> list[dict]:
    """
    Return medicines with their category names.

    This manually performs the relationship that was previously
    handled by the MySQL INNER JOIN.
    """

    try:
        medicines_collection = _get_medicines_collection()
        categories_collection = _get_categories_collection()

        categories = categories_collection.find(
            {},
            {
                "_id": 0,
                "category_id": 1,
                "category_name": 1,
            },
        )

        category_lookup = {
            int(category["category_id"]): category.get(
                "category_name",
                "",
            )
            for category in categories
            if category.get("category_id") is not None
        }

        query = {}

        search_text = _clean_text(search_text)

        if search_text:
            # Use case-insensitive substring matching so searches such as
            # "bioderma" work even when the database does not have a text
            # index yet. The medicine collection is small, so this is also
            # reliable and fast enough for the current application.
            escaped_search = re.escape(search_text)

            matching_category_ids = [
                category_id
                for category_id, category_name
                in category_lookup.items()
                if search_text.lower() in category_name.lower()
            ]

            conditions = [
                {
                    "medicine_code": {
                        "$regex": escaped_search,
                        "$options": "i",
                    }
                },
                {
                    "medicine_name": {
                        "$regex": escaped_search,
                        "$options": "i",
                    }
                },
                {
                    "generic_name": {
                        "$regex": escaped_search,
                        "$options": "i",
                    }
                },
            ]

            if matching_category_ids:
                conditions.append(
                    {
                        "category_id": {
                            "$in": matching_category_ids,
                        }
                    }
                )

            query = {"$or": conditions}

        medicine_documents = medicines_collection.find(
            query,
            {
                "_id": 0,
                "medicine_id": 1,
                "category_id": 1,
                "medicine_code": 1,
                "medicine_name": 1,
                "generic_name": 1,
                "batch_prefix": 1,
                "dosage_form": 1,
                "strength": 1,
                "unit": 1,
                "warehouse_min_stock": 1,
                "status": 1,
                "photo_path": 1,
                "photo_name": 1,
            },
        ).sort("medicine_code", ASCENDING).limit(20)

        results = []

        for medicine in medicine_documents:
            category_id = medicine.get("category_id")

            medicine["category_name"] = category_lookup.get(
                category_id,
                "",
            )

            results.append(medicine)

        return results

    except PyMongoError as error:
        print(f"Medicine loading error: {error}")
        return []


def get_top_selling_medicines(limit: int = 3) -> list[dict]:
    """
    Return the medicines with the highest completed-sale quantity.

    Sales are stored as invoice documents with an ``items`` array, while
    older records may store one medicine directly on the sales document.
    Both shapes are normalized before the quantity is aggregated.
    """
    try:
        limit = max(int(limit), 1)
        sales = _get_sales_records_collection()

        pipeline = [
            {"$match": {"status": "Completed"}},
            {
                "$set": {
                    "normalized_items": {
                        "$cond": [
                            {
                                "$and": [
                                    {"$isArray": "$items"},
                                    {
                                        "$gt": [
                                            {"$size": {"$ifNull": ["$items", []]}},
                                            0,
                                        ]
                                    },
                                ]
                            },
                            "$items",
                            [
                                {
                                    "medicine_id": "$medicine_id",
                                    "medicine_code": {"$ifNull": ["$medicine_code", ""]},
                                    "medicine_name": "$medicine_name",
                                    "quantity": {"$ifNull": ["$quantity", 0]},
                                }
                            ],
                        ]
                    }
                }
            },
            {"$unwind": "$normalized_items"},
            {
                "$project": {
                    "medicine_id": {
                        "$convert": {
                            "input": "$normalized_items.medicine_id",
                            "to": "int",
                            "onError": 0,
                            "onNull": 0,
                        }
                    },
                    "medicine_code": {
                        "$ifNull": ["$normalized_items.medicine_code", ""]
                    },
                    "medicine_name": {
                        "$ifNull": ["$normalized_items.medicine_name", ""]
                    },
                    "quantity": {
                        "$convert": {
                            "input": "$normalized_items.quantity",
                            "to": "int",
                            "onError": 0,
                            "onNull": 0,
                        }
                    },
                }
            },
            {
                "$match": {
                    "medicine_id": {"$gt": 0}
                }
            },
            {
                "$group": {
                    "_id": "$medicine_id",
                    "medicine_code": {"$first": "$medicine_code"},
                    "medicine_name": {"$first": "$medicine_name"},
                    "quantity": {"$sum": "$quantity"},
                }
            },
            {
                "$sort": {
                    "quantity": -1,
                    "medicine_name": 1,
                }
            },
            {"$limit": limit},
        ]

        top_rows = list(sales.aggregate(pipeline, allowDiskUse=True))
        if not top_rows:
            return []

        medicine_ids = [int(row.get("_id", 0)) for row in top_rows]
        medicine_documents = _get_medicines_collection().find(
            {"medicine_id": {"$in": medicine_ids}},
            {
                "_id": 0,
                "medicine_id": 1,
                "category_id": 1,
                "medicine_code": 1,
                "medicine_name": 1,
                "generic_name": 1,
                "batch_prefix": 1,
                "dosage_form": 1,
                "strength": 1,
                "unit": 1,
                "warehouse_min_stock": 1,
                "status": 1,
                "photo_path": 1,
                "photo_data": 1,
                "photo_name": 1,
            },
        )
        medicine_lookup = {
            int(medicine["medicine_id"]): medicine
            for medicine in medicine_documents
            if medicine.get("medicine_id") is not None
        }

        results = []
        for rank, row in enumerate(top_rows, start=1):
            medicine_id = int(row.get("_id", 0))
            medicine = medicine_lookup.get(medicine_id, {})
            if not medicine:
                # Keep the sales information visible even if a historical
                # medicine master record has since been removed.
                medicine = {
                    "medicine_id": medicine_id,
                    "medicine_code": str(row.get("medicine_code") or ""),
                    "medicine_name": str(row.get("medicine_name") or ""),
                    "photo_path": "",
                    "photo_data": "",
                    "photo_name": "",
                }
            medicine["sold_quantity"] = int(row.get("quantity") or 0)
            medicine["sales_rank"] = rank
            results.append(medicine)

        return results

    except (TypeError, ValueError):
        return []
    except PyMongoError as error:
        print(f"Top-selling medicine loading error: {error}")
        return []


def get_medicine_by_id(medicine_id: int) -> dict | None:
    """
    Return one medicine document by integer medicine ID.
    """

    try:
        medicine_id = int(medicine_id)

        medicines = _get_medicines_collection()

        return medicines.find_one(
            {"medicine_id": medicine_id},
            {
                "_id": 0,
                "medicine_id": 1,
                "category_id": 1,
                "medicine_code": 1,
                "medicine_name": 1,
                "generic_name": 1,
                "batch_prefix": 1,
                "dosage_form": 1,
                "strength": 1,
                "unit": 1,
                "warehouse_min_stock": 1,
                "status": 1,
                "photo_path": 1,
                "photo_data": 1,
                "photo_name": 1,
            },
        )

    except (TypeError, ValueError):
        return None

    except PyMongoError as error:
        print(f"Medicine loading error: {error}")
        return None


def get_active_medicines() -> list[dict]:
    """
    Return active medicines for dropdowns and warehouse forms.
    """

    try:
        medicines = _get_medicines_collection()

        documents = medicines.find(
            {"status": "Active"},
            {
                "_id": 0,
                "medicine_id": 1,
                "category_id": 1,
                "medicine_code": 1,
                "medicine_name": 1,
                "generic_name": 1,
                "batch_prefix": 1,
                "dosage_form": 1,
                "strength": 1,
                "unit": 1,
                "warehouse_min_stock": 1,
                "status": 1,
                "photo_path": 1,
                "photo_data": 1,
                "photo_name": 1,
            },
        ).sort("medicine_name", ASCENDING)

        return list(documents)

    except PyMongoError as error:
        print(f"Active medicine loading error: {error}")
        return []


# =========================================================
# Medicine create/update functions
# =========================================================

def add_medicine(data: dict) -> tuple[bool, str]:
    """
    Add a new medicine document to MongoDB.
    """

    is_valid, validation_message = _validate_medicine_data(data)

    if not is_valid:
        return False, validation_message

    try:
        categories = _get_categories_collection()
        medicines = _get_medicines_collection()

        category_id = int(data["category_id"])

        category = categories.find_one(
            {"category_id": category_id},
            {
                "_id": 0,
                "category_id": 1,
            },
        )

        if category is None:
            return False, "Selected medicine category was not found."

        medicine_code = _clean_text(
            data.get("medicine_code")
        ).upper()

        if not medicine_code:
            medicine_code = generate_next_medicine_code(
                category_id
            )

        if not medicine_code:
            return False, "Could not generate medicine code."

        medicine_id = _get_next_medicine_id()
        now = datetime.now(timezone.utc)

        medicines.insert_one(
            {
                "medicine_id": medicine_id,
                "category_id": category_id,
                "medicine_code": medicine_code,
                "medicine_name": _clean_text(
                    data["medicine_name"]
                ),
                "generic_name": _clean_text(
                    data["generic_name"]
                ),
                "batch_prefix": _normalize_prefix(
                    data["batch_prefix"]
                ),
                "dosage_form": _clean_text(
                    data["dosage_form"]
                ),
                "strength": _clean_text(
                    data["strength"]
                ),
                "unit": _clean_text(
                    data["unit"]
                ),
                "warehouse_min_stock": int(
                    data["warehouse_min_stock"]
                ),
                "status": _clean_text(
                    data["status"]
                ),
                "photo_path": _clean_text(
                    data.get("photo_path")
                ),
                "photo_data": _clean_text(
                    data.get("photo_data")
                ),
                "photo_name": _clean_text(
                    data.get("photo_name")
                ),
                "created_at": now,
                "updated_at": now,
            }
        )

        return True, "Medicine added successfully."

    except DuplicateKeyError:
        return False, "Medicine code already exists."

    except PyMongoError as error:
        return False, f"Could not add medicine: {error}"

    except (TypeError, ValueError) as error:
        return False, f"Invalid medicine data: {error}"


def update_medicine(
    medicine_id: int,
    data: dict,
) -> tuple[bool, str]:
    """
    Update an existing medicine record.

    The medicine code is preserved, matching the behavior
    of your original MySQL function.
    """

    is_valid, validation_message = _validate_medicine_data(data)

    if not is_valid:
        return False, validation_message

    try:
        medicine_id = int(medicine_id)
        category_id = int(data["category_id"])

        categories = _get_categories_collection()
        medicines = _get_medicines_collection()

        category = categories.find_one(
            {"category_id": category_id},
            {
                "_id": 0,
                "category_id": 1,
            },
        )

        if category is None:
            return False, "Selected medicine category was not found."

        result = medicines.update_one(
            {"medicine_id": medicine_id},
            {
                "$set": {
                    "category_id": category_id,
                    "medicine_name": _clean_text(
                        data["medicine_name"]
                    ),
                    "generic_name": _clean_text(
                        data["generic_name"]
                    ),
                    "batch_prefix": _normalize_prefix(
                        data["batch_prefix"]
                    ),
                    "dosage_form": _clean_text(
                        data["dosage_form"]
                    ),
                    "strength": _clean_text(
                        data["strength"]
                    ),
                    "unit": _clean_text(
                        data["unit"]
                    ),
                    "warehouse_min_stock": int(
                        data["warehouse_min_stock"]
                    ),
                    "status": _clean_text(
                        data["status"]
                    ),
                    "photo_path": _clean_text(
                        data.get("photo_path")
                    ),
                    "photo_data": _clean_text(
                        data.get("photo_data")
                    ),
                    "photo_name": _clean_text(
                        data.get("photo_name")
                    ),
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )

        if result.matched_count == 0:
            return False, "Medicine was not found."

        if result.modified_count == 0:
            return False, "Medicine was not found or nothing changed."

        return True, "Medicine updated successfully."

    except DuplicateKeyError:
        return False, "Medicine code already exists."

    except PyMongoError as error:
        return False, f"Could not update medicine: {error}"

    except (TypeError, ValueError) as error:
        return False, f"Invalid medicine data: {error}"


def change_medicine_status(
    medicine_id: int,
    status: str,
) -> tuple[bool, str]:
    """
    Change a medicine status to Active or Inactive.
    """

    status = _clean_text(status)

    if status not in ("Active", "Inactive"):
        return False, "Status must be Active or Inactive."

    try:
        medicine_id = int(medicine_id)

        medicines = _get_medicines_collection()

        result = medicines.update_one(
            {"medicine_id": medicine_id},
            {
                "$set": {
                    "status": status,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )

        if result.matched_count == 0:
            return False, "Medicine was not found."

        if result.modified_count == 0:
            return False, f"Medicine is already {status}."

        return True, "Medicine status updated successfully."

    except PyMongoError as error:
        return False, f"Could not update medicine status: {error}"

    except (TypeError, ValueError):
        return False, "Invalid medicine ID."


# =========================================================
# Initial setup helper
# =========================================================

def seed_default_categories() -> None:
    """
    Insert basic categories only when the collection is empty.

    You can change these categories later based on your project.
    """

    categories = _get_categories_collection()

    if categories.count_documents({}) > 0:
        return

    default_categories = [
        ("Tablet", "TAB"),
        ("Capsule", "CAP"),
        ("Syrup", "SYR"),
        ("Injection", "INJ"),
        ("Cream", "CRM"),
        ("Drops", "DRP"),
    ]

    for category_name, category_prefix in default_categories:
        success, message = add_category(
            category_name,
            category_prefix,
        )

        print(message)


# =========================================================
# Test
# =========================================================

if __name__ == "__main__":
    try:
        create_medicine_indexes()
        print("Medicine indexes created successfully.")

        seed_default_categories()

        print("\nCategories:")
        for category in get_categories():
            print(category)

    except Exception as error:
        print(f"Medicine service test error: {error}")
