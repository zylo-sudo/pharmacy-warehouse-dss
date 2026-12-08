import bcrypt
from pymongo.errors import PyMongoError

from database.mongo_connection import get_database


def _get_users_collection():
    db = get_database()
    return db["users"]


def _get_branches_collection():
    db = get_database()
    return db["branches"]


class BranchAccessDeniedError(Exception):
    """Raised when a cashier's assigned branch is inactive or missing."""


def authenticate(
    username: str,
    password: str,
    role: str,
) -> dict | None:
    """
    Authenticate a user and return the user dictionary.
    """

    username = str(username).strip()
    password = str(password)
    role = str(role).strip()

    if not username or not password:
        return None

    if role not in ("Manager", "Cashier"):
        return None

    try:
        users = _get_users_collection()

        user = users.find_one(
            {
                "username": username,
                "role": role,
                "status": "Active",
            },
            {
                "_id": 0,
            },
        )

        if user is None:
            return None

        stored_hash = user.get("password_hash")

        if not stored_hash:
            return None

        if isinstance(stored_hash, str):
            stored_hash = stored_hash.encode("utf-8")

        if not bcrypt.checkpw(
            password.encode("utf-8"),
            stored_hash,
        ):
            return None

        # Cashiers may sign in only when their assigned branch is active.
        # Managers are not restricted by branch status.
        if role == "Cashier":
            branch_id = user.get("branch_id")

            try:
                branch_id = int(branch_id)
            except (TypeError, ValueError):
                raise BranchAccessDeniedError(
                    "Your assigned branch is not available. Please contact the administrator."
                )

            branch = _get_branches_collection().find_one(
                {"branch_id": branch_id},
                {"_id": 0, "status": 1},
            )

            if branch is None or branch.get("status") != "Active":
                raise BranchAccessDeniedError(
                    "Your assigned branch is currently inactive. Please contact the administrator."
                )

        return user

    except BranchAccessDeniedError:
        raise

    except PyMongoError as error:
        print(f"Authentication database error: {error}")
        return None

    except Exception as error:
        print(f"Authentication error: {error}")
        return None
