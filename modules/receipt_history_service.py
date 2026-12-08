from pymongo import ASCENDING
from pymongo.errors import PyMongoError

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


def _get_suppliers_collection():
    db = get_database()
    return db["suppliers"]


def _get_medicines_collection():
    db = get_database()
    return db["medicines"]


# =========================================================
# Receipt History
# =========================================================

def get_receipts() -> list[dict]:
    """
    Load all warehouse receipts.
    """

    try:
        receipts = _get_receipts_collection()
        suppliers = _get_suppliers_collection()
        receipt_items = _get_receipt_items_collection()

        supplier_lookup = {
            supplier["supplier_id"]: supplier.get("supplier_name", "")
            for supplier in suppliers.find(
                {},
                {
                    "_id": 0,
                    "supplier_id": 1,
                    "supplier_name": 1,
                },
            )
        }

        item_counts = {}

        for item in receipt_items.find(
            {},
            {
                "_id": 0,
                "receipt_id": 1,
            },
        ):
            rid = item["receipt_id"]
            item_counts[rid] = item_counts.get(rid, 0) + 1

        results = []

        for receipt in receipts.find(
            {},
            {
                "_id": 0,
                "receipt_id": 1,
                "receipt_no": 1,
                "receipt_date": 1,
                "supplier_invoice_no": 1,
                "status": 1,
                "supplier_id": 1,
            },
        ):

            results.append(
                {
                    "receipt_id": receipt["receipt_id"],
                    "receipt_no": receipt["receipt_no"],
                    "receipt_date": receipt["receipt_date"],
                    "supplier_invoice_no": receipt.get(
                        "supplier_invoice_no"
                    ),
                    "status": receipt.get("status"),
                    "supplier_name": supplier_lookup.get(
                        receipt["supplier_id"],
                        "",
                    ),
                    "total_items": item_counts.get(
                        receipt["receipt_id"],
                        0,
                    ),
                }
            )

        results.sort(
            key=lambda x: (
                x["receipt_date"],
                x["receipt_no"],
            ),
            reverse=True,
        )

        return results

    except PyMongoError as error:
        print(f"Receipt history loading error: {error}")
        return []


# =========================================================
# Receipt Items
# =========================================================

def get_receipt_items(receipt_id: int) -> list[dict]:
    """
    Load all medicines belonging to one warehouse receipt.
    """

    try:
        receipt_items = _get_receipt_items_collection()
        medicines = _get_medicines_collection()

        medicine_lookup = {
            medicine["medicine_id"]: medicine
            for medicine in medicines.find(
                {},
                {
                    "_id": 0,
                    "medicine_id": 1,
                    "medicine_code": 1,
                    "medicine_name": 1,
                    "generic_name": 1,
                },
            )
        }

        results = []

        for item in receipt_items.find(
            {"receipt_id": int(receipt_id)},
            {
                "_id": 0,
                "medicine_id": 1,
                "batch_number": 1,
                "expiry_date": 1,
                "quantity_received": 1,
                "purchase_price": 1,
            },
        ):

            medicine = medicine_lookup.get(
                item["medicine_id"],
                {},
            )

            results.append(
                {
                    "medicine_code": medicine.get(
                        "medicine_code",
                        "",
                    ),
                    "medicine_name": medicine.get(
                        "medicine_name",
                        "",
                    ),
                    "generic_name": medicine.get(
                        "generic_name",
                        "",
                    ),
                    "batch_number": item.get(
                        "batch_number",
                        "",
                    ),
                    "expiry_date": item.get(
                        "expiry_date"
                    ),
                    "quantity_received": item.get(
                        "quantity_received",
                        0,
                    ),
                    "purchase_price": item.get(
                        "purchase_price",
                        0,
                    ),
                }
            )

        results.sort(
            key=lambda x: x["medicine_name"]
        )

        return results

    except PyMongoError as error:
        print(f"Receipt item loading error: {error}")
        return []


# =========================================================
# Test
# =========================================================

if __name__ == "__main__":

    print("\nReceipt History\n")

    receipts = get_receipts()

    print(receipts)

    if receipts:
        print("\nItems in first receipt:\n")

        items = get_receipt_items(
            receipts[0]["receipt_id"]
        )

        print(items)