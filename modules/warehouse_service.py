from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import re

from pymongo import ASCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError

from database.mongo_connection import get_database


# =========================================================
# Collection helpers
# =========================================================

def _get_receipts_collection():
    db = get_database()
    return db["warehouse_receipts"]


def _get_receipt_items_collection():
    db = get_database()
    return db["warehouse_receipt_items"]


def _get_warehouse_stock_collection():
    db = get_database()
    return db["warehouse_stock"]


def _get_suppliers_collection():
    db = get_database()
    return db["suppliers"]


def _get_medicines_collection():
    db = get_database()
    return db["medicines"]


def _get_counters_collection():
    db = get_database()
    return db["counters"]


def _get_restock_requests_collection():
    db = get_database()
    return db["restock_requests"]


def _ensure_restock_request_indexes() -> None:
    requests = _get_restock_requests_collection()
    requests.create_index(
        [("restock_request_id", ASCENDING)],
        unique=True,
        name="unique_restock_request_id",
    )
    requests.create_index(
        [("request_no", ASCENDING)],
        unique=True,
        name="unique_restock_request_no",
    )
    requests.create_index(
        [("status", ASCENDING), ("created_at", ASCENDING)],
        name="restock_request_status",
    )


# =========================================================
# Indexes
# =========================================================

def create_warehouse_indexes() -> None:
    receipts = _get_receipts_collection()
    receipt_items = _get_receipt_items_collection()
    stock = _get_warehouse_stock_collection()
    restock_requests = _get_restock_requests_collection()

    receipts.create_index(
        [("receipt_id", ASCENDING)],
        unique=True,
        name="unique_receipt_id",
    )

    receipts.create_index(
        [("receipt_no", ASCENDING)],
        unique=True,
        name="unique_receipt_no",
    )

    receipts.create_index(
        [
            ("supplier_id", ASCENDING),
            ("supplier_invoice_no", ASCENDING),
        ],
        name="supplier_invoice_lookup",
    )

    receipt_items.create_index(
        [("receipt_item_id", ASCENDING)],
        unique=True,
        name="unique_receipt_item_id",
    )

    receipt_items.create_index(
        [("receipt_id", ASCENDING)],
        name="receipt_item_receipt_id",
    )

    receipt_items.create_index(
        [
            ("receipt_id", ASCENDING),
            ("medicine_id", ASCENDING),
            ("batch_number", ASCENDING),
        ],
        unique=True,
        name="unique_receipt_medicine_batch",
    )

    stock.create_index(
        [("warehouse_stock_id", ASCENDING)],
        unique=True,
        name="unique_warehouse_stock_id",
    )

    stock.create_index(
        [
            ("medicine_id", ASCENDING),
            ("batch_number", ASCENDING),
        ],
        unique=True,
        name="unique_medicine_batch",
    )

    restock_requests.create_index(
        [("restock_request_id", ASCENDING)],
        unique=True,
        name="unique_restock_request_id",
    )
    restock_requests.create_index(
        [("request_no", ASCENDING)],
        unique=True,
        name="unique_restock_request_no",
    )
    restock_requests.create_index(
        [("status", ASCENDING), ("created_at", ASCENDING)],
        name="restock_request_status",
    )


# =========================================================
# Counter helpers
# =========================================================

def _get_next_sequence(counter_name: str) -> int:
    counters = _get_counters_collection()

    result = counters.find_one_and_update(
        {"_id": counter_name},
        {"$inc": {"sequence_value": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )

    return int(result["sequence_value"])


def _get_next_receipt_id() -> int:
    return _get_next_sequence("warehouse_receipt_id")


def _get_next_receipt_item_id() -> int:
    return _get_next_sequence("warehouse_receipt_item_id")


def _get_next_warehouse_stock_id() -> int:
    return _get_next_sequence("warehouse_stock_id")


def _get_next_restock_request_id() -> int:
    return _get_next_sequence("restock_request_id")


# =========================================================
# Utility helpers
# =========================================================

def _clean_text(value) -> str:
    if value is None:
        return ""

    return str(value).strip()


def _to_datetime(value):
    """
    Convert a date, datetime, or ISO date string into a datetime
    suitable for MongoDB.
    """

    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)

        return value

    if isinstance(value, date):
        return datetime(
            value.year,
            value.month,
            value.day,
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


def _to_positive_integer(value, field_name: str) -> tuple[int | None, str]:
    try:
        number = int(value)

    except (TypeError, ValueError):
        return None, f"{field_name} must be a whole number."

    if number <= 0:
        return None, f"{field_name} must be greater than zero."

    return number, ""


def _to_positive_price(value) -> tuple[float | None, str]:
    try:
        price = Decimal(str(value))

    except (InvalidOperation, TypeError, ValueError):
        return None, "Purchase price must be a valid number."

    if price <= 0:
        return None, "Purchase price must be greater than zero."

    return float(price), ""


# =========================================================
# Receipt number
# =========================================================

def generate_next_receipt_number() -> str:
    """Preview the next receipt number without consuming it."""

    try:
        counters = _get_counters_collection()
        counter = counters.find_one(
            {"_id": "warehouse_receipt_number"},
            {"_id": 0, "sequence_value": 1},
        )
        current_value = int(counter.get("sequence_value", 0)) if counter else 0
        return f"WR{current_value + 1:06d}"
    except (PyMongoError, TypeError, ValueError) as error:
        print(f"Receipt number preview error: {error}")
        return ""


def generate_next_batch_number(batch_prefix: str) -> str:
    """Preview the next dataset-style batch number.

    Example: if the latest DH batch for 2026 is DH260089,
    this returns DH260090.
    """

    prefix = re.sub(
        r"[^A-Z0-9]",
        "",
        _clean_text(batch_prefix).upper(),
    )
    year_code = datetime.now().strftime("%y")

    if not prefix:
        return ""

    pattern = re.compile(
        rf"^{re.escape(prefix)}{year_code}(\d{{4}})$"
    )

    try:
        stock = _get_warehouse_stock_collection()
        latest_sequence = 0

        documents = stock.find(
            {
                "batch_number": {
                    "$regex": (
                        rf"^{re.escape(prefix)}"
                        rf"{year_code}\d{{4}}$"
                    ),
                    "$options": "i",
                }
            },
            {"_id": 0, "batch_number": 1},
        )

        for document in documents:
            batch_number = _clean_text(
                document.get("batch_number")
            ).upper()
            match = pattern.fullmatch(batch_number)

            if match:
                latest_sequence = max(
                    latest_sequence,
                    int(match.group(1)),
                )

        return (
            f"{prefix}{year_code}"
            f"{latest_sequence + 1:04d}"
        )

    except (PyMongoError, TypeError, ValueError) as error:
        print(f"Batch number preview error: {error}")
        return f"{prefix}{year_code}0001"


# =========================================================
# Dropdown data
# =========================================================

def get_active_suppliers() -> list[dict]:
    """Load active suppliers for the warehouse dropdown."""

    try:
        suppliers = _get_suppliers_collection()

        documents = suppliers.find(
            {"status": "Active"},
            {
                "_id": 0,
                "supplier_id": 1,
                "supplier_code": 1,
                "supplier_name": 1,
            },
        ).sort("supplier_name", ASCENDING)

        return list(documents)

    except PyMongoError as error:
        print(f"Supplier loading error: {error}")
        return []


def get_active_medicines() -> list[dict]:
    """Load active medicines for the warehouse dropdown."""

    try:
        medicines = _get_medicines_collection()

        documents = medicines.find(
            {"status": "Active"},
            {
                "_id": 0,
                "medicine_id": 1,
                "medicine_code": 1,
                "medicine_name": 1,
                "generic_name": 1,
                "batch_prefix": 1,
                "unit": 1,
            },
        ).sort("medicine_name", ASCENDING)

        return list(documents)

    except PyMongoError as error:
        print(f"Medicine loading error: {error}")
        return []


def validate_new_warehouse_batch(
    medicine_id: int,
    batch_number: str,
) -> tuple[bool, str]:
    """Confirm that a medicine/batch pair is not already in warehouse stock."""

    normalized_batch = _clean_text(batch_number).upper()

    try:
        normalized_medicine_id = int(medicine_id)
    except (TypeError, ValueError):
        return False, "The selected medicine is invalid."

    if not normalized_batch:
        return False, "Batch number is required."

    try:
        existing_batch = _get_warehouse_stock_collection().find_one(
            {
                "medicine_id": normalized_medicine_id,
                "batch_number": normalized_batch,
            },
            {"_id": 0, "batch_number": 1},
        )
    except PyMongoError as error:
        return False, f"Could not validate the batch number: {error}"

    if existing_batch is not None:
        return (
            False,
            (
                f"Batch {normalized_batch} already exists for this medicine. "
                "Please use a different batch number."
            ),
        )

    return True, ""


# =========================================================
# Supplier restock requests
# =========================================================

def get_restock_plan(
    medicine_id: int,
    recommended_quantity: int,
) -> dict:
    """Return usable warehouse stock and the supplier-order shortage."""

    recommended = max(int(recommended_quantity or 0), 0)
    try:
        medicine_id = int(medicine_id)
        now = datetime.now(timezone.utc)
        result = list(
            _get_warehouse_stock_collection().aggregate(
                [
                    {
                        "$match": {
                            "medicine_id": medicine_id,
                            "quantity_available": {"$gt": 0},
                            "expiry_date": {"$gte": now},
                            "stock_status": {
                                "$nin": [
                                    "Quarantined",
                                    "Disposed",
                                    "Returned",
                                ]
                            },
                        }
                    },
                    {
                        "$group": {
                            "_id": None,
                            "total": {"$sum": "$quantity_available"},
                        }
                    },
                ]
            )
        )
        available = int(result[0]["total"]) if result else 0
        return {
            "available_quantity": available,
            "recommended_quantity": recommended,
            "shortage_quantity": max(recommended - available, 0),
        }
    except (TypeError, ValueError, PyMongoError) as error:
        return {
            "available_quantity": 0,
            "recommended_quantity": recommended,
            "shortage_quantity": recommended,
            "error": str(error),
        }


def create_restock_request(data: dict) -> tuple[bool, str]:
    """Create one auditable pending supplier restock request."""

    try:
        medicine_id = int(data.get("medicine_id"))
        branch_id = int(data.get("branch_id"))
        requested_quantity = int(data.get("requested_quantity"))
        supplier_id = data.get("supplier_id")
        supplier_id = int(supplier_id) if supplier_id is not None else None
    except (TypeError, ValueError):
        return False, "Medicine, branch, and request quantity are required."

    reason = _clean_text(data.get("reason"))
    requested_by = _clean_text(data.get("requested_by")) or "Manager"
    if requested_quantity <= 0:
        return False, "Requested quantity must be greater than zero."
    if not reason:
        return False, "Please enter a reason for the restock request."

    try:
        _ensure_restock_request_indexes()
    except PyMongoError as error:
        return False, f"Could not prepare restock requests: {error}"

    requests = _get_restock_requests_collection()
    medicines = _get_medicines_collection()
    suppliers = _get_suppliers_collection()
    db = get_database()

    try:
        medicine = medicines.find_one(
            {"medicine_id": medicine_id, "status": "Active"},
            {
                "_id": 0,
                "medicine_code": 1,
                "medicine_name": 1,
                "unit": 1,
            },
        )
        if medicine is None:
            return False, "Selected medicine was not found or is inactive."

        branch = db["branches"].find_one(
            {"branch_id": branch_id},
            {"_id": 0, "branch_code": 1, "branch_name": 1},
        )
        if branch is None:
            return False, "Selected branch was not found."

        supplier_name = None
        if supplier_id is not None:
            supplier = suppliers.find_one(
                {"supplier_id": supplier_id, "status": "Active"},
                {"_id": 0, "supplier_name": 1},
            )
            if supplier is None:
                return False, "Selected supplier was not found or is inactive."
            supplier_name = supplier.get("supplier_name")

        existing = requests.find_one(
            {
                "medicine_id": medicine_id,
                "branch_id": branch_id,
                "status": "Pending",
            },
            {"_id": 0, "request_no": 1},
        )
        if existing:
            return False, (
                f"Pending request {existing['request_no']} already exists for "
                "this medicine and branch."
            )

        request_id = _get_next_restock_request_id()
        request_no = f"RR{request_id:06d}"
        now = datetime.now(timezone.utc)
        requests.insert_one(
            {
                "restock_request_id": request_id,
                "request_no": request_no,
                "medicine_id": medicine_id,
                "medicine_code": medicine.get("medicine_code", ""),
                "medicine_name": medicine.get("medicine_name", ""),
                "unit": medicine.get("unit", ""),
                "branch_id": branch_id,
                "branch_code": branch.get("branch_code", ""),
                "branch_name": branch.get("branch_name", ""),
                "supplier_id": supplier_id,
                "supplier_name": supplier_name,
                "requested_quantity": requested_quantity,
                "reason": reason,
                "requested_by": requested_by,
                "status": "Pending",
                "created_at": now,
                "updated_at": now,
            }
        )
        return True, (
            f"Restock request {request_no} created for "
            f"{requested_quantity} {medicine.get('unit') or 'unit'}(s).\n\n"
            "The branch stock alert remains until stock is transferred to the branch."
        )
    except DuplicateKeyError:
        return False, (
            "A duplicate restock request number was detected. Please try again."
        )
    except PyMongoError as error:
        return False, f"Could not create restock request: {error}"


def get_restock_requests(status: str = "Pending") -> list[dict]:
    """Return supplier restock requests for the Warehouse screen."""

    try:
        query = {} if status == "All" else {"status": status}
        return list(
            _get_restock_requests_collection()
            .find(query, {"_id": 0})
            .sort("created_at", -1)
        )
    except PyMongoError as error:
        print(f"Restock request loading error: {error}")
        return []


# =========================================================
# Validation
# =========================================================

def _validate_receipt(
    receipt_data: dict,
    receipt_items: list[dict],
) -> tuple[bool, str, dict | None, list[dict] | None]:
    if not isinstance(receipt_data, dict):
        return False, "Invalid receipt information.", None, None

    if not receipt_items:
        return False, "Add at least one medicine to the receipt.", None, None

    receipt_no = _clean_text(receipt_data.get("receipt_no"))

    if not receipt_no:
        return False, "Receipt number is required.", None, None

    supplier_id, message = _to_positive_integer(
        receipt_data.get("supplier_id"),
        "Supplier",
    )

    if message:
        return False, message, None, None

    receipt_date = _to_datetime(receipt_data.get("receipt_date"))

    if receipt_date is None:
        return False, "A valid receipt date is required.", None, None

    cleaned_receipt = {
        "receipt_no": receipt_no.upper(),
        "supplier_id": supplier_id,
        "receipt_date": receipt_date,
        "supplier_invoice_no": (
            _clean_text(receipt_data.get("supplier_invoice_no")) or None
        ),
        "notes": _clean_text(receipt_data.get("notes")) or None,
        "restock_request_id": receipt_data.get("restock_request_id"),
    }

    cleaned_items = []
    seen_items = set()

    for index, item in enumerate(receipt_items, start=1):
        if not isinstance(item, dict):
            return (
                False,
                f"Receipt item {index} is invalid.",
                None,
                None,
            )

        medicine_id, message = _to_positive_integer(
            item.get("medicine_id"),
            f"Medicine ID in item {index}",
        )

        if message:
            return False, message, None, None

        batch_number = _clean_text(item.get("batch_number")).upper()

        if not batch_number:
            return (
                False,
                f"Batch number is required for item {index}.",
                None,
                None,
            )

        expiry_date = _to_datetime(item.get("expiry_date"))

        if expiry_date is None:
            return (
                False,
                f"A valid expiry date is required for item {index}.",
                None,
                None,
            )

        quantity, message = _to_positive_integer(
            item.get("quantity_received"),
            f"Quantity in item {index}",
        )

        if message:
            return False, message, None, None

        purchase_price, message = _to_positive_price(
            item.get("purchase_price")
        )

        if message:
            return (
                False,
                f"{message} Item {index}.",
                None,
                None,
            )

        item_key = (medicine_id, batch_number)

        if item_key in seen_items:
            return (
                False,
                (
                    f"Medicine batch {batch_number} appears more than once "
                    "in this receipt."
                ),
                None,
                None,
            )

        seen_items.add(item_key)

        cleaned_items.append(
            {
                "medicine_id": medicine_id,
                "batch_number": batch_number,
                "expiry_date": expiry_date,
                "quantity_received": quantity,
                "purchase_price": purchase_price,
                "line_total": round(quantity * purchase_price, 2),
            }
        )

    return True, "", cleaned_receipt, cleaned_items


# =========================================================
# Receive stock
# =========================================================

def receive_stock(
    receipt_data: dict,
    receipt_items: list[dict],
) -> tuple[bool, str]:
    """
    Save a warehouse receipt and update warehouse stock.

    The function validates all items before inserting anything.
    It also performs cleanup if a later operation fails.
    """

    valid, message, cleaned_receipt, cleaned_items = _validate_receipt(
        receipt_data,
        receipt_items,
    )

    if not valid:
        return False, message

    receipts = _get_receipts_collection()
    receipt_items_collection = _get_receipt_items_collection()
    stock = _get_warehouse_stock_collection()
    suppliers = _get_suppliers_collection()
    medicines = _get_medicines_collection()
    restock_requests = _get_restock_requests_collection()

    receipt_id = None
    inserted_receipt_item_ids = []
    stock_changes = []

    try:
        supplier = suppliers.find_one(
            {
                "supplier_id": cleaned_receipt["supplier_id"],
                "status": "Active",
            },
            {
                "_id": 0,
                "supplier_id": 1,
            },
        )

        if supplier is None:
            return False, "Selected supplier was not found or is inactive."

        restock_request = None
        restock_request_id = cleaned_receipt.get("restock_request_id")
        if restock_request_id is not None:
            try:
                restock_request_id = int(restock_request_id)
            except (TypeError, ValueError):
                return False, "The selected restock request is invalid."
            restock_request = restock_requests.find_one(
                {
                    "restock_request_id": restock_request_id,
                    "status": "Pending",
                },
                {"_id": 0},
            )
            if restock_request is None:
                return False, "The selected restock request is no longer pending."
            matching_quantity = sum(
                item["quantity_received"]
                for item in cleaned_items
                if item["medicine_id"] == restock_request["medicine_id"]
            )
            if matching_quantity < int(restock_request["requested_quantity"]):
                return False, (
                    f"Request {restock_request['request_no']} requires at least "
                    f"{restock_request['requested_quantity']} unit(s) of "
                    f"{restock_request['medicine_name']}."
                )

        for item in cleaned_items:
            medicine = medicines.find_one(
                {
                    "medicine_id": item["medicine_id"],
                    "status": "Active",
                },
                {
                    "_id": 0,
                    "medicine_id": 1,
                },
            )

            if medicine is None:
                return (
                    False,
                    (
                        f"Medicine ID {item['medicine_id']} was not found "
                        "or is inactive."
                    ),
                )

        supplier_invoice_no = cleaned_receipt["supplier_invoice_no"]

        if supplier_invoice_no:
            duplicate_invoice = receipts.find_one(
                {
                    "supplier_id": cleaned_receipt["supplier_id"],
                    "supplier_invoice_no": supplier_invoice_no,
                    "status": "Completed",
                },
                {
                    "_id": 0,
                    "receipt_id": 1,
                },
            )

            if duplicate_invoice is not None:
                return (
                    False,
                    "This supplier invoice has already been received.",
                )

        duplicate_receipt = receipts.find_one(
            {"receipt_no": cleaned_receipt["receipt_no"]},
            {
                "_id": 0,
                "receipt_id": 1,
            },
        )

        if duplicate_receipt is not None:
            return False, "Receipt number already exists."

        # A batch number identifies one unique medicine batch. Reject an
        # existing pair before writing anything, even if its price matches.
        for item in cleaned_items:
            existing_batch = stock.find_one(
                {
                    "medicine_id": item["medicine_id"],
                    "batch_number": item["batch_number"],
                },
                {
                    "_id": 0,
                    "batch_number": 1,
                },
            )

            if existing_batch is not None:
                return (
                    False,
                    (
                        f"Batch {item['batch_number']} already exists for "
                        "this medicine. Please use a different batch number."
                    ),
                )

        now = datetime.now(timezone.utc)
        receipt_id = _get_next_receipt_id()

        receipt_number_value = _get_next_sequence(
            "warehouse_receipt_number"
        )
        saved_receipt_no = f"WR{receipt_number_value:06d}"

        receipt_total = round(
            sum(item["line_total"] for item in cleaned_items),
            2,
        )

        receipts.insert_one(
            {
                "receipt_id": receipt_id,
                "receipt_no": saved_receipt_no,
                "supplier_id": cleaned_receipt["supplier_id"],
                "receipt_date": cleaned_receipt["receipt_date"],
                "supplier_invoice_no": supplier_invoice_no,
                "notes": cleaned_receipt["notes"],
                "restock_request_id": restock_request_id,
                "total_amount": receipt_total,
                "status": "Completed",
                "created_at": now,
                "updated_at": now,
            }
        )

        for item in cleaned_items:
            receipt_item_id = _get_next_receipt_item_id()

            receipt_items_collection.insert_one(
                {
                    "receipt_item_id": receipt_item_id,
                    "receipt_id": receipt_id,
                    "medicine_id": item["medicine_id"],
                    "batch_number": item["batch_number"],
                    "expiry_date": item["expiry_date"],
                    "quantity_received": item["quantity_received"],
                    "purchase_price": item["purchase_price"],
                    "line_total": item["line_total"],
                    "created_at": now,
                }
            )

            inserted_receipt_item_ids.append(receipt_item_id)

            existing_batch = stock.find_one(
                {
                    "medicine_id": item["medicine_id"],
                    "batch_number": item["batch_number"],
                },
                {
                    "_id": 0,
                    "warehouse_stock_id": 1,
                    "quantity_available": 1,
                },
            )

            if existing_batch is None:
                warehouse_stock_id = _get_next_warehouse_stock_id()

                stock.insert_one(
                    {
                        "warehouse_stock_id": warehouse_stock_id,
                        "medicine_id": item["medicine_id"],
                        "batch_number": item["batch_number"],
                        "expiry_date": item["expiry_date"],
                        "quantity_available": item["quantity_received"],
                        "purchase_price": item["purchase_price"],
                        "created_at": now,
                        "updated_at": now,
                    }
                )

                stock_changes.append(
                    {
                        "action": "insert",
                        "warehouse_stock_id": warehouse_stock_id,
                    }
                )

            else:
                stock.update_one(
                    {
                        "warehouse_stock_id": existing_batch[
                            "warehouse_stock_id"
                        ]
                    },
                    {
                        "$inc": {
                            "quantity_available": item[
                                "quantity_received"
                            ]
                        },
                        "$set": {
                            "expiry_date": item["expiry_date"],
                            "purchase_price": item["purchase_price"],
                            "updated_at": now,
                        },
                    },
                )

                stock_changes.append(
                    {
                        "action": "increment",
                        "warehouse_stock_id": existing_batch[
                            "warehouse_stock_id"
                        ],
                        "quantity": item["quantity_received"],
                    }
                )

        if restock_request is not None:
            update_result = restock_requests.update_one(
                {
                    "restock_request_id": restock_request_id,
                    "status": "Pending",
                },
                {
                    "$set": {
                        "status": "Received",
                        "fulfilled_receipt_id": receipt_id,
                        "fulfilled_receipt_no": saved_receipt_no,
                        "received_at": now,
                        "updated_at": now,
                    }
                },
            )
            if update_result.modified_count != 1:
                raise RuntimeError(
                    "The restock request changed while stock was being received."
                )

        return (
            True,
            (
                "Stock received successfully.\n"
                f"Receipt: {saved_receipt_no}\n"
                f"Items received: {len(cleaned_items)}\n"
                f"Total: {receipt_total:,.2f} MMK"
            ),
        )

    except DuplicateKeyError:
        _rollback_receive_stock(
            receipt_id,
            inserted_receipt_item_ids,
            stock_changes,
        )

        return (
            False,
            (
                "This receipt or medicine batch already exists. "
                "Please use a different receipt or batch number."
            ),
        )

    except PyMongoError as error:
        _rollback_receive_stock(
            receipt_id,
            inserted_receipt_item_ids,
            stock_changes,
        )

        return False, f"Could not receive stock: {error}"

    except Exception as error:
        _rollback_receive_stock(
            receipt_id,
            inserted_receipt_item_ids,
            stock_changes,
        )

        return False, f"Could not receive stock: {error}"


# =========================================================
# Cleanup helper
# =========================================================

def _rollback_receive_stock(
    receipt_id: int | None,
    receipt_item_ids: list[int],
    stock_changes: list[dict],
) -> None:
    """
    Best-effort cleanup if receiving stock fails.

    This is used because a normal standalone MongoDB server may not
    support multi-document transactions without a replica set.
    """

    try:
        receipts = _get_receipts_collection()
        receipt_items = _get_receipt_items_collection()
        stock = _get_warehouse_stock_collection()

        for change in reversed(stock_changes):
            if change["action"] == "insert":
                stock.delete_one(
                    {
                        "warehouse_stock_id": change[
                            "warehouse_stock_id"
                        ]
                    }
                )

            elif change["action"] == "increment":
                stock.update_one(
                    {
                        "warehouse_stock_id": change[
                            "warehouse_stock_id"
                        ]
                    },
                    {
                        "$inc": {
                            "quantity_available": -change["quantity"]
                        },
                        "$set": {
                            "updated_at": datetime.now(timezone.utc),
                        },
                    },
                )

        if receipt_item_ids:
            receipt_items.delete_many(
                {
                    "receipt_item_id": {
                        "$in": receipt_item_ids,
                    }
                }
            )

        if receipt_id is not None:
            receipts.delete_one({"receipt_id": receipt_id})

    except Exception as rollback_error:
        print(f"Warehouse rollback error: {rollback_error}")


# =========================================================
# Test
# =========================================================

if __name__ == "__main__":
    try:
        create_warehouse_indexes()

        print("Warehouse indexes created successfully.")
        print(
            "Next receipt number:",
            generate_next_receipt_number(),
        )

        print("\nActive suppliers:")

        for supplier in get_active_suppliers():
            print(supplier)

        print("\nActive medicines:")

        for medicine in get_active_medicines():
            print(medicine)

    except Exception as error:
        print(f"Warehouse service test error: {error}")
