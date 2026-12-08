import re
from datetime import date, datetime, time, timedelta, timezone

from pymongo import ASCENDING
from pymongo.errors import PyMongoError

from database.mongo_connection import get_database


# =========================================================
# Collection helpers
# =========================================================

def _get_warehouse_stock_collection():
    return get_database()["warehouse_stock"]


def _get_medicines_collection():
    return get_database()["medicines"]


def _get_categories_collection():
    return get_database()["medicine_categories"]


# =========================================================
# Indexes
# =========================================================

def create_inventory_indexes() -> None:
    """Create indexes used by warehouse inventory queries."""

    stock = _get_warehouse_stock_collection()
    medicines = _get_medicines_collection()
    categories = _get_categories_collection()

    stock.create_index(
        [("warehouse_stock_id", ASCENDING)],
        unique=True,
        name="unique_warehouse_stock_id",
    )
    stock.create_index(
        [("medicine_id", ASCENDING), ("batch_number", ASCENDING)],
        unique=True,
        name="unique_inventory_medicine_batch",
    )
    stock.create_index(
        [("expiry_date", ASCENDING)],
        name="warehouse_stock_expiry",
    )
    stock.create_index(
        [("quantity_available", ASCENDING)],
        name="warehouse_stock_quantity",
    )

    medicines.create_index(
        [("medicine_id", ASCENDING)],
        unique=True,
        name="unique_medicine_id",
    )
    medicines.create_index(
        [("category_id", ASCENDING)],
        name="medicine_category_lookup",
    )
    medicines.create_index(
        [("medicine_code", ASCENDING)],
        name="medicine_code_lookup",
    )
    medicines.create_index(
        [("medicine_name", ASCENDING)],
        name="medicine_name_lookup",
    )

    categories.create_index(
        [("category_id", ASCENDING)],
        unique=True,
        name="unique_category_id",
    )


# =========================================================
# Utility helpers
# =========================================================

def _clean_text(value) -> str:
    return "" if value is None else str(value).strip()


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
    """Convert MongoDB date values to timezone-aware datetime objects."""

    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)

    if isinstance(value, date):
        return datetime.combine(value, time.min, tzinfo=timezone.utc)

    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None

        try:
            parsed = datetime.fromisoformat(value)
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return None

    return None


def _empty_summary() -> dict:
    return {
        "total_medicines": 0,
        "total_quantity": 0,
        "low_stock": 0,
        "low_stock_items": [],
        "near_expiry": 0,
        "expired": 0,
    }


# =========================================================
# Warehouse inventory pagination
# =========================================================

def get_warehouse_inventory(
    search_text: str = "",
    category: str = "All Categories",
    stock_status: str = "All Stock Status",
    expiry_status: str = "All Expiry Status",
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[dict], int]:
    """
    Return one page of warehouse inventory and the total matching row count.

    Filters and pagination are applied inside MongoDB, so the UI only receives
    the requested page instead of loading every warehouse batch.
    """

    try:
        stock_collection = _get_warehouse_stock_collection()

        page = max(_to_integer(page, 1), 1)
        page_size = max(_to_integer(page_size, 20), 1)
        skip_count = (page - 1) * page_size

        search_text = _clean_text(search_text)
        category = _clean_text(category) or "All Categories"
        stock_status = _clean_text(stock_status) or "All Stock Status"
        expiry_status = _clean_text(expiry_status) or "All Expiry Status"

        today_start = datetime.combine(
            datetime.now(timezone.utc).date(),
            time.min,
            tzinfo=timezone.utc,
        )
        near_expiry_limit = today_start + timedelta(days=90)

        pipeline = [
            {
                "$lookup": {
                    "from": "medicines",
                    "localField": "medicine_id",
                    "foreignField": "medicine_id",
                    "as": "medicine",
                }
            },
            {"$unwind": "$medicine"},
            {
                "$lookup": {
                    "from": "medicine_categories",
                    "localField": "medicine.category_id",
                    "foreignField": "category_id",
                    "as": "category",
                }
            },
            {
                "$unwind": {
                    "path": "$category",
                    "preserveNullAndEmptyArrays": True,
                }
            },
            {
                "$addFields": {
                    "category_name_value": {
                        "$ifNull": [
                            "$category.category_name",
                            {"$ifNull": ["$medicine.category_name", ""]},
                        ]
                    },
                    "minimum_stock_value": {
                        "$convert": {
                            "input": "$medicine.warehouse_min_stock",
                            "to": "int",
                            "onError": 0,
                            "onNull": 0,
                        }
                    },
                    "quantity_value": {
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

        match_conditions = []

        if search_text:
            safe_search = re.escape(search_text)
            regex = {"$regex": safe_search, "$options": "i"}
            match_conditions.append(
                {
                    "$or": [
                        {"medicine.medicine_code": regex},
                        {"medicine.medicine_name": regex},
                        {"medicine.generic_name": regex},
                        {"batch_number": regex},
                        {"category_name_value": regex},
                    ]
                }
            )

        if category != "All Categories":
            match_conditions.append({"category_name_value": category})

        if stock_status == "In Stock":
            match_conditions.append(
                {"$expr": {"$gt": ["$quantity_value", "$minimum_stock_value"]}}
            )
        elif stock_status == "Low Stock":
            match_conditions.append(
                {"$expr": {"$lte": ["$quantity_value", "$minimum_stock_value"]}}
            )

        if expiry_status == "Valid":
            match_conditions.append(
                {
                    "$or": [
                        {"expiry_date": {"$gt": near_expiry_limit}},
                        {"expiry_date": None},
                        {"expiry_date": {"$exists": False}},
                    ]
                }
            )
        elif expiry_status == "Near Expiry":
            match_conditions.append(
                {
                    "expiry_date": {
                        "$gte": today_start,
                        "$lte": near_expiry_limit,
                    }
                }
            )
        elif expiry_status == "Expired":
            match_conditions.append({"expiry_date": {"$lt": today_start}})

        if match_conditions:
            pipeline.append({"$match": {"$and": match_conditions}})

        pipeline.extend(
            [
                {
                    "$sort": {
                        "medicine.medicine_name": ASCENDING,
                        "expiry_date": ASCENDING,
                        "warehouse_stock_id": ASCENDING,
                    }
                },
                {
                    "$facet": {
                        "metadata": [{"$count": "total"}],
                        "records": [
                            {"$skip": skip_count},
                            {"$limit": page_size},
                            {
                                "$project": {
                                    "_id": 0,
                                    "warehouse_stock_id": 1,
                                    "medicine_id": 1,
                                    "medicine_code": "$medicine.medicine_code",
                                    "medicine_name": "$medicine.medicine_name",
                                    "generic_name": "$medicine.generic_name",
                                    "category_name": "$category_name_value",
                                    "unit": "$medicine.unit",
                                    "warehouse_min_stock": "$minimum_stock_value",
                                    "batch_number": 1,
                                    "expiry_date": 1,
                                    "quantity_available": "$quantity_value",
                                    "purchase_price": 1,
                                    "updated_at": 1,
                                }
                            },
                        ],
                    }
                },
            ]
        )

        result = list(stock_collection.aggregate(pipeline))
        if not result:
            return [], 0

        facet = result[0]
        records = facet.get("records", [])
        metadata = facet.get("metadata", [])
        total_records = metadata[0]["total"] if metadata else 0

        for record in records:
            record["warehouse_stock_id"] = _to_integer(
                record.get("warehouse_stock_id")
            )
            record["medicine_id"] = _to_integer(record.get("medicine_id"))
            record["medicine_code"] = _clean_text(record.get("medicine_code"))
            record["medicine_name"] = _clean_text(record.get("medicine_name"))
            record["generic_name"] = _clean_text(record.get("generic_name"))
            record["category_name"] = _clean_text(record.get("category_name"))
            record["unit"] = _clean_text(record.get("unit"))
            record["warehouse_min_stock"] = _to_integer(
                record.get("warehouse_min_stock")
            )
            record["batch_number"] = _clean_text(record.get("batch_number"))
            record["quantity_available"] = _to_integer(
                record.get("quantity_available")
            )
            record["purchase_price"] = _to_float(record.get("purchase_price"))

        return records, _to_integer(total_records)

    except PyMongoError as error:
        print(f"Inventory loading error: {error}")
        return [], 0
    except Exception as error:
        print(f"Inventory loading error: {error}")
        return [], 0


def get_inventory_categories() -> list[str]:
    """Return category names for the warehouse inventory filter."""

    try:
        categories = _get_categories_collection().find(
            {},
            {"_id": 0, "category_name": 1},
        ).sort("category_name", ASCENDING)

        return [
            _clean_text(item.get("category_name"))
            for item in categories
            if _clean_text(item.get("category_name"))
        ]
    except Exception as error:
        print(f"Inventory category loading error: {error}")
        return []


# =========================================================
# Inventory summary
# =========================================================

def get_inventory_summary() -> dict:
    """Return warehouse-wide summary values for the dashboard cards."""

    try:
        stock_collection = _get_warehouse_stock_collection()
        medicines_collection = _get_medicines_collection()

        medicines = list(
            medicines_collection.find(
                {},
                {
                    "_id": 0,
                    "medicine_id": 1,
                    "medicine_code": 1,
                    "medicine_name": 1,
                    "unit": 1,
                    "warehouse_min_stock": 1,
                },
            )
        )

        medicine_lookup = {
            _to_integer(medicine.get("medicine_id")): medicine
            for medicine in medicines
        }

        quantity_by_medicine = {}
        total_quantity = 0
        near_expiry = 0
        expired = 0

        today_start = datetime.combine(
            datetime.now(timezone.utc).date(),
            time.min,
            tzinfo=timezone.utc,
        )
        near_expiry_limit = today_start + timedelta(days=90)

        stock_documents = stock_collection.find(
            {},
            {
                "_id": 0,
                "medicine_id": 1,
                "quantity_available": 1,
                "expiry_date": 1,
            },
        )

        for stock in stock_documents:
            medicine_id = _to_integer(stock.get("medicine_id"))
            if medicine_id not in medicine_lookup:
                continue

            quantity = _to_integer(stock.get("quantity_available"))
            total_quantity += quantity
            quantity_by_medicine[medicine_id] = (
                quantity_by_medicine.get(medicine_id, 0) + quantity
            )

            expiry_date = _normalize_datetime(stock.get("expiry_date"))
            if expiry_date is None:
                continue

            if expiry_date < today_start:
                expired += 1
            elif expiry_date <= near_expiry_limit:
                near_expiry += 1

        low_stock_items = []
        for medicine_id, total_medicine_quantity in quantity_by_medicine.items():
            medicine = medicine_lookup[medicine_id]
            minimum_stock = _to_integer(medicine.get("warehouse_min_stock"))
            if total_medicine_quantity <= minimum_stock:
                low_stock_items.append(
                    {
                        "medicine_code": str(medicine.get("medicine_code") or ""),
                        "medicine_name": str(medicine.get("medicine_name") or "Medicine"),
                        "unit": str(medicine.get("unit") or "units"),
                        "quantity": total_medicine_quantity,
                        "minimum_stock": minimum_stock,
                    }
                )

        low_stock_items.sort(
            key=lambda item: (
                item["quantity"] - item["minimum_stock"],
                item["medicine_name"].lower(),
            )
        )

        return {
            "total_medicines": len(quantity_by_medicine),
            "total_quantity": total_quantity,
            "low_stock": len(low_stock_items),
            "low_stock_items": low_stock_items,
            "near_expiry": near_expiry,
            "expired": expired,
        }

    except PyMongoError as error:
        print(f"Inventory summary error: {error}")
        return _empty_summary()
    except Exception as error:
        print(f"Inventory summary error: {error}")
        return _empty_summary()


if __name__ == "__main__":
    try:
        create_inventory_indexes()
        print("Inventory indexes created successfully.")
        print("\nInventory summary:")
        print(get_inventory_summary())
        print("\nFirst inventory page:")
        records, total = get_warehouse_inventory(page=1, page_size=20)
        print(f"Showing {len(records)} of {total}")
        for item in records:
            print(item)
    except Exception as error:
        print(f"Inventory service test error: {error}")
