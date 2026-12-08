import re
from datetime import datetime, timezone

from pymongo import ASCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError

from database.mongo_connection import get_database


# =========================================================
# Collection helpers
# =========================================================

def _get_suppliers_collection():
    db = get_database()
    return db["suppliers"]


def _get_counters_collection():
    db = get_database()
    return db["counters"]


# =========================================================
# Indexes
# =========================================================

def create_supplier_indexes() -> None:
    """
    Create MongoDB indexes required by the supplier module.
    """

    suppliers = _get_suppliers_collection()

    suppliers.create_index(
        [("supplier_id", ASCENDING)],
        unique=True,
        name="unique_supplier_id",
    )

    suppliers.create_index(
        [("supplier_code", ASCENDING)],
        unique=True,
        name="unique_supplier_code",
    )

    suppliers.create_index(
        [("supplier_name", ASCENDING)],
        unique=True,
        name="unique_supplier_name",
    )

    suppliers.create_index(
        [("status", ASCENDING)],
        name="supplier_status",
    )


# =========================================================
# Counter helper
# =========================================================

def _get_next_supplier_id() -> int:
    """
    Generate an integer supplier ID using the shared counters collection.
    """

    counters = _get_counters_collection()

    result = counters.find_one_and_update(
        {"_id": "supplier_id"},
        {"$inc": {"sequence_value": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )

    return int(result["sequence_value"])


# =========================================================
# Utility helpers
# =========================================================

def _clean_text(value) -> str:
    if value is None:
        return ""

    return str(value).strip()


def _normalize_supplier_code(value) -> str:
    code = _clean_text(value).upper()

    return re.sub(r"[^A-Z0-9]", "", code)


def _validate_supplier_data(data: dict) -> tuple[bool, str]:
    """
    Validate supplier data before insert or update.
    """

    required_fields = [
        "supplier_name",
        "contact_person",
        "phone",
        "email",
        "address",
        "status",
    ]

    for field in required_fields:
        if field not in data:
            return False, f"Missing required field: {field}"

    if not _clean_text(data["supplier_name"]):
        return False, "Supplier name is required."

    if not _clean_text(data["contact_person"]):
        return False, "Contact person is required."

    if not _clean_text(data["phone"]):
        return False, "Phone number is required."

    status = _clean_text(data["status"])

    if status not in ("Active", "Inactive"):
        return False, "Status must be Active or Inactive."

    return True, ""


# =========================================================
# Supplier code generation
# =========================================================

def generate_next_supplier_code() -> str:
    """
    Generate the next supplier code.

    Examples:
        SUP001
        SUP002
        SUP003
    """

    try:
        suppliers = _get_suppliers_collection()

        documents = suppliers.find(
            {
                "supplier_code": {
                    "$regex": r"^SUP\d+$",
                    "$options": "i",
                }
            },
            {
                "_id": 0,
                "supplier_code": 1,
            },
        )

        last_number = 0
        pattern = re.compile(r"^SUP(\d+)$", re.IGNORECASE)

        for supplier in documents:
            supplier_code = _clean_text(
                supplier.get("supplier_code")
            ).upper()

            match = pattern.match(supplier_code)

            if match:
                number = int(match.group(1))
                last_number = max(last_number, number)

        return f"SUP{last_number + 1:03d}"

    except PyMongoError as error:
        print(f"Supplier code generation error: {error}")
        return ""


# =========================================================
# Supplier queries
# =========================================================

def get_suppliers(search_text: str = "") -> list[dict]:
    """
    Load all suppliers or search suppliers.

    Search supports:
    - supplier code
    - supplier name
    - contact person
    - phone
    """

    try:
        suppliers = _get_suppliers_collection()

        search_text = _clean_text(search_text)

        query = {}

        if search_text:
            escaped_search = re.escape(search_text)

            query = {
                "$or": [
                    {
                        "supplier_code": {
                            "$regex": escaped_search,
                            "$options": "i",
                        }
                    },
                    {
                        "supplier_name": {
                            "$regex": escaped_search,
                            "$options": "i",
                        }
                    },
                    {
                        "contact_person": {
                            "$regex": escaped_search,
                            "$options": "i",
                        }
                    },
                    {
                        "phone": {
                            "$regex": escaped_search,
                            "$options": "i",
                        }
                    },
                ]
            }

        documents = suppliers.find(
            query,
            {
                "_id": 0,
                "supplier_id": 1,
                "supplier_code": 1,
                "supplier_name": 1,
                "contact_person": 1,
                "phone": 1,
                "email": 1,
                "address": 1,
                "status": 1,
                "created_at": 1,
            },
        ).sort("supplier_name", ASCENDING)

        return list(documents)

    except PyMongoError as error:
        print(f"Supplier loading error: {error}")
        return []


def get_active_suppliers() -> list[dict]:
    """
    Return active suppliers for warehouse dropdowns.
    """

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


def get_supplier_by_id(supplier_id: int) -> dict | None:
    """
    Return one supplier using its integer supplier ID.
    """

    try:
        supplier_id = int(supplier_id)

        suppliers = _get_suppliers_collection()

        return suppliers.find_one(
            {"supplier_id": supplier_id},
            {
                "_id": 0,
                "supplier_id": 1,
                "supplier_code": 1,
                "supplier_name": 1,
                "contact_person": 1,
                "phone": 1,
                "email": 1,
                "address": 1,
                "status": 1,
                "created_at": 1,
                "updated_at": 1,
            },
        )

    except (TypeError, ValueError):
        return None

    except PyMongoError as error:
        print(f"Supplier loading error: {error}")
        return None


# =========================================================
# Add supplier
# =========================================================

def add_supplier(data: dict) -> tuple[bool, str]:
    """
    Add a new supplier to MongoDB.
    """

    is_valid, validation_message = _validate_supplier_data(data)

    if not is_valid:
        return False, validation_message

    try:
        suppliers = _get_suppliers_collection()

        supplier_code = _normalize_supplier_code(
            data.get("supplier_code")
        )

        if not supplier_code:
            supplier_code = generate_next_supplier_code()

        if not supplier_code:
            return False, "Could not generate supplier code."

        supplier_id = _get_next_supplier_id()
        now = datetime.now(timezone.utc)

        suppliers.insert_one(
            {
                "supplier_id": supplier_id,
                "supplier_code": supplier_code,
                "supplier_name": _clean_text(
                    data["supplier_name"]
                ),
                "contact_person": _clean_text(
                    data["contact_person"]
                ),
                "phone": _clean_text(
                    data["phone"]
                ),
                "email": _clean_text(
                    data["email"]
                ),
                "address": _clean_text(
                    data["address"]
                ),
                "status": _clean_text(
                    data["status"]
                ),
                "created_at": now,
                "updated_at": now,
            }
        )

        return True, "Supplier added successfully."

    except DuplicateKeyError as error:
        duplicate_field = ""

        if error.details:
            duplicate_field = str(
                error.details.get("keyPattern", "")
            )

        if "supplier_code" in duplicate_field:
            return False, "Supplier code already exists."

        if "supplier_name" in duplicate_field:
            return False, "Supplier name already exists."

        return (
            False,
            "Supplier code or supplier name already exists.",
        )

    except PyMongoError as error:
        return False, f"Could not add supplier: {error}"


# =========================================================
# Update supplier
# =========================================================

def update_supplier(
    supplier_id: int,
    data: dict,
) -> tuple[bool, str]:
    """
    Update an existing supplier.

    The supplier code is preserved, matching the original
    MySQL behavior.
    """

    is_valid, validation_message = _validate_supplier_data(data)

    if not is_valid:
        return False, validation_message

    try:
        supplier_id = int(supplier_id)

        suppliers = _get_suppliers_collection()

        result = suppliers.update_one(
            {"supplier_id": supplier_id},
            {
                "$set": {
                    "supplier_name": _clean_text(
                        data["supplier_name"]
                    ),
                    "contact_person": _clean_text(
                        data["contact_person"]
                    ),
                    "phone": _clean_text(
                        data["phone"]
                    ),
                    "email": _clean_text(
                        data["email"]
                    ),
                    "address": _clean_text(
                        data["address"]
                    ),
                    "status": _clean_text(
                        data["status"]
                    ),
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )

        if result.matched_count == 0:
            return False, "Supplier was not found."

        if result.modified_count == 0:
            return False, "Supplier was not found or nothing changed."

        return True, "Supplier updated successfully."

    except DuplicateKeyError:
        return False, "Supplier name already exists."

    except (TypeError, ValueError):
        return False, "Invalid supplier ID."

    except PyMongoError as error:
        return False, f"Could not update supplier: {error}"


# =========================================================
# Change supplier status
# =========================================================

def change_supplier_status(
    supplier_id: int,
    status: str,
) -> tuple[bool, str]:
    """
    Change a supplier status to Active or Inactive.
    """

    status = _clean_text(status)

    if status not in ("Active", "Inactive"):
        return False, "Status must be Active or Inactive."

    try:
        supplier_id = int(supplier_id)

        suppliers = _get_suppliers_collection()

        result = suppliers.update_one(
            {"supplier_id": supplier_id},
            {
                "$set": {
                    "status": status,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )

        if result.matched_count == 0:
            return False, "Supplier was not found."

        if result.modified_count == 0:
            return False, f"Supplier is already {status}."

        return True, "Supplier status updated successfully."

    except (TypeError, ValueError):
        return False, "Invalid supplier ID."

    except PyMongoError as error:
        return False, f"Could not update supplier status: {error}"


# =========================================================
# Test
# =========================================================

if __name__ == "__main__":
    try:
        create_supplier_indexes()

        print("Supplier indexes created successfully.")

        print(
            "Next supplier code:",
            generate_next_supplier_code(),
        )

        print("\nSuppliers:")

        for supplier in get_suppliers():
            print(supplier)

    except Exception as error:
        print(f"Supplier service test error: {error}")