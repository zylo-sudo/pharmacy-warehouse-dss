from __future__ import annotations

import re
from datetime import date, datetime, time, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from pymongo import ASCENDING, ReturnDocument
from pymongo.errors import PyMongoError

from database.mongo_connection import get_database

MONEY_PLACES = Decimal("0.01")


def _get_sales_records_collection():
    return get_database()["sales_records"]


def _get_branch_stock_collection():
    return get_database()["branch_stock"]


def _get_medicines_collection():
    return get_database()["medicines"]


def _get_branches_collection():
    return get_database()["branches"]


def _get_users_collection():
    return get_database()["users"]


def _get_counters_collection():
    return get_database()["counters"]


def _clean_text(value) -> str:
    return "" if value is None else str(value).strip()


def _to_int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _to_decimal(value, default: Decimal = Decimal("0.00")) -> Decimal:
    try:
        return Decimal(str(value)).quantize(MONEY_PLACES, rounding=ROUND_HALF_UP)
    except (TypeError, ValueError, InvalidOperation):
        return default


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _today_start_utc() -> datetime:
    now = _utc_now()
    return datetime.combine(now.date(), time.min, tzinfo=timezone.utc)


def _normalize_datetime(value):
    if isinstance(value, datetime):
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
    if isinstance(value, date):
        return datetime.combine(value, time.min, tzinfo=timezone.utc)
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.strip())
            return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed
        except ValueError:
            return None
    return None


def create_sales_indexes() -> None:
    records = _get_sales_records_collection()
    records.create_index([("sale_record_id", ASCENDING)], unique=True, name="unique_sale_record_id")
    records.create_index([("invoice_number", ASCENDING)], name="sales_records_invoice_lookup")
    records.create_index([("branch_id", ASCENDING), ("sale_date", ASCENDING)], name="sales_records_branch_date_lookup")
    records.create_index([("items.medicine_id", ASCENDING), ("sale_date", ASCENDING)], name="sales_records_medicine_date_lookup")
    records.create_index([("cashier_id", ASCENDING), ("sale_date", ASCENDING)], name="sales_records_cashier_date_lookup")


def _next_counter(counter_name: str) -> int:
    document = _get_counters_collection().find_one_and_update(
        {"_id": counter_name},
        {"$inc": {"sequence_value": 1}},
        upsert=True,
        return_document=ReturnDocument.AFTER,
    )
    return _to_int(document.get("sequence_value"), 1)


def generate_next_invoice_number(branch_id: int, branch_code: str = "") -> str:
    branch_number = _to_int(branch_id)
    code = _clean_text(branch_code).upper()
    match = re.search(r"(\d+)$", code)
    branch_label = f"BR{_to_int(match.group(1)) if match else branch_number:02d}"
    counter_name = f"invoice_number_{branch_label}"
    latest = _get_sales_records_collection().find_one(
        {"invoice_number": {"$regex": rf"^INV-{re.escape(branch_label)}-\d{{6}}$"}},
        {"_id": 0, "invoice_number": 1},
        sort=[("invoice_number", -1)],
    )
    if latest:
        latest_sequence = _to_int(
            _clean_text(latest.get("invoice_number")).rsplit("-", 1)[-1]
        )
        _get_counters_collection().update_one(
            {"_id": counter_name},
            {"$max": {"sequence_value": latest_sequence}},
            upsert=True,
        )
    sequence = _next_counter(counter_name)
    return f"INV-{branch_label}-{sequence:06d}"


def _next_sale_record_id() -> int:
    return _next_counter("sale_record_id")


def get_branch_details(branch_id: int) -> dict | None:
    try:
        branch_id = int(branch_id)
    except (TypeError, ValueError):
        return None

    return _get_branches_collection().find_one(
        {"branch_id": branch_id},
        {"_id": 0, "branch_id": 1, "branch_code": 1, "branch_name": 1, "status": 1},
    )


def get_cashier_details(cashier_name: str, branch_id: int) -> dict | None:
    cashier_name = _clean_text(cashier_name)
    if not cashier_name:
        return None

    return _get_users_collection().find_one(
        {
            "branch_id": int(branch_id),
            "$or": [
                {"username": cashier_name},
                {"full_name": cashier_name},
            ],
        },
        {
            "_id": 0,
            "user_id": 1,
            "username": 1,
            "full_name": 1,
        },
    )


def search_sale_medicines(branch_id: int, search_text: str = "") -> list[dict]:
    try:
        branch_id = int(branch_id)
    except (TypeError, ValueError):
        return []

    search_text = _clean_text(search_text).lower()
    today_start = _today_start_utc()

    medicines = list(
        _get_medicines_collection().find(
            {"status": "Active"},
            {
                "_id": 0,
                "medicine_id": 1,
                "medicine_code": 1,
                "medicine_name": 1,
                "generic_name": 1,
                "dosage_form": 1,
                "strength": 1,
                "unit": 1,
            },
        )
    )
    medicine_lookup = {_to_int(m.get("medicine_id")): m for m in medicines}
    stocks = _get_branch_stock_collection().find(
        {"branch_id": branch_id, "quantity_available": {"$gt": 0}, "selling_price": {"$gt": 0}},
        {
            "_id": 0,
            "branch_stock_id": 1,
            "medicine_id": 1,
            "batch_number": 1,
            "expiry_date": 1,
            "quantity_available": 1,
            "selling_price": 1,
        },
    )

    # Present one row per usable batch. Different batches can have different
    # selling prices, so they must never be combined into one sales row.
    rows = []
    for stock in stocks:
        expiry = _normalize_datetime(stock.get("expiry_date"))
        if expiry is None or expiry < today_start:
            continue

        medicine_id = _to_int(stock.get("medicine_id"))
        medicine = medicine_lookup.get(medicine_id)
        if medicine is None:
            continue

        quantity = _to_int(stock.get("quantity_available"))
        price = _to_decimal(stock.get("selling_price"))
        if quantity <= 0 or price <= 0:
            continue

        row = {
            "branch_stock_id": _to_int(stock.get("branch_stock_id")),
            "medicine_id": medicine_id,
            "medicine_code": _clean_text(medicine.get("medicine_code")),
            "medicine_name": _clean_text(medicine.get("medicine_name")),
            "generic_name": _clean_text(medicine.get("generic_name")),
            "dosage_form": _clean_text(medicine.get("dosage_form")),
            "strength": _clean_text(medicine.get("strength")),
            "unit": _clean_text(medicine.get("unit")),
            "batch_number": _clean_text(stock.get("batch_number")),
            "expiry_date": expiry,
            "quantity_available": quantity,
            "selling_price": float(price),
        }
        haystack = " ".join([
            row["medicine_code"], row["medicine_name"], row["generic_name"],
            row["dosage_form"], row["strength"], row["unit"], row["batch_number"],
        ]).lower()
        if not search_text or search_text in haystack:
            rows.append(row)

    rows.sort(
        key=lambda x: (
            x["medicine_name"].lower(),
            x["expiry_date"],
            x["batch_number"].lower(),
            x["branch_stock_id"],
        )
    )
    return rows


def complete_sale(
    branch_id: int,
    cashier_name: str,
    cart_items: list[dict],
    discount=0,
    payment_amount=0,
) -> tuple[bool, str, dict | None]:
    try:
        branch_id = int(branch_id)
    except (TypeError, ValueError):
        return False, "Invalid branch.", None

    cashier_name = _clean_text(cashier_name)
    if not cashier_name:
        return False, "Cashier name is required.", None
    if not cart_items:
        return False, "The cart is empty.", None

    normalized_items = []
    subtotal = Decimal("0.00")

    for item in cart_items:
        medicine_id = _to_int(item.get("medicine_id"))
        branch_stock_id = _to_int(item.get("branch_stock_id"))
        batch_number = _clean_text(item.get("batch_number"))
        medicine_name = _clean_text(item.get("medicine_name"))
        unit = _clean_text(item.get("unit")) or "-"
        quantity = _to_int(item.get("quantity"))
        displayed_unit_price = _to_decimal(item.get("unit_price"))

        if (
            medicine_id <= 0
            or branch_stock_id <= 0
            or not batch_number
            or not medicine_name
            or quantity <= 0
            or displayed_unit_price <= 0
        ):
            return False, f"Invalid cart item: {medicine_name}.", None

        normalized_items.append({
            "medicine_id": medicine_id,
            "branch_stock_id": branch_stock_id,
            "batch_number": batch_number,
            "medicine_name": medicine_name,
            "unit": unit,
            "quantity": quantity,
            "displayed_unit_price": displayed_unit_price,
        })

    branch = get_branch_details(branch_id)
    if branch is None:
        return False, "Branch was not found.", None
    if _clean_text(branch.get("status")).lower() != "active":
        return False, "The selected branch is inactive.", None

    branch_stock = _get_branch_stock_collection()
    medicines_collection = _get_medicines_collection()
    sales_records = _get_sales_records_collection()
    today_start = _today_start_utc()

    # Re-check medicine status when the sale is completed. The sales list already
    # shows only active medicines, but this server-side check prevents a medicine
    # that was deactivated after being added to the cart from being sold.
    medicine_ids = sorted({item["medicine_id"] for item in normalized_items})
    active_medicine_ids = {
        _to_int(document.get("medicine_id"))
        for document in medicines_collection.find(
            {
                "medicine_id": {"$in": medicine_ids},
                "status": "Active",
            },
            {"_id": 0, "medicine_id": 1},
        )
    }

    for item in normalized_items:
        if item["medicine_id"] not in active_medicine_ids:
            raise RuntimeError(
                f'{item["medicine_name"]} is inactive and cannot be sold. '
                "Please refresh the medicine list."
            )

    deductions = []
    inserted_record_id = None

    try:
        prepared_items = []

        for item in normalized_items:
            batch = branch_stock.find_one(
                {
                    "branch_id": branch_id,
                    "branch_stock_id": item["branch_stock_id"],
                    "medicine_id": item["medicine_id"],
                    "batch_number": item["batch_number"],
                    "quantity_available": {"$gt": 0},
                    "selling_price": {"$gt": 0},
                },
                {
                    "_id": 0,
                    "branch_stock_id": 1,
                    "batch_number": 1,
                    "expiry_date": 1,
                    "quantity_available": 1,
                    "selling_price": 1,
                },
            )
            expiry = _normalize_datetime(batch.get("expiry_date")) if batch else None
            if batch is None or expiry is None or expiry < today_start:
                raise RuntimeError(
                    f"Batch {item['batch_number']} of {item['medicine_name']} is no longer available. "
                    "Please refresh the medicine list."
                )

            available = _to_int(batch.get("quantity_available"))
            if available < item["quantity"]:
                raise ValueError(
                    f"Only {available} units of {item['medicine_name']} "
                    f"(batch {item['batch_number']}) are available."
                )

            unit_price = _to_decimal(batch.get("selling_price"))
            if unit_price != item["displayed_unit_price"]:
                raise RuntimeError(
                    f"The price for {item['medicine_name']} batch {item['batch_number']} changed. "
                    "Please refresh the medicine list and try again."
                )
            line_total = (unit_price * item["quantity"]).quantize(
                MONEY_PLACES, rounding=ROUND_HALF_UP
            )
            subtotal += line_total

            result = branch_stock.update_one(
                {
                    "branch_id": branch_id,
                    "branch_stock_id": item["branch_stock_id"],
                    "medicine_id": item["medicine_id"],
                    "batch_number": item["batch_number"],
                    "quantity_available": {"$gte": item["quantity"]},
                },
                {
                    "$inc": {
                        "quantity_available": -item["quantity"],
                        "quantity_sold": item["quantity"],
                    },
                    "$set": {"updated_at": _utc_now()},
                },
            )
            if result.modified_count != 1:
                raise RuntimeError(
                    "Stock changed while completing the sale. Please refresh and try again."
                )
            allocation = {
                "branch_id": branch_id,
                "branch_stock_id": item["branch_stock_id"],
                "medicine_id": item["medicine_id"],
                "batch_number": item["batch_number"],
                "expiry_date": batch.get("expiry_date"),
                "quantity": item["quantity"],
                "unit_price": float(unit_price),
                "line_total": float(line_total),
            }
            deductions.append(allocation)
            prepared_items.append({
                **item,
                "unit_price": unit_price,
                "line_total": line_total,
                "allocations": [
                    {key: value for key, value in allocation.items() if key != "branch_id"}
                ],
            })

        subtotal = subtotal.quantize(MONEY_PLACES, rounding=ROUND_HALF_UP)
        discount = _to_decimal(discount)
        payment_amount = _to_decimal(payment_amount)
        if discount < 0:
            raise ValueError("Discount cannot be negative.")
        if discount > subtotal:
            raise ValueError("Discount cannot exceed the subtotal.")
        total_amount = (subtotal - discount).quantize(
            MONEY_PLACES, rounding=ROUND_HALF_UP
        )
        if payment_amount < total_amount:
            raise ValueError("Payment amount is not enough.")
        change_amount = (payment_amount - total_amount).quantize(
            MONEY_PLACES, rounding=ROUND_HALF_UP
        )

        invoice_number = generate_next_invoice_number(
            branch_id,
            _clean_text(branch.get("branch_code")),
        )
        sale_date = _utc_now()
        sale_record_id = _next_sale_record_id()
        inserted_record_id = sale_record_id
        cashier = get_cashier_details(cashier_name, branch_id)

        medicine_ids = [item["medicine_id"] for item in prepared_items]
        medicine_details = {
            _to_int(document.get("medicine_id")): document
            for document in _get_medicines_collection().find(
                {"medicine_id": {"$in": medicine_ids}},
                {
                    "_id": 0,
                    "medicine_id": 1,
                    "medicine_code": 1,
                    "medicine_name": 1,
                    "generic_name": 1,
                },
            )
        }

        invoice_items = []
        for item in prepared_items:
            medicine = medicine_details.get(item["medicine_id"], {})
            invoice_items.append({
                "medicine_id": item["medicine_id"],
                "medicine_code": _clean_text(medicine.get("medicine_code")),
                "medicine_name": item["medicine_name"],
                "generic_name": _clean_text(medicine.get("generic_name")),
                "unit": item["unit"],
                "branch_stock_id": item["branch_stock_id"],
                "batch_number": item["batch_number"],
                "quantity": item["quantity"],
                "unit_price": float(item["unit_price"]),
                "line_total": float(item["line_total"]),
                "batch_allocations": item["allocations"],
            })

        document = {
            "sale_id": sale_record_id,
            "sale_record_id": sale_record_id,
            "invoice_number": invoice_number,
            "branch_id": branch_id,
            "cashier_id": _to_int(cashier.get("user_id")) if cashier else 0,
            "sale_date": sale_date,
            "customer_type": "Walk-in",
            "payment_method": "Cash",
            "items": invoice_items,
            "subtotal": float(subtotal),
            "discount_rate": (
                float((discount / subtotal).quantize(Decimal("0.0001")))
                if subtotal > 0
                else 0.0
            ),
            "discount_amount": float(discount),
            "grand_total": float(total_amount),
            "payment_amount": float(payment_amount),
            "change_amount": float(change_amount),
            "status": "Completed",
            "source": "System",
            "created_at": sale_date,
        }
        sales_records.insert_one(document)

        return True, f"Sale completed successfully. Invoice: {invoice_number}", {
            "invoice_number": invoice_number,
            "record_count": len(invoice_items),
            "subtotal": float(subtotal),
            "discount": float(discount),
            "total_amount": float(total_amount),
            "payment_amount": float(payment_amount),
            "change_amount": float(change_amount),
        }

    except Exception as error:
        for deduction in reversed(deductions):
            try:
                branch_stock.update_one(
                    {
                        "branch_id": deduction["branch_id"],
                        "branch_stock_id": deduction["branch_stock_id"],
                        "medicine_id": deduction["medicine_id"],
                        "batch_number": deduction["batch_number"],
                    },
                    {
                        "$inc": {
                            "quantity_available": deduction["quantity"],
                            "quantity_sold": -deduction["quantity"],
                        },
                        "$set": {"updated_at": _utc_now()},
                    },
                )
            except Exception:
                pass

        if inserted_record_id is not None:
            try:
                sales_records.delete_one({"sale_record_id": inserted_record_id})
            except Exception:
                pass

        if isinstance(error, PyMongoError):
            return False, f"Database error: {error}", None
        return False, str(error), None


if __name__ == "__main__":
    try:
        create_sales_indexes()
        print("sales_records indexes created successfully.")
    except Exception as error:
        print(f"Sales service test error: {error}")
