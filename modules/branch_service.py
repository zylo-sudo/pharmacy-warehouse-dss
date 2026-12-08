from datetime import datetime, timezone
import re

from pymongo import ASCENDING, DESCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError

from database.mongo_connection import get_database


def _get_branches_collection():
    """Return the MongoDB branches collection."""
    database = get_database()
    return database["branches"]


def _get_counters_collection():
    """Return the collection used for numeric IDs."""
    database = get_database()
    return database["counters"]


def create_branch_indexes() -> None:
    """Create indexes required by the branches collection."""
    branches = _get_branches_collection()

    branches.create_index(
        [("branch_id", ASCENDING)],
        unique=True,
    )

    branches.create_index(
        [("branch_code", ASCENDING)],
        unique=True,
    )


def _get_next_branch_id() -> int:
    """
    Generate the next numeric branch ID.

    A counters document is used so the existing UI can continue
    working with integer branch IDs.
    """
    counters = _get_counters_collection()

    result = counters.find_one_and_update(
        {"_id": "branch_id"},
        {"$inc": {"sequence_value": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )

    return int(result["sequence_value"])


def generate_branch_code() -> str:
    """Generate the next branch code such as BR001 or BR002."""
    try:
        branches = _get_branches_collection()

        last_branch = branches.find_one(
            {"branch_code": {"$regex": r"^BR\d+$"}},
            sort=[("branch_id", DESCENDING)],
        )

        if last_branch is None:
            return "BR001"

        last_code = last_branch.get("branch_code", "BR000")
        last_number = int(last_code[2:])

        return f"BR{last_number + 1:03d}"

    except (PyMongoError, ValueError, TypeError) as error:
        print(f"Branch code generation error: {error}")
        return ""


def add_branch(
    branch_name: str,
    address: str,
    phone: str,
    email: str,
) -> tuple[bool, str]:
    """Add a new branch."""
    branch_name = branch_name.strip()
    address = address.strip()
    phone = phone.strip()
    email = email.strip()

    if not branch_name:
        return False, "Branch name is required."

    try:
        create_branch_indexes()

        branches = _get_branches_collection()

        branch_code = generate_branch_code()

        if not branch_code:
            return False, "Unable to generate branch code."

        now = datetime.now(timezone.utc)

        branch_document = {
            "branch_id": _get_next_branch_id(),
            "branch_code": branch_code,
            "branch_name": branch_name,
            "address": address or None,
            "phone": phone or None,
            "email": email or None,
            "status": "Active",
            "created_at": now,
            "updated_at": now,
        }

        branches.insert_one(branch_document)

        return True, f"Branch {branch_code} added successfully."

    except DuplicateKeyError:
        return False, "Branch code already exists. Please try again."

    except PyMongoError as error:
        return False, f"Branch creation error: {error}"


def get_all_branches(
    search_text: str = "",
) -> list[dict]:
    """Load all branches, optionally filtered by search text."""
    try:
        branches = _get_branches_collection()

        query: dict = {}

        search_text = search_text.strip()

        if search_text:
            safe_search = re.escape(search_text)

            query = {
                "$or": [
                    {
                        "branch_code": {
                            "$regex": safe_search,
                            "$options": "i",
                        }
                    },
                    {
                        "branch_name": {
                            "$regex": safe_search,
                            "$options": "i",
                        }
                    },
                    {
                        "address": {
                            "$regex": safe_search,
                            "$options": "i",
                        }
                    },
                    {
                        "phone": {
                            "$regex": safe_search,
                            "$options": "i",
                        }
                    },
                    {
                        "email": {
                            "$regex": safe_search,
                            "$options": "i",
                        }
                    },
                ]
            }

        cursor = branches.find(
            query,
            {
                "_id": 0,
                "branch_id": 1,
                "branch_code": 1,
                "branch_name": 1,
                "address": 1,
                "phone": 1,
                "email": 1,
                "status": 1,
                "created_at": 1,
                "updated_at": 1,
            },
        ).sort("branch_id", DESCENDING)

        return list(cursor)

    except PyMongoError as error:
        print(f"Branch loading error: {error}")
        return []


def get_active_branches() -> list[dict]:
    """Load active branches for dropdown lists."""
    try:
        branches = _get_branches_collection()

        cursor = branches.find(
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
        print(f"Active branch loading error: {error}")
        return []


def get_branch_by_id(
    branch_id: int,
) -> dict | None:
    """Load one branch by its numeric branch ID."""
    try:
        branches = _get_branches_collection()

        return branches.find_one(
            {"branch_id": int(branch_id)},
            {
                "_id": 0,
                "branch_id": 1,
                "branch_code": 1,
                "branch_name": 1,
                "address": 1,
                "phone": 1,
                "email": 1,
                "status": 1,
                "created_at": 1,
                "updated_at": 1,
            },
        )

    except (PyMongoError, ValueError, TypeError) as error:
        print(f"Branch loading error: {error}")
        return None


def update_branch(
    branch_id: int,
    branch_name: str,
    address: str,
    phone: str,
    email: str,
) -> tuple[bool, str]:
    """Update branch details."""
    branch_name = branch_name.strip()
    address = address.strip()
    phone = phone.strip()
    email = email.strip()

    if not branch_name:
        return False, "Branch name is required."

    try:
        branches = _get_branches_collection()

        result = branches.update_one(
            {"branch_id": int(branch_id)},
            {
                "$set": {
                    "branch_name": branch_name,
                    "address": address or None,
                    "phone": phone or None,
                    "email": email or None,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )

        if result.matched_count == 0:
            return False, "Branch not found."

        if result.modified_count == 0:
            return False, "No changes were made."

        return True, "Branch updated successfully."

    except (PyMongoError, ValueError, TypeError) as error:
        return False, f"Branch update error: {error}"


def change_branch_status(
    branch_id: int,
    status: str,
) -> tuple[bool, str]:
    """Change branch status to Active or Inactive."""
    if status not in ("Active", "Inactive"):
        return False, "Invalid branch status."

    try:
        branches = _get_branches_collection()

        result = branches.update_one(
            {"branch_id": int(branch_id)},
            {
                "$set": {
                    "status": status,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )

        if result.matched_count == 0:
            return False, "Branch not found."

        if result.modified_count == 0:
            return False, f"Branch status is already {status}."

        return True, f"Branch status changed to {status}."

    except (PyMongoError, ValueError, TypeError) as error:
        return False, f"Branch status update error: {error}"


if __name__ == "__main__":
    try:
        create_branch_indexes()

        print("MongoDB connection successful.")
        print("Next branch code:", generate_branch_code())

        branches = get_all_branches()

        if not branches:
            print("No branches found.")
        else:
            for branch in branches:
                print(branch)

    except Exception as error:
        print(f"Branch service test error: {error}")