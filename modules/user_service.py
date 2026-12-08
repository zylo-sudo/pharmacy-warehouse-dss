import bcrypt
import re
from datetime import datetime, timezone

from pymongo import ASCENDING, ReturnDocument
from pymongo.errors import DuplicateKeyError, PyMongoError

from database.mongo_connection import get_database

def _get_users_collection():
    db = get_database()
    return db["users"]


def _get_branches_collection():
    db = get_database()
    return db["branches"]


def _get_counters_collection():
    db = get_database()
    return db["counters"]
def _get_next_user_id() -> int:
    """Generate the next numeric user ID."""

    counters = _get_counters_collection()

    result = counters.find_one_and_update(
        {"_id": "user_id"},
        {"$inc": {"sequence_value": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )

    return int(result["sequence_value"])
def create_user_indexes():
    users = _get_users_collection()

    users.create_index(
        [("user_id", ASCENDING)],
        unique=True,
    )

    users.create_index(
        [("username", ASCENDING)],
        unique=True,
    )
def create_user_indexes():
    users = _get_users_collection()

    users.create_index(
        [("user_id", ASCENDING)],
        unique=True,
    )

    users.create_index(
        [("username", ASCENDING)],
        unique=True,
    )
def username_exists(
    username: str,
    exclude_user_id: int | None = None,
) -> bool:

    users = _get_users_collection()

    query = {
        "username": username
    }

    if exclude_user_id is not None:
        query["user_id"] = {
            "$ne": exclude_user_id
        }

    return users.count_documents(query)  
def add_user( data: dict,) -> tuple[bool, str]:
    """Create a manager or cashier account in MongoDB."""

    full_name = str(
        data.get("full_name", "")
    ).strip()

    username = str(
        data.get("username", "")
    ).strip()

    password = str(
        data.get("password", "")
    )

    role = str(
        data.get("role", "")
    ).strip()

    status = str(
        data.get("status", "")
    ).strip()

    branch_id = data.get("branch_id")

    # -------------------------
    # Input validation
    # -------------------------

    if not full_name:
        return False, "Full name is required."

    if not username:
        return False, "Username is required."

    if not password:
        return False, "Password is required."

    if len(password) < 6:
        return (
            False,
            "Password must contain at least 6 characters.",
        )

    if role not in ("Manager", "Cashier"):
        return False, "Please select a valid role."

    if status not in ("Active", "Inactive"):
        return False, "Please select a valid status."

    if role == "Cashier" and not branch_id:
        return (
            False,
            "Please select a branch for the cashier.",
        )

    # Managers are responsible for all branches.
    if role == "Manager":
        branch_id = None

    # Make branch_id an integer when a cashier is selected.
    if branch_id is not None:
        try:
            branch_id = int(branch_id)
        except (ValueError, TypeError):
            return False, "Invalid branch selection."

    try:
        users = _get_users_collection()
        branches = _get_branches_collection()

        create_user_indexes()

        # Check whether username already exists.
        if username_exists(username):
            return False, "Username already exists."

        # Confirm that the selected cashier branch exists
        # and is currently active.
        if role == "Cashier":
            branch = branches.find_one(
                {
                    "branch_id": branch_id,
                    "status": "Active",
                }
            )

            if branch is None:
                return (
                    False,
                    "Selected branch was not found or is inactive.",
                )

        # Hash the password before saving.
        password_hash = bcrypt.hashpw(
            password.encode("utf-8"),
            bcrypt.gensalt(),
        ).decode("utf-8")

        now = datetime.now(timezone.utc)

        user_document = {
            "user_id": _get_next_user_id(),
            "branch_id": branch_id,
            "full_name": full_name,
            "username": username,
            "password_hash": password_hash,
            "role": role,
            "status": status,
            "created_at": now,
            "updated_at": now,
        }

        users.insert_one(user_document)

        return True, "User added successfully."

    except DuplicateKeyError:
        return False, "Username already exists."

    except PyMongoError as error:
        return False, f"Could not add user: {error}"

    except Exception as error:
        return False, f"Unexpected user creation error: {error}"
def get_users(search_text: str = "") -> list[dict]:
    """Load users with branch information from MongoDB."""

    try:
        users = _get_users_collection()
        branches = _get_branches_collection()

        # Build a lookup table for branches
        branch_lookup = {}

        for branch in branches.find({}, {
            "_id": 0,
            "branch_id": 1,
            "branch_code": 1,
            "branch_name": 1
        }):
            branch_lookup[branch["branch_id"]] = branch

        query = {}

        if search_text.strip():
            query = {
                "$or": [
                    {"full_name": {"$regex": search_text, "$options": "i"}},
                    {"username": {"$regex": search_text, "$options": "i"}},
                    {"role": {"$regex": search_text, "$options": "i"}},
                    {"status": {"$regex": search_text, "$options": "i"}},
                ]
            }

        result = []

        cursor = users.find(query).sort("user_id", -1)

        for user in cursor:

            branch = branch_lookup.get(user.get("branch_id"))

            result.append({
                "user_id": user["user_id"],
                "full_name": user["full_name"],
                "username": user["username"],
                "role": user["role"],
                "branch_id": user.get("branch_id"),
                "branch_code": branch["branch_code"] if branch else "",
                "branch_name": branch["branch_name"] if branch else "",
                "status": user["status"],
                "created_at": user["created_at"],
            })

        return result

    except Exception as error:
        print("User loading error:", error)
        return []
def get_active_branches() -> list[dict]:
    """Load active branches for the branch combo box."""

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
        ).sort("branch_name", 1)

        return list(cursor)

    except PyMongoError as error:
        print(f"Branch loading error: {error}")
        return []
    
def get_user_by_id(
    user_id: int,
) -> dict | None:
    """Load one user by ID."""

    try:
        users = _get_users_collection()

        return users.find_one(
            {"user_id": int(user_id)},
            {
                "_id": 0,
                "user_id": 1,
                "branch_id": 1,
                "full_name": 1,
                "username": 1,
                "role": 1,
                "status": 1,
                "created_at": 1,
                "updated_at": 1,
            },
        )

    except (PyMongoError, ValueError, TypeError) as error:
        print(f"User loading error: {error}")
        return None
def update_user(
    user_id: int,
    data: dict,
) -> tuple[bool, str]:
    """Update an existing MongoDB user."""

    if not user_id:
        return False, "Please select a user to update."

    full_name = str(
        data.get("full_name", "")
    ).strip()

    username = str(
        data.get("username", "")
    ).strip()

    password = str(
        data.get("password", "")
    )

    role = str(
        data.get("role", "")
    ).strip()

    status = str(
        data.get("status", "")
    ).strip()

    branch_id = data.get("branch_id")

    if not full_name:
        return False, "Full name is required."

    if not username:
        return False, "Username is required."

    if password and len(password) < 6:
        return (
            False,
            "Password must contain at least 6 characters.",
        )

    if role not in ("Manager", "Cashier"):
        return False, "Please select a valid role."

    if status not in ("Active", "Inactive"):
        return False, "Please select a valid status."

    if role == "Cashier" and not branch_id:
        return (
            False,
            "Please select a branch for the cashier.",
        )

    if role == "Manager":
        branch_id = None

    if branch_id is not None:
        try:
            branch_id = int(branch_id)
        except (ValueError, TypeError):
            return False, "Invalid branch selection."

    try:
        user_id = int(user_id)

        users = _get_users_collection()
        branches = _get_branches_collection()

        existing_user = users.find_one(
            {"user_id": user_id}
        )

        if existing_user is None:
            return False, "User was not found."

        if username_exists(
            username,
            exclude_user_id=user_id,
        ):
            return False, "Username already exists."

        if role == "Cashier":
            branch = branches.find_one(
                {
                    "branch_id": branch_id,
                    "status": "Active",
                }
            )

            if branch is None:
                return (
                    False,
                    "Selected branch was not found or is inactive.",
                )

        update_fields = {
            "branch_id": branch_id,
            "full_name": full_name,
            "username": username,
            "role": role,
            "status": status,
            "updated_at": datetime.now(timezone.utc),
        }

        if password:
            update_fields["password_hash"] = (
                bcrypt.hashpw(
                    password.encode("utf-8"),
                    bcrypt.gensalt(),
                ).decode("utf-8")
            )

        result = users.update_one(
            {"user_id": user_id},
            {"$set": update_fields},
        )

        if result.matched_count == 0:
            return False, "User was not found."

        if result.modified_count == 0:
            return False, "No information changed."

        return True, "User updated successfully."

    except DuplicateKeyError:
        return False, "Username already exists."

    except (PyMongoError, ValueError, TypeError) as error:
        return False, f"Could not update user: {error}"
def change_user_status(
    user_id: int,
    status: str,
    current_user_id: int | None = None,
) -> tuple[bool, str]:
    """Change a user's Active or Inactive status."""

    if not user_id:
        return False, "Please select a user."

    if status not in ("Active", "Inactive"):
        return False, "Invalid user status."

    try:
        user_id = int(user_id)

        if (
            current_user_id is not None
            and user_id == int(current_user_id)
            and status == "Inactive"
        ):
            return (
                False,
                "You cannot deactivate your own logged-in account.",
            )

        users = _get_users_collection()

        existing_user = users.find_one(
            {"user_id": user_id}
        )

        if existing_user is None:
            return False, "User was not found."

        if existing_user.get("status") == status:
            return (
                False,
                f"User status is already {status}.",
            )

        result = users.update_one(
            {"user_id": user_id},
            {
                "$set": {
                    "status": status,
                    "updated_at": datetime.now(timezone.utc),
                }
            },
        )

        if result.modified_count == 0:
            return False, "User status did not change."

        return True, f"User status changed to {status}."

    except (PyMongoError, ValueError, TypeError) as error:
        return (
            False,
            f"Could not change user status: {error}",
        )
def delete_user(
    user_id: int,
    current_user_id: int | None = None,
) -> tuple[bool, str]:
    """Delete a user account from MongoDB."""

    if not user_id:
        return False, "Please select a user to delete."

    try:
        user_id = int(user_id)

        if (
            current_user_id is not None
            and user_id == int(current_user_id)
        ):
            return (
                False,
                "You cannot delete your own logged-in account.",
            )

        users = _get_users_collection()

        result = users.delete_one(
            {"user_id": user_id}
        )

        if result.deleted_count == 0:
            return False, "User was not found."

        return True, "User deleted successfully."

    except (PyMongoError, ValueError, TypeError) as error:
        return False, f"Could not delete user: {error}"
