import re
from datetime import date, datetime, time, timezone

from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError

from database.mongo_connection import get_database


# =========================================================
# Collection helpers
# =========================================================

def _get_stock_transfers_collection():
    return get_database()["stock_transfers"]


def _get_stock_transfer_items_collection():
    return get_database()["stock_transfer_items"]


def _get_warehouse_stock_collection():
    return get_database()["warehouse_stock"]


def _get_branch_stock_collection():
    return get_database()["branch_stock"]


def _get_branch_medicine_settings_collection():
    return get_database()["branch_medicine_settings"]


def _get_branches_collection():
    return get_database()["branches"]


def _get_medicines_collection():
    return get_database()["medicines"]


def _get_counters_collection():
    return get_database()["counters"]


# =========================================================
# Indexes
# =========================================================

def create_stock_transfer_indexes() -> None:
    transfers = _get_stock_transfers_collection()
    transfer_items = _get_stock_transfer_items_collection()
    warehouse_stock = _get_warehouse_stock_collection()
    branch_stock = _get_branch_stock_collection()
    branch_settings = _get_branch_medicine_settings_collection()
    branches = _get_branches_collection()
    medicines = _get_medicines_collection()

    transfers.create_index(
        [("transfer_id", ASCENDING)],
        unique=True,
        name="unique_transfer_id",
    )
    transfers.create_index(
        [("transfer_no", ASCENDING)],
        unique=True,
        name="unique_transfer_no",
    )
    transfers.create_index(
        [("branch_id", ASCENDING)],
        name="transfer_branch_lookup",
    )
    transfers.create_index(
        [("transfer_date", DESCENDING)],
        name="transfer_date_lookup",
    )

    transfer_items.create_index(
        [("transfer_item_id", ASCENDING)],
        unique=True,
        name="unique_transfer_item_id",
    )
    transfer_items.create_index(
        [("transfer_id", ASCENDING)],
        name="transfer_item_transfer_lookup",
    )
    transfer_items.create_index(
        [
            ("transfer_id", ASCENDING),
            ("warehouse_stock_id", ASCENDING),
        ],
        unique=True,
        name="unique_transfer_warehouse_batch",
    )

    warehouse_stock.create_index(
        [("warehouse_stock_id", ASCENDING)],
        unique=True,
        name="unique_warehouse_stock_id",
    )
    warehouse_stock.create_index(
        [
            ("medicine_id", ASCENDING),
            ("batch_number", ASCENDING),
        ],
        unique=True,
        name="unique_medicine_batch",
    )
    warehouse_stock.create_index(
        [("quantity_available", ASCENDING)],
        name="warehouse_available_quantity",
    )
    warehouse_stock.create_index(
        [("expiry_date", ASCENDING)],
        name="warehouse_expiry_date",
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

    branch_settings.create_index(
        [
            ("branch_id", ASCENDING),
            ("medicine_id", ASCENDING),
        ],
        unique=True,
        name="unique_branch_medicine_setting",
    )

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


# =========================================================
# Counter helpers
# =========================================================

def _get_next_sequence(
    counter_name: str,
    collection,
    id_field: str,
) -> int:
    """
    Return an ID greater than both the counter and imported dataset IDs.

    Imported MongoDB datasets may already contain numeric IDs while the
    counters collection is empty or behind. Synchronising here prevents a
    new transfer from reusing an existing transfer_id/transfer_item_id.
    """
    latest = collection.find_one(
        {id_field: {"$type": "number"}},
        {id_field: 1},
        sort=[(id_field, DESCENDING)],
    )
    highest_existing_id = _safe_int(
        latest.get(id_field) if latest else 0
    )

    result = _get_counters_collection().find_one_and_update(
        {"_id": counter_name},
        [
            {
                "$set": {
                    "sequence_value": {
                        "$add": [
                            {
                                "$max": [
                                    {
                                        "$ifNull": [
                                            "$sequence_value",
                                            0,
                                        ]
                                    },
                                    highest_existing_id,
                                ]
                            },
                            1,
                        ]
                    }
                }
            }
        ],
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return int(result["sequence_value"])


def _get_next_transfer_id() -> int:
    return _get_next_sequence(
        "stock_transfer_id",
        _get_stock_transfers_collection(),
        "transfer_id",
    )


def _get_next_transfer_item_id() -> int:
    return _get_next_sequence(
        "stock_transfer_item_id",
        _get_stock_transfer_items_collection(),
        "transfer_item_id",
    )


def _get_next_branch_stock_id() -> int:
    return _get_next_sequence(
        "branch_stock_id",
        _get_branch_stock_collection(),
        "branch_stock_id",
    )


def _as_utc_date(value) -> date | None:
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone(timezone.utc)
        return value.date()
    if isinstance(value, date):
        return value
    return None


# =========================================================
# Utility helpers
# =========================================================

def _clean_text(value) -> str:
    return "" if value is None else str(value).strip()


def _safe_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _safe_float(value, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _to_integer(value, field_name: str) -> tuple[int | None, str]:
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None, f"{field_name} must be a whole number."

    if number <= 0:
        return None, f"{field_name} must be greater than zero."

    return number, ""


def _to_positive_float(value, field_name: str) -> tuple[float | None, str]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None, f"{field_name} must be a valid number."

    if number <= 0:
        return None, f"{field_name} must be greater than zero."

    return number, ""


# =========================================================
# Transfer-number generation
# =========================================================

def generate_next_transfer_number() -> str:
    """
    Read only the latest zero-padded transfer number.

    This avoids scanning every transfer document when the window opens.
    """
    try:
        latest = _get_stock_transfers_collection().find_one(
            {
                "transfer_no": {
                    "$regex": r"^TR\d{6}$",
                    "$options": "i",
                }
            },
            {"_id": 0, "transfer_no": 1},
            sort=[("transfer_no", DESCENDING)],
        )

        if not latest:
            return "TR000001"

        match = re.fullmatch(
            r"TR(\d{6})",
            _clean_text(latest.get("transfer_no")).upper(),
        )

        if not match:
            return "TR000001"

        return f"TR{int(match.group(1)) + 1:06d}"

    except Exception as error:
        print(f"Transfer number generation error: {error}")
        return ""


# =========================================================
# Active branches
# =========================================================

def get_active_branches() -> list[dict]:
    try:
        return list(
            _get_branches_collection().find(
                {"status": "Active"},
                {
                    "_id": 0,
                    "branch_id": 1,
                    "branch_code": 1,
                    "branch_name": 1,
                },
            ).sort("branch_name", ASCENDING)
        )
    except Exception as error:
        print(f"Branch loading error: {error}")
        return []


# =========================================================
# Branch minimum-stock settings
# =========================================================

def get_branch_minimum_stock(
    branch_id: int,
    medicine_id: int,
) -> int | None:
    """Return the saved setting, falling back to legacy branch_stock data."""
    branch_id = _safe_int(branch_id)
    medicine_id = _safe_int(medicine_id)
    if branch_id <= 0 or medicine_id <= 0:
        return None

    settings = _get_branch_medicine_settings_collection()
    setting = settings.find_one(
        {"branch_id": branch_id, "medicine_id": medicine_id},
        {"_id": 0, "minimum_stock": 1},
    )
    if setting is not None and setting.get("minimum_stock") is not None:
        return max(0, _safe_int(setting.get("minimum_stock")))

    legacy = _get_branch_stock_collection().find_one(
        {
            "branch_id": branch_id,
            "medicine_id": medicine_id,
            "minimum_stock": {"$exists": True, "$ne": None},
        },
        {"_id": 0, "minimum_stock": 1},
        sort=[("updated_at", DESCENDING), ("branch_stock_id", DESCENDING)],
    )
    if legacy is None:
        return None
    return max(0, _safe_int(legacy.get("minimum_stock")))


def save_branch_minimum_stock(
    branch_id: int,
    medicine_id: int,
    minimum_stock: int,
    updated_by: int | None = None,
) -> tuple[bool, str]:
    """Create or update one minimum for a branch + medicine."""
    branch_id = _safe_int(branch_id)
    medicine_id = _safe_int(medicine_id)
    minimum_stock = _safe_int(minimum_stock, -1)

    if branch_id <= 0:
        return False, "Please select a destination branch."
    if medicine_id <= 0:
        return False, "Please select a medicine batch."
    if minimum_stock <= 0:
        return False, "Minimum stock must be greater than zero."

    try:
        now = datetime.now(timezone.utc)
        _get_branch_medicine_settings_collection().update_one(
            {"branch_id": branch_id, "medicine_id": medicine_id},
            {
                "$set": {
                    "minimum_stock": minimum_stock,
                    "updated_by": updated_by,
                    "updated_at": now,
                },
                "$setOnInsert": {"created_at": now},
            },
            upsert=True,
        )
        return True, "Minimum stock saved successfully."
    except Exception as error:
        return False, f"Could not save minimum stock: {error}"


# =========================================================
# Paginated warehouse stock
# =========================================================

def get_warehouse_stock(
    search_text: str = "",
    page: int = 1,
    page_size: int = 20,
    medicine_id: int | None = None,
    batch_number: str = "",
) -> tuple[list[dict], int]:
    """
    Return one page of available warehouse batches.

    Joining, filtering, sorting, counting, and pagination are all
    performed by MongoDB.
    """
    try:
        page = max(_safe_int(page, 1), 1)
        page_size = max(_safe_int(page_size, 20), 1)
        skip_count = (page - 1) * page_size
        search_text = _clean_text(search_text)

        stock_match = {
            "quantity_available": {"$gt": 0},
            "expiry_date": {
                "$gte": datetime.combine(
                    date.today(),
                    time.min,
                    tzinfo=timezone.utc,
                )
            },
        }

        requested_medicine_id = _safe_int(medicine_id)
        if requested_medicine_id > 0:
            stock_match["medicine_id"] = requested_medicine_id

        requested_batch = _clean_text(batch_number)
        if requested_batch:
            stock_match["batch_number"] = requested_batch

        pipeline = [
            {
                "$match": stock_match
            },
            {
                "$lookup": {
                    "from": "medicines",
                    "localField": "medicine_id",
                    "foreignField": "medicine_id",
                    "as": "medicine",
                }
            },
            {"$unwind": "$medicine"},
        ]

        if search_text:
            regex = {
                "$regex": re.escape(search_text),
                "$options": "i",
            }
            pipeline.append(
                {
                    "$match": {
                        "$or": [
                            {"medicine.medicine_code": regex},
                            {"medicine.medicine_name": regex},
                            {"medicine.generic_name": regex},
                            {"batch_number": regex},
                        ]
                    }
                }
            )

        pipeline.extend(
            [
                {
                    "$sort": {
                        "expiry_date": ASCENDING,
                        "medicine.medicine_name": ASCENDING,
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
                                    "unit": "$medicine.unit",
                                    "batch_number": 1,
                                    "expiry_date": 1,
                                    "quantity_available": 1,
                                    "purchase_price": 1,
                                }
                            },
                        ],
                    }
                },
            ]
        )

        result = list(
            _get_warehouse_stock_collection().aggregate(
                pipeline,
                allowDiskUse=True,
            )
        )

        if not result:
            return [], 0

        facet = result[0]
        metadata = facet.get("metadata", [])
        total_records = (
            _safe_int(metadata[0].get("total"))
            if metadata
            else 0
        )

        records = []
        for document in facet.get("records", []):
            records.append(
                {
                    "warehouse_stock_id": _safe_int(
                        document.get("warehouse_stock_id")
                    ),
                    "medicine_id": _safe_int(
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
                    "unit": _clean_text(
                        document.get("unit")
                    ),
                    "batch_number": _clean_text(
                        document.get("batch_number")
                    ),
                    "expiry_date": document.get("expiry_date"),
                    "quantity_available": _safe_int(
                        document.get("quantity_available")
                    ),
                    "purchase_price": _safe_float(
                        document.get("purchase_price")
                    ),
                }
            )

        return records, total_records

    except Exception as error:
        print(f"Warehouse stock loading error: {error}")
        return [], 0


# =========================================================
# Transfer validation
# =========================================================

def _validate_transfer(
    data: dict,
    transfer_items: list[dict],
) -> tuple[bool, str, dict | None, list[dict] | None]:
    if not isinstance(data, dict):
        return False, "Invalid transfer information.", None, None

    transfer_no = _clean_text(data.get("transfer_no")).upper()

    if not transfer_no:
        return False, "Transfer number is required.", None, None

    branch_id, error = _to_integer(
        data.get("branch_id"),
        "Destination branch",
    )
    if error:
        return False, error, None, None

    if not transfer_items:
        return False, "Please add at least one medicine batch.", None, None

    cleaned_items = []
    selected_stock_ids = set()

    for index, item in enumerate(transfer_items, start=1):
        if not isinstance(item, dict):
            return False, f"Transfer item {index} is invalid.", None, None

        warehouse_stock_id, error = _to_integer(
            item.get("warehouse_stock_id"),
            f"Warehouse stock ID in item {index}",
        )
        if error:
            return False, error, None, None

        quantity, error = _to_integer(
            item.get("quantity"),
            f"Transfer quantity in item {index}",
        )
        if error:
            return False, error, None, None

        selling_price, error = _to_positive_float(
            item.get("selling_price"),
            f"Selling price in item {index}",
        )
        if error:
            return False, error, None, None

        minimum_stock, error = _to_integer(
            item.get("minimum_stock"),
            f"Minimum stock in item {index}",
        )
        if error:
            return False, error, None, None

        if warehouse_stock_id in selected_stock_ids:
            return (
                False,
                f"The same warehouse batch appears more than once in item {index}.",
                None,
                None,
            )

        selected_stock_ids.add(warehouse_stock_id)
        cleaned_items.append(
            {
                "warehouse_stock_id": warehouse_stock_id,
                "medicine_id": _safe_int(item.get("medicine_id")),
                "batch_number": _clean_text(item.get("batch_number")),
                "quantity": quantity,
                "selling_price": selling_price,
                "minimum_stock": minimum_stock,
            }
        )

    cleaned_data = {
        "transfer_no": transfer_no,
        "branch_id": branch_id,
        "notes": _clean_text(data.get("notes")) or None,
        "created_by": data.get("created_by"),
    }

    return True, "", cleaned_data, cleaned_items


# =========================================================
# Create stock transfer
# =========================================================

def create_stock_transfer(
    data: dict,
    transfer_items: list[dict],
) -> tuple[bool, str]:
    valid, message, cleaned_data, cleaned_items = _validate_transfer(
        data,
        transfer_items,
    )

    if not valid:
        return False, message

    transfers = _get_stock_transfers_collection()
    transfer_items_collection = _get_stock_transfer_items_collection()
    warehouse_stock_collection = _get_warehouse_stock_collection()
    branch_stock_collection = _get_branch_stock_collection()
    branch_settings_collection = (
        _get_branch_medicine_settings_collection()
    )
    branches = _get_branches_collection()

    transfer_id = None
    inserted_transfer_item_ids = []
    warehouse_changes = []
    branch_changes = []

    try:
        branch = branches.find_one(
            {
                "branch_id": cleaned_data["branch_id"],
                "status": "Active",
            },
            {"_id": 0, "branch_id": 1},
        )

        if branch is None:
            return False, "Destination branch was not found or is inactive."

        if transfers.find_one(
            {"transfer_no": cleaned_data["transfer_no"]},
            {"_id": 0, "transfer_id": 1},
        ):
            return False, "Transfer number already exists."

        validated_items = []

        for item in cleaned_items:
            selected_batch_filter = {
                "warehouse_stock_id": item["warehouse_stock_id"],
                "medicine_id": item["medicine_id"],
                "batch_number": item["batch_number"],
            }
            warehouse_stock = warehouse_stock_collection.find_one(
                selected_batch_filter,
                {
                    "_id": 0,
                    "warehouse_stock_id": 1,
                    "medicine_id": 1,
                    "batch_number": 1,
                    "expiry_date": 1,
                    "quantity_available": 1,
                    "purchase_price": 1,
                },
            )

            if warehouse_stock is None:
                return (
                    False,
                    "The exact selected warehouse batch was not found. "
                    "Refresh Stock Transfer and select it again.",
                )

            actual_medicine_id = _safe_int(
                warehouse_stock.get("medicine_id")
            )
            actual_batch_number = _clean_text(
                warehouse_stock.get("batch_number")
            )

            if (
                item["medicine_id"] <= 0
                or item["medicine_id"] != actual_medicine_id
                or not item["batch_number"]
                or item["batch_number"] != actual_batch_number
            ):
                return (
                    False,
                    "The selected warehouse row no longer matches its "
                    "medicine batch. Refresh Stock Transfer and select "
                    "the batch again.",
                )

            expiry_date = _as_utc_date(
                warehouse_stock.get("expiry_date")
            )
            if expiry_date is None:
                return (
                    False,
                    f"Batch {actual_batch_number} has no valid expiry date.",
                )
            if expiry_date < date.today():
                return (
                    False,
                    f"Batch {actual_batch_number} is expired and cannot "
                    "be transferred.",
                )

            available_quantity = _safe_int(
                warehouse_stock.get("quantity_available")
            )

            if item["quantity"] > available_quantity:
                return (
                    False,
                    f"Insufficient stock for batch "
                    f"{warehouse_stock.get('batch_number', '')}. "
                    f"Available quantity: {available_quantity}.",
                )

            validated_items.append(
                {
                    **item,
                    "medicine_id": actual_medicine_id,
                    "batch_number": actual_batch_number,
                    "expiry_date": warehouse_stock.get("expiry_date"),
                    "purchase_price": _safe_float(
                        warehouse_stock.get("purchase_price")
                    ),
                }
            )

        now = datetime.now(timezone.utc)
        transfer_id = _get_next_transfer_id()

        transfers.insert_one(
            {
                "transfer_id": transfer_id,
                "transfer_no": cleaned_data["transfer_no"],
                "branch_id": cleaned_data["branch_id"],
                "transfer_date": now,
                "status": "Pending",
                "notes": cleaned_data["notes"],
                "created_by": cleaned_data["created_by"],
                "created_at": now,
                "updated_at": now,
            }
        )

        for item in validated_items:
            transfer_item_id = _get_next_transfer_item_id()

            transfer_items_collection.insert_one(
                {
                    "transfer_item_id": transfer_item_id,
                    "transfer_id": transfer_id,
                    "receive_status": "Pending",
                    "warehouse_stock_id": item["warehouse_stock_id"],
                    "medicine_id": item["medicine_id"],
                    "batch_number": item["batch_number"],
                    "expiry_date": item["expiry_date"],
                    "quantity": item["quantity"],
                    "purchase_price": item["purchase_price"],
                    "selling_price": item["selling_price"],
                    "created_at": now,
                }
            )

            inserted_transfer_item_ids.append(transfer_item_id)

            warehouse_result = warehouse_stock_collection.update_one(
                {
                    "warehouse_stock_id": item["warehouse_stock_id"],
                    "medicine_id": item["medicine_id"],
                    "batch_number": item["batch_number"],
                    "quantity_available": {"$gte": item["quantity"]},
                },
                {
                    "$inc": {
                        "quantity_available": -item["quantity"]
                    },
                    "$set": {"updated_at": now},
                },
            )

            if warehouse_result.modified_count != 1:
                raise RuntimeError(
                    "Warehouse stock changed during the transfer. "
                    f"Reload batch {item['batch_number']} and try again."
                )

            warehouse_changes.append(
                {
                    "warehouse_stock_id": item["warehouse_stock_id"],
                    "medicine_id": item["medicine_id"],
                    "batch_number": item["batch_number"],
                    "quantity": item["quantity"],
                }
            )

        # Save one minimum-stock setting per branch and medicine. This
        # intentionally stays outside transfer_items and branch-stock batches.
        for item in validated_items:
            branch_settings_collection.update_one(
                {
                    "branch_id": cleaned_data["branch_id"],
                    "medicine_id": item["medicine_id"],
                },
                {
                    "$set": {
                        "minimum_stock": item["minimum_stock"],
                        "updated_by": cleaned_data["created_by"],
                        "updated_at": now,
                    },
                    "$setOnInsert": {"created_at": now},
                },
                upsert=True,
            )

        return True, "Stock transfer created successfully and is pending branch acceptance."

    except DuplicateKeyError:
        _rollback_stock_transfer(
            transfer_id,
            inserted_transfer_item_ids,
            warehouse_changes,
            branch_changes,
        )
        return False, "Transfer number already exists."

    except Exception as error:
        _rollback_stock_transfer(
            transfer_id,
            inserted_transfer_item_ids,
            warehouse_changes,
            branch_changes,
        )
        return False, f"Could not complete stock transfer: {error}"



# =========================================================
# Branch receiving / rejection
# =========================================================

def receive_stock_transfer_item(
    transfer_id: int,
    transfer_item_id: int,
    received_by: int | None = None,
) -> tuple[bool, str]:
    """Accept exactly one medicine/batch from a pending transfer."""
    transfers = _get_stock_transfers_collection()
    transfer_items = _get_stock_transfer_items_collection()
    branch_stock = _get_branch_stock_collection()

    try:
        transfer_id = int(transfer_id)
        transfer_item_id = int(transfer_item_id)
    except (TypeError, ValueError):
        return False, "Invalid transfer information."

    transfer = transfers.find_one(
        {"transfer_id": transfer_id},
        {"_id": 0, "branch_id": 1, "status": 1},
    )
    if not transfer:
        return False, "Transfer was not found."

    if transfer.get("status") not in {"Pending", "Partially Received"}:
        return False, "This transfer is no longer pending."

    item = transfer_items.find_one(
        {
            "transfer_id": transfer_id,
            "transfer_item_id": transfer_item_id,
        },
        {"_id": 0},
    )
    if not item:
        return False, "Transfer item was not found."

    if item.get("receive_status", "Pending") != "Pending":
        return False, "This medicine has already been processed."

    branch_id = int(transfer["branch_id"])
    medicine_id = int(item["medicine_id"])
    batch_number = str(item["batch_number"])
    quantity = int(item["quantity"])
    now = datetime.now(timezone.utc)

    branch_filter = {
        "branch_id": branch_id,
        "medicine_id": medicine_id,
        "batch_number": batch_number,
    }

    existing = branch_stock.find_one(branch_filter, {"_id": 0})

    if existing is None:
        branch_stock.insert_one(
            {
                "branch_stock_id": _get_next_branch_stock_id(),
                **branch_filter,
                "expiry_date": item.get("expiry_date"),
                "quantity_available": quantity,
                "purchase_price": _safe_float(item.get("purchase_price")),
                "selling_price": _safe_float(item.get("selling_price")),
                "created_at": now,
                "updated_at": now,
            }
        )
    else:
        branch_stock.update_one(
            {"branch_stock_id": existing["branch_stock_id"]},
            {
                "$inc": {"quantity_available": quantity},
                "$set": {
                    "expiry_date": item.get("expiry_date"),
                    "purchase_price": _safe_float(item.get("purchase_price")),
                    "selling_price": _safe_float(item.get("selling_price")),
                    "updated_at": now,
                },
            },
        )

    result = transfer_items.update_one(
        {
            "transfer_id": transfer_id,
            "transfer_item_id": transfer_item_id,
            "receive_status": "Pending",
        },
        {
            "$set": {
                "receive_status": "Received",
                "received_by": received_by,
                "received_at": now,
                "updated_at": now,
            }
        },
    )

    if result.modified_count != 1:
        # Prevent duplicate receiving if another cashier processed it first.
        branch_stock.update_one(
            branch_filter,
            {"$inc": {"quantity_available": -quantity}},
        )
        return False, "This medicine was already processed."

    remaining = transfer_items.count_documents(
        {
            "transfer_id": transfer_id,
            "receive_status": "Pending",
        }
    )

    new_status = "Completed" if remaining == 0 else "Partially Received"
    transfers.update_one(
        {"transfer_id": transfer_id},
        {"$set": {"status": new_status, "updated_at": now}},
    )

    if remaining == 0:
        return True, "Medicine accepted. All medicines in this transfer are received."

    return True, "Medicine accepted. Other medicines remain pending."


def reject_stock_transfer_item(
    transfer_id: int,
    transfer_item_id: int,
    rejected_by: int | None = None,
) -> tuple[bool, str]:
    """Reject exactly one medicine/batch and return its reserved quantity."""
    transfers = _get_stock_transfers_collection()
    transfer_items = _get_stock_transfer_items_collection()
    warehouse_stock = _get_warehouse_stock_collection()

    try:
        transfer_id = int(transfer_id)
        transfer_item_id = int(transfer_item_id)
    except (TypeError, ValueError):
        return False, "Invalid transfer information."

    transfer = transfers.find_one(
        {"transfer_id": transfer_id},
        {"_id": 0, "status": 1},
    )
    if not transfer:
        return False, "Transfer was not found."

    if transfer.get("status") not in {"Pending", "Partially Received"}:
        return False, "This transfer is no longer pending."

    item = transfer_items.find_one(
        {
            "transfer_id": transfer_id,
            "transfer_item_id": transfer_item_id,
            "receive_status": "Pending",
        },
        {"_id": 0},
    )
    if not item:
        return False, "This medicine was already processed or was not found."

    quantity = int(item["quantity"])
    now = datetime.now(timezone.utc)

    warehouse_result = warehouse_stock.update_one(
        {
            "warehouse_stock_id": item["warehouse_stock_id"],
            "medicine_id": item["medicine_id"],
            "batch_number": item["batch_number"],
        },
        {
            "$inc": {"quantity_available": quantity},
            "$set": {"updated_at": now},
        },
    )

    if warehouse_result.modified_count != 1:
        return False, "Could not return the rejected quantity to warehouse stock."

    item_result = transfer_items.update_one(
        {
            "transfer_id": transfer_id,
            "transfer_item_id": transfer_item_id,
            "receive_status": "Pending",
        },
        {
            "$set": {
                "receive_status": "Rejected",
                "rejected_by": rejected_by,
                "rejected_at": now,
                "updated_at": now,
            }
        },
    )

    if item_result.modified_count != 1:
        warehouse_stock.update_one(
            {
                "warehouse_stock_id": item["warehouse_stock_id"],
                "medicine_id": item["medicine_id"],
                "batch_number": item["batch_number"],
            },
            {"$inc": {"quantity_available": -quantity}},
        )
        return False, "This medicine was already processed."

    remaining = transfer_items.count_documents(
        {
            "transfer_id": transfer_id,
            "receive_status": "Pending",
        }
    )

    new_status = "Rejected" if remaining == 0 else "Partially Received"
    transfers.update_one(
        {"transfer_id": transfer_id},
        {"$set": {"status": new_status, "updated_at": now}},
    )

    if remaining == 0:
        return True, "Medicine rejected. All medicines in this transfer are processed."

    return True, "Medicine rejected. Other medicines remain pending."


# Compatibility wrappers. New UI should use item-level functions above.
def receive_stock_transfer(
    transfer_id: int,
    received_by: int | None = None,
) -> tuple[bool, str]:
    return False, "Please accept a specific transfer medicine."


def reject_stock_transfer(
    transfer_id: int,
    rejected_by: int | None = None,
) -> tuple[bool, str]:
    return False, "Please reject a specific transfer medicine."


# =========================================================
# Manual rollback
# =========================================================

def _rollback_stock_transfer(
    transfer_id: int | None,
    transfer_item_ids: list[int],
    warehouse_changes: list[dict],
    branch_changes: list[dict],
) -> None:
    try:
        transfers = _get_stock_transfers_collection()
        transfer_items = _get_stock_transfer_items_collection()
        warehouse_stock = _get_warehouse_stock_collection()
        branch_stock = _get_branch_stock_collection()

        for change in reversed(branch_changes):
            if change["action"] == "insert":
                branch_stock.delete_one(
                    {"branch_stock_id": change["branch_stock_id"]}
                )
            else:
                update_values = {
                    "quantity_available": change["old_quantity"],
                    "purchase_price": change["old_purchase_price"],
                    "selling_price": change["old_selling_price"],
                    "expiry_date": change["old_expiry_date"],
                }

                if change["old_updated_at"] is not None:
                    update_values["updated_at"] = change["old_updated_at"]

                branch_stock.update_one(
                    {"branch_stock_id": change["branch_stock_id"]},
                    {"$set": update_values},
                )

        for change in reversed(warehouse_changes):
            warehouse_stock.update_one(
                {
                    "warehouse_stock_id": change["warehouse_stock_id"],
                    "medicine_id": change["medicine_id"],
                    "batch_number": change["batch_number"],
                },
                {
                    "$inc": {
                        "quantity_available": change["quantity"]
                    },
                    "$set": {
                        "updated_at": datetime.now(timezone.utc)
                    },
                },
            )

        if transfer_item_ids:
            transfer_items.delete_many(
                {
                    "transfer_item_id": {
                        "$in": transfer_item_ids,
                    }
                }
            )

        if transfer_id is not None:
            transfers.delete_one({"transfer_id": transfer_id})

    except Exception as rollback_error:
        print(f"Stock transfer rollback error: {rollback_error}")


if __name__ == "__main__":
    create_stock_transfer_indexes()
    rows, total = get_warehouse_stock(page=1, page_size=20)
    print(f"Showing {len(rows)} of {total}")
