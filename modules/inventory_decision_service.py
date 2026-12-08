from __future__ import annotations

from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
from math import ceil
from typing import Any

from pymongo import ReturnDocument
from pymongo.errors import PyMongoError

from database.mongo_connection import get_database


ANALYSIS_DAYS = 90
TARGET_COVER_DAYS = 30
NEAR_EXPIRY_DAYS = 90
EXPIRY_ACTIONS = {
    "Quarantine": "quantity_quarantined",
    "Dispose": "quantity_disposed",
    "Return to Supplier": "quantity_returned",
}


def _number(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _integer(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _date(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def get_active_branches() -> list[dict]:
    try:
        return list(
            get_database()["branches"].find(
                {"status": "Active"},
                {"_id": 0, "branch_id": 1, "branch_code": 1, "branch_name": 1},
            ).sort("branch_name", 1)
        )
    except PyMongoError:
        return []


def take_expiry_action(
    alert: dict,
    action: str,
    quantity: int,
    reason: str,
    manager_name: str = "Manager",
) -> tuple[bool, str]:
    """Remove confirmed expired stock from sale and retain a full audit trail.

    The stock document is never deleted.  The selected quantity is moved out
    of ``quantity_available`` and accumulated in an action-specific field.
    """

    action_field = EXPIRY_ACTIONS.get(str(action).strip())
    quantity = _integer(quantity)
    reason = str(reason).strip()
    manager_name = str(manager_name).strip() or "Manager"

    if action_field is None:
        return False, "Please choose a valid expiry action."
    if str(alert.get("status")) != "Expired":
        return False, "Only expired batches can be quarantined, disposed, or returned."
    if quantity <= 0:
        return False, "Quantity must be greater than zero."
    if not reason:
        return False, "Please enter a reason for this action."

    source = str(alert.get("source", "")).lower()
    medicine_id = _integer(alert.get("medicine_id"))
    batch_number = str(alert.get("batch_number", "")).strip()
    if source not in {"warehouse", "branch"} or not medicine_id or not batch_number:
        return False, "The selected batch information is incomplete."

    collection_name = "warehouse_stock" if source == "warehouse" else "branch_stock"
    stock_filter: dict[str, Any] = {
        "medicine_id": medicine_id,
        "batch_number": batch_number,
        "quantity_available": {"$gte": quantity},
        "status": {"$nin": ["Inactive", "Quarantined", "Disposed", "Returned"]},
    }
    if source == "branch":
        branch_id = _integer(alert.get("branch_id"))
        if not branch_id:
            return False, "The selected branch information is incomplete."
        stock_filter["branch_id"] = branch_id
    else:
        branch_id = None

    database = get_database()
    changed_at = datetime.now(timezone.utc)
    stock = None
    try:
        stock = database[collection_name].find_one_and_update(
            stock_filter,
            {
                "$inc": {
                    "quantity_available": -quantity,
                    action_field: quantity,
                },
                "$set": {
                    "last_expiry_action": action,
                    "last_expiry_action_at": changed_at,
                    "last_expiry_action_by": manager_name,
                    "updated_at": changed_at,
                },
            },
            return_document=ReturnDocument.AFTER,
        )
        if stock is None:
            return (
                False,
                "This batch no longer has enough available quantity. Refresh and try again.",
            )

        if _integer(stock.get("quantity_available")) == 0:
            database[collection_name].update_one(
                {"_id": stock["_id"]},
                {"$set": {"status": "Inactive", "updated_at": changed_at}},
            )

        database["inventory_expiry_actions"].insert_one(
            {
                "source": source,
                "location": alert.get("location", ""),
                "branch_id": branch_id,
                "medicine_id": medicine_id,
                "medicine_code": alert.get("medicine_code", ""),
                "medicine_name": alert.get("medicine_name", ""),
                "batch_number": batch_number,
                "expiry_date": _date(alert.get("expiry_date")),
                "action": action,
                "quantity": quantity,
                "reason": reason,
                "performed_by": manager_name,
                "performed_at": changed_at,
            }
        )
        return True, f"{quantity} unit(s) marked as {action.lower()}."
    except PyMongoError as error:
        # If audit insertion failed after the stock update, restore availability
        # so a stock change can never exist without its audit record.
        if stock is not None:
            try:
                database[collection_name].update_one(
                    {"_id": stock["_id"]},
                    {
                        "$inc": {
                            "quantity_available": quantity,
                            action_field: -quantity,
                        },
                        "$set": {"status": "Active", "updated_at": changed_at},
                    },
                )
            except PyMongoError:
                pass
        return False, f"Could not complete the expiry action: {error}"


def _medicine_map(database) -> dict[int, dict]:
    return {
        _integer(row.get("medicine_id")): row
        for row in database["medicines"].find(
            {},
            {
                "_id": 0,
                "medicine_id": 1,
                "medicine_code": 1,
                "medicine_name": 1,
                "generic_name": 1,
                "unit": 1,
                "branch_min_stock": 1,
                "warehouse_min_stock": 1,
            },
        )
    }


def _branch_map(database) -> dict[int, dict]:
    return {
        _integer(row.get("branch_id")): row
        for row in database["branches"].find(
            {},
            {"_id": 0, "branch_id": 1, "branch_code": 1, "branch_name": 1},
        )
    }


def _branch_minimum_map(database) -> dict[tuple[int, int], int]:
    """Return the configured minimum for each branch and medicine."""

    minimums: dict[tuple[int, int], int] = {}
    for row in database["branch_medicine_settings"].find(
        {},
        {
            "_id": 0,
            "branch_id": 1,
            "medicine_id": 1,
            "minimum_stock": 1,
        },
    ):
        branch_id = _integer(row.get("branch_id"))
        medicine_id = _integer(row.get("medicine_id"))
        if branch_id and medicine_id:
            minimums[(branch_id, medicine_id)] = max(
                _integer(row.get("minimum_stock")),
                0,
            )
    return minimums


def _pending_transfer_keys(
    database, branch_id: int | None = None
) -> set[tuple[int, int]]:
    """Return (branch_id, medicine_id) pairs with stock still awaiting receipt.

    A pending transfer is not branch inventory yet.  It must therefore not make
    Inventory DSS create an artificial zero-stock/low-stock/restock decision
    for a medicine that is already on its way to the branch.
    """
    transfer_query: dict[str, Any] = {
        "status": {"$in": ["Pending", "Partially Received"]},
    }
    if branch_id not in (None, 0, "0", ""):
        transfer_query["branch_id"] = _integer(branch_id)

    transfer_rows = list(
        database["stock_transfers"].find(
            transfer_query,
            {"_id": 0, "transfer_id": 1, "branch_id": 1},
        )
    )
    if not transfer_rows:
        return set()

    transfer_branch_map = {
        _integer(row.get("transfer_id")): _integer(row.get("branch_id"))
        for row in transfer_rows
        if _integer(row.get("transfer_id")) and _integer(row.get("branch_id"))
    }
    if not transfer_branch_map:
        return set()

    pending_keys: set[tuple[int, int]] = set()
    item_query = {
        "transfer_id": {"$in": list(transfer_branch_map)},
        "$or": [
            {"receive_status": {"$exists": False}},
            {"receive_status": "Pending"},
        ],
    }
    for item in database["stock_transfer_items"].find(
        item_query,
        {"_id": 0, "transfer_id": 1, "medicine_id": 1},
    ):
        tid = _integer(item.get("transfer_id"))
        mid = _integer(item.get("medicine_id"))
        bid = transfer_branch_map.get(tid, 0)
        if bid and mid:
            pending_keys.add((bid, mid))

    return pending_keys


def _sales_demand(database, start: datetime) -> dict[tuple[int, int], int]:
    demand: dict[tuple[int, int], int] = defaultdict(int)
    query = {"status": "Completed", "sale_date": {"$gte": start}}
    for sale in database["sales_records"].find(
        query,
        {"_id": 0, "branch_id": 1, "items": 1, "medicine_id": 1, "quantity": 1},
    ):
        branch_id = _integer(sale.get("branch_id"))
        items = sale.get("items")
        if not isinstance(items, list) or not items:
            items = [sale]
        for item in items:
            medicine_id = _integer(item.get("medicine_id"))
            if branch_id and medicine_id:
                demand[(branch_id, medicine_id)] += max(
                    _integer(item.get("quantity")), 0
                )
    return demand


def _warehouse_batches(database, now: datetime) -> dict[int, list[dict]]:
    batches: dict[int, list[dict]] = defaultdict(list)
    for row in database["warehouse_stock"].find(
        {"quantity_available": {"$gt": 0}},
        {
            "_id": 0,
            "warehouse_stock_id": 1,
            "medicine_id": 1,
            "batch_number": 1,
            "expiry_date": 1,
            "quantity_available": 1,
        },
    ):
        expiry = _date(row.get("expiry_date"))
        if expiry is not None and expiry < now:
            continue
        row["expiry_value"] = expiry
        batches[_integer(row.get("medicine_id"))].append(row)

    far_future = datetime.max.replace(tzinfo=timezone.utc)
    for medicine_batches in batches.values():
        medicine_batches.sort(
            key=lambda row: (
                row.get("expiry_value") or far_future,
                str(row.get("batch_number", "")),
            )
        )
    return batches


def get_inventory_decisions(
    branch_id: int | None = None,
    search_text: str = "",
) -> dict[str, Any]:
    """Return clear, action-oriented rows for three decision-support tabs."""

    empty = {
        "summary": {
            "low_stock": 0,
            "out_of_stock": 0,
            "near_expiry": 0,
            "expired": 0,
            "restock_needed": 0,
        },
        "alerts": [],
        "expiry": [],
        "restock": [],
        "generated_at": datetime.now().astimezone(),
        "analysis_days": ANALYSIS_DAYS,
    }

    try:
        database = get_database()
        now = datetime.now(timezone.utc)
        today_start = datetime.combine(
            now.date(),
            time.min,
            tzinfo=timezone.utc,
        )
        start = now - timedelta(days=ANALYSIS_DAYS)
        near_limit = today_start + timedelta(days=NEAR_EXPIRY_DAYS)
        medicines = _medicine_map(database)
        branches = _branch_map(database)
        # Ignore obsolete settings left behind after a medicine or branch
        # dataset is replaced.  Without this validation, a stale setting such
        # as medicine_id 470 is added as an artificial out-of-stock row and is
        # displayed as the fallback label "Medicine 470".
        configured_minimums = {
            key: minimum
            for key, minimum in _branch_minimum_map(database).items()
            if key[0] in branches and key[1] in medicines
        }
        demand = _sales_demand(database, start)
        pending_transfer_keys = _pending_transfer_keys(database, branch_id)

        stock_query: dict[str, Any] = {"status": {"$ne": "Inactive"}}
        if branch_id not in (None, 0, "0", ""):
            stock_query["branch_id"] = _integer(branch_id)

        grouped: dict[tuple[int, int], dict] = {}
        for stock in database["branch_stock"].find(stock_query):
            bid = _integer(stock.get("branch_id"))
            mid = _integer(stock.get("medicine_id"))
            # Do not create decision rows from orphan inventory documents.
            if bid not in branches or mid not in medicines:
                continue
            key = (bid, mid)
            record = grouped.setdefault(
                key,
                {
                    "quantity": 0,
                    "batches": [],
                    "near_expiry": 0,
                    "expired": 0,
                    "legacy_minimum": None,
                    "legacy_minimum_updated_at": None,
                },
            )
            quantity = max(_integer(stock.get("quantity_available")), 0)
            expiry = _date(stock.get("expiry_date"))
            record["batches"].append(stock)

            # Old imported branch_stock documents may contain minimum_stock.
            # Keep the value from the most recently updated batch only as a
            # fallback when no branch_medicine_settings document exists.
            if stock.get("minimum_stock") is not None:
                updated_at = _date(stock.get("updated_at"))
                previous_updated_at = record["legacy_minimum_updated_at"]
                if (
                    record["legacy_minimum"] is None
                    or previous_updated_at is None
                    or (updated_at is not None and updated_at >= previous_updated_at)
                ):
                    record["legacy_minimum"] = max(
                        _integer(stock.get("minimum_stock")),
                        0,
                    )
                    record["legacy_minimum_updated_at"] = updated_at

            # Restock decisions intentionally use the current stored quantity,
            # regardless of expiry. Expiry risk is explained separately in the
            # Expiry Alerts tab and never triggers a restock recommendation.
            record["quantity"] += quantity
            if expiry and expiry < today_start and quantity:
                record["expired"] += quantity
                continue

            if expiry and expiry <= near_limit and quantity:
                record["near_expiry"] += quantity

        # A saved minimum may exist before a branch has received any batch.
        # Include it so the medicine is correctly reported as out of stock,
        # except when stock is already on the way in a pending transfer.
        for key in configured_minimums:
            configured_branch_id, _ = key
            if branch_id not in (None, 0, "0", "") and configured_branch_id != _integer(
                branch_id
            ):
                continue
            # Do not create a fake zero-quantity DSS row while this medicine
            # is waiting for the receiving branch to accept a transfer.
            if key in pending_transfer_keys:
                continue
            grouped.setdefault(
                key,
                {
                    "quantity": 0,
                    "batches": [],
                    "near_expiry": 0,
                    "expired": 0,
                    "legacy_minimum": None,
                    "legacy_minimum_updated_at": None,
                },
            )

        search = search_text.strip().lower()
        alerts: list[dict] = []
        expiry_alerts: list[dict] = []
        restock: list[dict] = []

        # Warehouse Inventory classifies expiry per warehouse batch. Include
        # those same batches here so both screens always report the same risks.
        # A selected branch filters branch decisions, but warehouse expiry
        # remains warehouse-wide because it is not owned by any branch.
        for warehouse_stock in database["warehouse_stock"].find(
            {
                "quantity_available": {"$gt": 0},
                "status": {
                    "$nin": ["Inactive", "Quarantined", "Disposed", "Returned"]
                },
            },
            {
                "_id": 0,
                "medicine_id": 1,
                "batch_number": 1,
                "expiry_date": 1,
                "quantity_available": 1,
            },
        ):
            expiry = _date(warehouse_stock.get("expiry_date"))
            if expiry is None or expiry > near_limit:
                continue

            mid = _integer(warehouse_stock.get("medicine_id"))
            # An orphan warehouse batch cannot be presented as a valid
            # medicine decision.
            if mid not in medicines:
                continue
            medicine = medicines.get(mid, {})
            haystack = " ".join(
                str(value)
                for value in (
                    medicine.get("medicine_code", ""),
                    medicine.get("medicine_name", ""),
                    medicine.get("generic_name", ""),
                    warehouse_stock.get("batch_number", ""),
                    "Central Warehouse",
                )
            ).lower()
            if search and search not in haystack:
                continue

            is_expired = expiry < today_start
            expiry_alerts.append(
                {
                    "location": "Central Warehouse",
                    "medicine_id": mid,
                    "medicine_code": medicine.get("medicine_code", ""),
                    "medicine_name": medicine.get(
                        "medicine_name", f"Medicine {mid}"
                    ),
                    "unit": medicine.get("unit", ""),
                    "affected_quantity": max(
                        _integer(warehouse_stock.get("quantity_available")), 0
                    ),
                    "batch_number": warehouse_stock.get("batch_number", ""),
                    "expiry_date": expiry,
                    "status": "Expired" if is_expired else "Near Expiry",
                    "recommended_action": (
                        "Quarantine and arrange safe disposal/return"
                        if is_expired
                        else "Transfer or issue this batch first (FEFO)"
                    ),
                    "source": "warehouse",
                }
            )

        for (bid, mid), stock in grouped.items():
            medicine = medicines.get(mid, {})
            branch = branches.get(bid, {})
            haystack = " ".join(
                str(value)
                for value in (
                    medicine.get("medicine_code", ""),
                    medicine.get("medicine_name", ""),
                    medicine.get("generic_name", ""),
                    branch.get("branch_code", ""),
                    branch.get("branch_name", ""),
                )
            ).lower()
            if search and search not in haystack:
                continue

            quantity = stock["quantity"]
            has_pending_transfer = (bid, mid) in pending_transfer_keys
            if (bid, mid) in configured_minimums:
                minimum = configured_minimums[(bid, mid)]
            elif stock["legacy_minimum"] is not None:
                minimum = stock["legacy_minimum"]
            else:
                # Compatibility fallback for older medicine datasets.
                minimum = max(
                    _integer(
                        medicine.get(
                            "branch_min_stock",
                            medicine.get("minimum_stock", 0),
                        )
                    ),
                    0,
                )
            sold = demand.get((bid, mid), 0)
            daily = sold / ANALYSIS_DAYS
            days_left = quantity / daily if daily > 0 else None

            base = {
                "branch_id": bid,
                "branch": branch.get("branch_name", f"Branch {bid}"),
                "branch_code": branch.get("branch_code", ""),
                "medicine_id": mid,
                "medicine_code": medicine.get("medicine_code", ""),
                "medicine_name": medicine.get("medicine_name", f"Medicine {mid}"),
                "unit": medicine.get("unit", ""),
                "quantity": quantity,
                "minimum_stock": minimum,
                "sold_90_days": sold,
                "average_daily_sales": daily,
                "days_remaining": days_left,
            }

            # Expiry is a batch-level risk and is intentionally kept separate
            # from medicine-level stock and restock decisions.
            for batch in stock["batches"]:
                batch_quantity = max(
                    _integer(batch.get("quantity_available")), 0
                )
                batch_expiry = _date(batch.get("expiry_date"))
                if (
                    batch_quantity <= 0
                    or batch_expiry is None
                    or batch_expiry > near_limit
                ):
                    continue
                expiry_alerts.append(
                    {
                        "location": base["branch"],
                        "branch_id": bid,
                        "medicine_id": mid,
                        "medicine_code": base["medicine_code"],
                        "medicine_name": base["medicine_name"],
                        "unit": base["unit"],
                        "batch_number": batch.get("batch_number", ""),
                        "expiry_date": batch_expiry,
                        "affected_quantity": batch_quantity,
                        "status": (
                            "Expired"
                            if batch_expiry < today_start
                            else "Near Expiry"
                        ),
                        "recommended_action": (
                            "Quarantine and arrange safe disposal/return"
                            if batch_expiry < today_start
                            else "Sell or transfer this batch first (FEFO)"
                        ),
                        "source": "branch",
                    }
                )

            # A pending transfer means the branch is waiting to receive this
            # medicine. It is intentionally not branch inventory until the
            # cashier accepts it, so suppress only stock/restock decisions here.
            # Existing expiry alerts remain valid and are handled separately.
            if has_pending_transfer:
                continue

            if quantity == 0:
                alerts.append(
                    {
                        **base,
                        "alert": "Out of Stock",
                        "affected_quantity": minimum,
                    }
                )
            elif quantity <= minimum:
                alerts.append(
                    {
                        **base,
                        "alert": "Low Stock",
                        "affected_quantity": max(minimum - quantity, 0),
                    }
                )

            near_minimum_limit = ceil(minimum * 1.20)
            if minimum > 0 and quantity <= near_minimum_limit:
                if quantity == 0:
                    status = "Out of Stock"
                    recommended = minimum
                    reason = "Current quantity is zero"
                    action = f"Restock {recommended} units now"
                elif quantity <= minimum:
                    status = "Low Stock"
                    recommended = minimum - quantity
                    reason = "Current quantity is at or below minimum stock"
                    action = f"Restock {recommended} units now"
                else:
                    status = "Near Minimum"
                    recommended = 0
                    reason = (
                        f"Current quantity is within 20% above the minimum "
                        f"level ({near_minimum_limit})"
                    )
                    action = "Prepare to restock and monitor sales"

                restock.append(
                    {
                        **base,
                        "status": status,
                        "current_quantity": quantity,
                        "recommended_quantity": recommended,
                        "reason": reason,
                        "recommended_action": action,
                    }
                )

        alert_order = {"Out of Stock": 0, "Low Stock": 1}
        alerts.sort(
            key=lambda row: (
                alert_order.get(row["alert"], 9),
                row["branch"],
                row["medicine_name"],
            )
        )
        expiry_order = {"Expired": 0, "Near Expiry": 1}
        expiry_alerts.sort(
            key=lambda row: (
                expiry_order.get(row["status"], 9),
                row["expiry_date"],
                row["location"],
                row["medicine_name"],
            )
        )
        restock.sort(
            key=lambda row: (
                -row["recommended_quantity"],
                row["branch"],
                row["medicine_name"],
            )
        )

        low_keys = {
            (row["branch_id"], row["medicine_id"])
            for row in alerts
            if row["alert"] == "Low Stock"
        }
        out_keys = {
            (row["branch_id"], row["medicine_id"])
            for row in alerts
            if row["alert"] == "Out of Stock"
        }
        near_keys = {
            (
                row["source"],
                row.get("branch_id", 0),
                row["medicine_id"],
                row["batch_number"],
            )
            for row in expiry_alerts
            if row["status"] == "Near Expiry"
        }
        expired_keys = {
            (
                row["source"],
                row.get("branch_id", 0),
                row["medicine_id"],
                row["batch_number"],
            )
            for row in expiry_alerts
            if row["status"] == "Expired"
        }

        return {
            "summary": {
                "low_stock": len(low_keys),
                "out_of_stock": len(out_keys),
                "near_expiry": len(near_keys),
                "expired": len(expired_keys),
                "restock_needed": len(restock),
            },
            "alerts": alerts,
            "expiry": expiry_alerts,
            "restock": restock,
            "generated_at": datetime.now().astimezone(),
            "analysis_days": ANALYSIS_DAYS,
        }
    except (PyMongoError, Exception) as error:
        print(f"Inventory decision analysis error: {error}")
        empty["error"] = str(error)
        return empty
