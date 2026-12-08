"""Read-only report queries for the pharmacy management system."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from pymongo.errors import PyMongoError

from database.mongo_connection import get_database


NEAR_EXPIRY_DAYS = 90


def _integer(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _number(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _datetime(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, date):
        return datetime.combine(value, time.min, tzinfo=timezone.utc)
    if isinstance(value, str):
        try:
            result = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return result if result.tzinfo else result.replace(tzinfo=timezone.utc)
        except ValueError:
            return None
    return None


def _date_query(start_date: date, end_date: date, field: str) -> dict:
    start = datetime.combine(start_date, time.min, tzinfo=timezone.utc)
    end = datetime.combine(end_date + timedelta(days=1), time.min, tzinfo=timezone.utc)
    return {field: {"$gte": start, "$lt": end}}


def _lookups(database):
    medicines = {
        _integer(row.get("medicine_id")): row
        for row in database["medicines"].find(
            {},
            {
                "_id": 0, "medicine_id": 1, "medicine_code": 1,
                "medicine_name": 1, "generic_name": 1, "unit": 1,
                "warehouse_min_stock": 1,
            },
        )
    }
    branches = {
        _integer(row.get("branch_id")): row
        for row in database["branches"].find(
            {}, {"_id": 0, "branch_id": 1, "branch_code": 1, "branch_name": 1}
        )
    }
    return medicines, branches


def get_report_branches() -> list[dict]:
    try:
        return list(
            get_database()["branches"].find(
                {"status": "Active"},
                {"_id": 0, "branch_id": 1, "branch_code": 1, "branch_name": 1},
            ).sort("branch_name", 1)
        )
    except PyMongoError:
        return []


def get_sales_report(start_date: date, end_date: date, branch_id=None) -> dict:
    database = get_database()
    _, branches = _lookups(database)
    query = {"status": "Completed", **_date_query(start_date, end_date, "sale_date")}
    if branch_id:
        query["branch_id"] = _integer(branch_id)

    rows = []
    total_revenue = total_discount = 0.0
    total_items = 0
    for sale in database["sales_records"].find(query).sort("sale_date", -1):
        bid = _integer(sale.get("branch_id"))
        sale_items = sale.get("items") if isinstance(sale.get("items"), list) else []
        item_quantity = sum(max(_integer(item.get("quantity")), 0) for item in sale_items)
        total = _number(sale.get("grand_total", sale.get("total_amount")))
        discount = _number(sale.get("discount_amount"))
        total_revenue += total
        total_discount += discount
        total_items += item_quantity
        branch = branches.get(bid, {})
        rows.append([
            _text(sale.get("invoice_number")),
            (_datetime(sale.get("sale_date")) or datetime.min.replace(tzinfo=timezone.utc)).strftime("%Y-%m-%d %H:%M"),
            _text(branch.get("branch_name")) or f"Branch {bid}",
            _text(sale.get("cashier_name")) or str(sale.get("cashier_id", "")),
            item_quantity,
            discount,
            total,
        ])
    return {
        "title": "Sales Report",
        "headers": ["Invoice No.", "Date", "Branch", "Cashier", "Items", "Discount (MMK)", "Total (MMK)"],
        "rows": rows,
        "summary": [("Invoices", len(rows)), ("Items Sold", total_items), ("Discount", total_discount), ("Revenue", total_revenue)],
        "money_columns": {5, 6},
    }


def get_branch_inventory_report(branch_id=None) -> dict:
    database = get_database()
    medicines, branches = _lookups(database)
    minimums = {
        (_integer(row.get("branch_id")), _integer(row.get("medicine_id"))):
        max(_integer(row.get("minimum_stock")), 0)
        for row in database["branch_medicine_settings"].find({})
    }
    query = {}
    if branch_id:
        query["branch_id"] = _integer(branch_id)
    grouped: dict[tuple[int, int], dict] = {}
    for stock in database["branch_stock"].find(query):
        bid, mid = _integer(stock.get("branch_id")), _integer(stock.get("medicine_id"))
        if bid not in branches or mid not in medicines:
            continue
        item = grouped.setdefault(
            (bid, mid),
            {"quantity": 0, "value": 0.0, "batch_numbers": []},
        )
        quantity = max(_integer(stock.get("quantity_available")), 0)
        item["quantity"] += quantity
        item["value"] += quantity * _number(stock.get("selling_price"))
        batch_number = _text(stock.get("batch_number"))
        if batch_number and batch_number not in item["batch_numbers"]:
            item["batch_numbers"].append(batch_number)

    rows, low_count, total_value = [], 0, 0.0
    for (bid, mid), item in grouped.items():
        medicine, branch = medicines[mid], branches[bid]
        minimum = minimums.get((bid, mid))
        quantity = item["quantity"]
        if minimum is None:
            status = "Not Set"
        elif quantity == 0:
            status = "Out of Stock"
        elif quantity <= minimum:
            status = "Low Stock"
        elif quantity <= minimum * 1.2:
            status = "Near Minimum"
        else:
            status = "Normal"
        if status in {"Out of Stock", "Low Stock"}:
            low_count += 1
        total_value += item["value"]
        rows.append([
            _text(branch.get("branch_name")), _text(medicine.get("medicine_code")),
            _text(medicine.get("medicine_name")), _text(medicine.get("unit")),
            ", ".join(sorted(item["batch_numbers"])) or "—",
            quantity, "Not Set" if minimum is None else minimum,
            status, item["value"],
        ])
    rows.sort(key=lambda row: (str(row[0]).lower(), str(row[2]).lower()))
    return {
        "title": "Branch Inventory Report",
        "headers": ["Branch", "Code", "Medicine", "Unit", "Batch Number(s)", "Quantity", "Minimum", "Status", "Stock Value (MMK)"],
        "rows": rows,
        "summary": [("Medicine Records", len(rows)), ("Low / Out", low_count), ("Total Quantity", sum(r[5] for r in rows)), ("Stock Value", total_value)],
        "money_columns": {8},
    }


def get_warehouse_inventory_report() -> dict:
    database = get_database()
    medicines, _ = _lookups(database)
    today = datetime.now(timezone.utc)
    rows, total_quantity, total_value, low_batches = [], 0, 0.0, 0
    for stock in database["warehouse_stock"].find({}):
        mid = _integer(stock.get("medicine_id"))
        medicine = medicines.get(mid)
        if not medicine:
            continue
        quantity = max(_integer(stock.get("quantity_available")), 0)
        minimum = max(_integer(medicine.get("warehouse_min_stock")), 0)
        expiry = _datetime(stock.get("expiry_date"))
        if expiry and expiry < today:
            expiry_status = "Expired"
        elif expiry and expiry <= today + timedelta(days=NEAR_EXPIRY_DAYS):
            expiry_status = "Near Expiry"
        else:
            expiry_status = "Valid"
        stock_status = "Low Stock" if quantity <= minimum else "Normal"
        if stock_status == "Low Stock":
            low_batches += 1
        value = quantity * _number(stock.get("purchase_price"))
        total_quantity += quantity
        total_value += value
        rows.append([
            _text(medicine.get("medicine_code")), _text(medicine.get("medicine_name")),
            _text(stock.get("batch_number")), expiry.strftime("%Y-%m-%d") if expiry else "",
            _text(medicine.get("unit")), quantity, minimum, stock_status,
            expiry_status, _number(stock.get("purchase_price")), value,
        ])
    rows.sort(key=lambda row: (str(row[1]).lower(), str(row[2]).lower()))
    return {
        "title": "Warehouse Inventory Report",
        "headers": ["Code", "Medicine", "Batch", "Expiry", "Unit", "Quantity", "Minimum", "Stock Status", "Expiry Status", "Purchase Price", "Stock Value"],
        "rows": rows,
        "summary": [("Batches", len(rows)), ("Low Batches", low_batches), ("Total Quantity", total_quantity), ("Stock Value", total_value)],
        "money_columns": {9, 10},
    }


def get_receipt_history_report(
    start_date: date,
    end_date: date,
) -> dict:
    """Reuse the existing Receipt History service and its field names."""

    from modules.receipt_history_service import (
        get_receipt_items,
        get_receipts,
    )

    rows = []
    total_quantity = 0
    total_value = 0.0
    receipt_numbers: set[str] = set()

    for receipt in get_receipts():
        receipt_date = _datetime(receipt.get("receipt_date"))
        if not receipt_date:
            continue
        if not start_date <= receipt_date.date() <= end_date:
            continue

        receipt_id = _integer(receipt.get("receipt_id"))
        receipt_no = _text(receipt.get("receipt_no"))
        for item in get_receipt_items(receipt_id):
            quantity = max(_integer(item.get("quantity_received")), 0)
            purchase_price = _number(item.get("purchase_price"))
            line_value = quantity * purchase_price
            expiry = _datetime(item.get("expiry_date"))

            total_quantity += quantity
            total_value += line_value
            if receipt_no:
                receipt_numbers.add(receipt_no)

            rows.append([
                receipt_no,
                receipt_date.strftime("%Y-%m-%d"),
                _text(receipt.get("supplier_name")),
                _text(receipt.get("supplier_invoice_no")),
                _text(item.get("medicine_code")),
                _text(item.get("medicine_name")),
                _text(item.get("batch_number")),
                expiry.strftime("%Y-%m-%d") if expiry else "",
                quantity,
                purchase_price,
                line_value,
                _text(receipt.get("status")),
            ])

    return {
        "title": "Receipt History Report",
        "headers": [
            "Receipt No.", "Receipt Date", "Supplier", "Supplier Invoice",
            "Code", "Medicine", "Batch", "Expiry Date", "Quantity",
            "Purchase Price", "Line Value", "Status",
        ],
        "rows": rows,
        "summary": [
            ("Receipts", len(receipt_numbers)),
            ("Receipt Lines", len(rows)),
            ("Received Quantity", total_quantity),
            ("Purchase Value", total_value),
        ],
        "money_columns": {9, 10},
    }


def get_transfer_report(start_date: date, end_date: date, branch_id=None) -> dict:
    database = get_database()
    medicines, branches = _lookups(database)
    items_by_transfer: dict[int, list[dict]] = defaultdict(list)
    for item in database["stock_transfer_items"].find({}):
        items_by_transfer[_integer(item.get("transfer_id"))].append(item)
    query = _date_query(start_date, end_date, "transfer_date")
    if branch_id:
        query["branch_id"] = _integer(branch_id)
    rows, quantity_total, value_total = [], 0, 0.0
    for transfer in database["stock_transfers"].find(query).sort("transfer_date", -1):
        tid, bid = _integer(transfer.get("transfer_id")), _integer(transfer.get("branch_id"))
        for item in items_by_transfer.get(tid, []):
            medicine = medicines.get(_integer(item.get("medicine_id")))
            if not medicine:
                continue
            quantity = max(_integer(item.get("quantity")), 0)
            value = quantity * _number(item.get("purchase_price"))
            quantity_total += quantity
            value_total += value
            transfer_date = _datetime(transfer.get("transfer_date"))
            rows.append([
                _text(transfer.get("transfer_no")), transfer_date.strftime("%Y-%m-%d") if transfer_date else "",
                _text(branches.get(bid, {}).get("branch_name")) or f"Branch {bid}",
                _text(medicine.get("medicine_code")), _text(medicine.get("medicine_name")),
                _text(item.get("batch_number")), quantity, _number(item.get("purchase_price")),
                _number(item.get("selling_price")), _text(transfer.get("status")),
            ])
    return {
        "title": "Stock Transfer Report",
        "headers": ["Transfer No.", "Date", "Branch", "Code", "Medicine", "Batch", "Quantity", "Purchase Price", "Selling Price", "Status"],
        "rows": rows,
        "summary": [("Transfer Lines", len(rows)), ("Transferred Qty", quantity_total), ("Purchase Value", value_total), ("Branches", len({r[2] for r in rows}))],
        "money_columns": {7, 8},
    }


def get_expiry_report(branch_id=None) -> dict:
    database = get_database()
    medicines, branches = _lookups(database)
    now = datetime.now(timezone.utc)
    near_limit = now + timedelta(days=NEAR_EXPIRY_DAYS)
    rows, expired_count, near_count, affected_quantity = [], 0, 0, 0

    sources = [("Warehouse", database["warehouse_stock"].find({}))]
    branch_query = {}
    if branch_id:
        branch_query["branch_id"] = _integer(branch_id)
    sources.append(("Branch", database["branch_stock"].find(branch_query)))

    for source, cursor in sources:
        for stock in cursor:
            mid = _integer(stock.get("medicine_id"))
            medicine = medicines.get(mid)
            expiry = _datetime(stock.get("expiry_date"))
            if not medicine or not expiry or expiry > near_limit:
                continue
            status = "Expired" if expiry < now else "Near Expiry"
            if status == "Expired":
                expired_count += 1
            else:
                near_count += 1
            quantity = max(_integer(stock.get("quantity_available")), 0)
            affected_quantity += quantity
            bid = _integer(stock.get("branch_id"))
            location = "Central Warehouse" if source == "Warehouse" else (
                _text(branches.get(bid, {}).get("branch_name")) or f"Branch {bid}"
            )
            days = (expiry.date() - now.date()).days
            rows.append([
                source, location, _text(medicine.get("medicine_code")),
                _text(medicine.get("medicine_name")), _text(stock.get("batch_number")),
                expiry.strftime("%Y-%m-%d"), days, quantity, status,
            ])
    rows.sort(key=lambda row: (row[5], str(row[3]).lower()))
    return {
        "title": "Expiry Report",
        "headers": ["Source", "Location", "Code", "Medicine", "Batch", "Expiry Date", "Days Left", "Quantity", "Status"],
        "rows": rows,
        "summary": [("Affected Batches", len(rows)), ("Expired", expired_count), ("Near Expiry", near_count), ("Affected Qty", affected_quantity)],
        "money_columns": set(),
    }


def get_decision_summary_report(branch_id=None) -> dict:
    from modules.inventory_decision_service import get_inventory_decisions

    data = get_inventory_decisions(branch_id=branch_id)
    rows = []
    for item in data.get("restock", []):
        rows.append([
            _text(item.get("branch_name", item.get("branch"))), _text(item.get("medicine_code")),
            _text(item.get("medicine_name")), _text(item.get("unit")),
            _integer(item.get("current_stock", item.get("current_quantity", item.get("quantity")))),
            _integer(item.get("minimum_stock")),
            _text(item.get("status")),
            _integer(item.get("recommended_quantity", item.get("recommended_qty"))),
            _text(item.get("action", item.get("recommended_action"))),
        ])
    summary = data.get("summary", {})
    return {
        "title": "Decision Support Summary",
        "headers": ["Branch", "Code", "Medicine", "Unit", "Current Stock", "Minimum", "Status", "Recommended Qty", "Action"],
        "rows": rows,
        "summary": [
            ("Restock Rows", len(rows)),
            ("Out of Stock", _integer(summary.get("out_of_stock"))),
            ("Low Stock", _integer(summary.get("low_stock"))),
            ("Expiry Risks", _integer(summary.get("near_expiry")) + _integer(summary.get("expired"))),
        ],
        "money_columns": set(),
    }


def get_report(report_key: str, start_date: date, end_date: date, branch_id=None) -> dict:
    functions = {
        "Sales": lambda: get_sales_report(start_date, end_date, branch_id),
        "Branch Inventory": lambda: get_branch_inventory_report(branch_id),
        "Warehouse Inventory": get_warehouse_inventory_report,
        "Receipt History": lambda: get_receipt_history_report(
            start_date, end_date
        ),
        "Stock Transfer": lambda: get_transfer_report(start_date, end_date, branch_id),
        "Expiry": lambda: get_expiry_report(branch_id),
        "Decision Support": lambda: get_decision_summary_report(branch_id),
    }
    try:
        return functions[report_key]()
    except (PyMongoError, KeyError, TypeError, ValueError) as error:
        print(f"Report loading error: {error}")
        return {
            "title": f"{report_key} Report", "headers": [], "rows": [],
            "summary": [("Records", 0)], "money_columns": set(),
            "error": str(error),
        }
