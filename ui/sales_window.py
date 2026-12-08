from __future__ import annotations

from datetime import datetime
from decimal import Decimal, InvalidOperation

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from modules.sales_service import (
    complete_sale,
    get_branch_details,
    search_sale_medicines,
)


class SalesWindow(QWidget):
    """Point-of-sale screen for pharmacy branch sales."""

    def __init__(self, username: str, branch_id: int | None) -> None:
        super().__init__()

        self.username = username
        self.branch_id = branch_id
        self.cart: dict[tuple[int, int], dict] = {}

        self.setup_ui()
        self.load_header_data()
        self.load_medicines()

        self.clock_timer = QTimer(self)
        self.clock_timer.timeout.connect(self.update_datetime_label)
        self.clock_timer.start(1000)

    def setup_ui(self) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(30, 25, 30, 25)
        root_layout.setSpacing(18)

        title = QLabel("Sales")
        title.setObjectName("pageTitle")

        subtitle = QLabel(
            "Search medicines, add them to the cart, and complete branch sales."
        )
        subtitle.setObjectName("pageSubtitle")

        root_layout.addWidget(title)
        root_layout.addWidget(subtitle)
        root_layout.addWidget(self.create_header_card())

        body_layout = QHBoxLayout()
        body_layout.setSpacing(18)
        body_layout.addWidget(self.create_medicine_card(), 3)
        body_layout.addWidget(self.create_cart_card(), 2)
        root_layout.addLayout(body_layout, 1)

        self.setStyleSheet(
            """
            QLabel#pageTitle { color: #17324D; font-size: 26px; font-weight: bold; }
            QLabel#pageSubtitle { color: #64748B; font-size: 14px; }
            QLabel#sectionTitle { color: #17324D; font-size: 18px; font-weight: bold; }
            QLabel#infoTitle { color: #64748B; font-size: 12px; }
            QLabel#infoValue { color: #17324D; font-size: 15px; font-weight: bold; }
            QLabel#moneyLabel { color: #17324D; font-size: 16px; font-weight: bold; }
            QLabel#grandTotal { color: #17324D; font-size: 22px; font-weight: bold; }

            QFrame#card, QFrame#headerCard {
                background-color: white;
                border: 1px solid #E2E8F0;
                border-radius: 12px;
            }

            QLineEdit {
                min-height: 38px;
                padding-left: 10px;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                background-color: white;
            }
            QLineEdit:focus { border: 2px solid #168C8C; }

            QPushButton#primaryButton {
                min-height: 40px;
                padding-left: 18px;
                padding-right: 18px;
                background-color: #16324F;
                color: white;
                border: none;
                border-radius: 7px;
                font-weight: bold;
            }
            QPushButton#primaryButton:hover { background-color: #1F6F8B; }

            QPushButton#secondaryButton {
                min-height: 36px;
                padding-left: 14px;
                padding-right: 14px;
                background-color: #D9EEF0;
                color: #17324D;
                border: 1px solid #CBD5E1;
                border-radius: 7px;
                font-weight: bold;
            }
            QPushButton#secondaryButton:hover { background-color: #CBE6EA; }

            QPushButton#dangerButton {
                min-height: 34px;
                padding-left: 10px;
                padding-right: 10px;
                background-color: #f8d7da;
                color: #842029;
                border: 1px solid #f1aeb5;
                border-radius: 6px;
                font-weight: bold;
            }

            QPushButton#quantityButton {
                min-width: 30px;
                max-width: 30px;
                min-height: 30px;
                max-height: 30px;
                background-color: #D9EEF0;
                color: #17324D;
                border: 1px solid #CBD5E1;
                border-radius: 5px;
                font-weight: bold;
            }

            QTableWidget {
                background-color: white;
                border: 1px solid #E2E8F0;
                gridline-color: #EEF3F7;
                alternate-background-color: #F8FAFC;
            }
            QHeaderView::section {
                background-color: #16324F;
                color: white;
                padding: 8px;
                border: none;
                font-weight: bold;
            }
            """
        )

    def create_header_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("headerCard")
        layout = QHBoxLayout(card)
        layout.setContentsMargins(20, 15, 20, 15)
        layout.setSpacing(35)

        self.invoice_value = self.create_info_block(layout, "Invoice Number")
        self.branch_value = self.create_info_block(layout, "Branch")
        self.cashier_value = self.create_info_block(layout, "Cashier")
        self.datetime_value = self.create_info_block(layout, "Date & Time")
        layout.addStretch()
        return card

    def create_info_block(self, parent_layout: QHBoxLayout, title_text: str) -> QLabel:
        block = QVBoxLayout()
        block.setSpacing(3)

        title = QLabel(title_text)
        title.setObjectName("infoTitle")
        value = QLabel("-")
        value.setObjectName("infoValue")

        block.addWidget(title)
        block.addWidget(value)
        parent_layout.addLayout(block)
        return value

    def create_medicine_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        title = QLabel("Available Medicines")
        title.setObjectName("sectionTitle")

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Search by code, medicine, generic name, dosage form, or batch..."
        )
        self.search_input.textChanged.connect(self.load_medicines)

        self.medicine_table = QTableWidget()
        self.medicine_table.setColumnCount(9)
        self.medicine_table.setHorizontalHeaderLabels(
            [
                "Code",
                "Medicine",
                "Unit",
                "Generic",
                "Batch",
                "Expiry",
                "Stock",
                "Price",
                "Add",
            ]
        )
        self.medicine_table.setAlternatingRowColors(True)
        self.medicine_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.medicine_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.medicine_table.verticalHeader().setVisible(False)

        header = self.medicine_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)

        layout.addWidget(title)
        layout.addWidget(self.search_input)
        layout.addWidget(self.medicine_table, 1)
        return card

    def create_cart_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        layout = QVBoxLayout(card)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        title_layout = QHBoxLayout()
        title = QLabel("Shopping Cart")
        title.setObjectName("sectionTitle")

        clear_button = QPushButton("Clear Cart")
        clear_button.setObjectName("secondaryButton")
        clear_button.clicked.connect(self.clear_cart)

        title_layout.addWidget(title)
        title_layout.addStretch()
        title_layout.addWidget(clear_button)

        self.cart_table = QTableWidget()
        self.cart_table.setColumnCount(6)
        self.cart_table.setHorizontalHeaderLabels(
            ["Medicine", "Unit", "Quantity", "Price", "Total", "Remove"]
        )
        self.cart_table.setAlternatingRowColors(True)
        self.cart_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.cart_table.verticalHeader().setVisible(False)

        header = self.cart_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)

        self.subtotal_value = QLabel("MMK 0.00")
        self.discount_input = QLineEdit("0")
        self.payment_input = QLineEdit()
        self.change_value = QLabel("MMK 0.00")
        self.grand_total_value = QLabel("MMK 0.00")
        self.grand_total_value.setObjectName("grandTotal")

        self.discount_input.textChanged.connect(self.update_totals)
        self.payment_input.textChanged.connect(self.update_totals)
        self.payment_input.setPlaceholderText("Enter payment amount")

        payment_layout = QVBoxLayout()
        payment_layout.addLayout(self.create_payment_row("Subtotal", self.subtotal_value))
        payment_layout.addLayout(self.create_payment_row("Discount", self.discount_input))
        payment_layout.addLayout(self.create_payment_row("Grand Total", self.grand_total_value))
        payment_layout.addLayout(self.create_payment_row("Payment", self.payment_input))
        payment_layout.addLayout(self.create_payment_row("Change", self.change_value))

        complete_button = QPushButton("Complete Sale")
        complete_button.setObjectName("primaryButton")
        complete_button.clicked.connect(self.complete_current_sale)

        layout.addLayout(title_layout)
        layout.addWidget(self.cart_table, 1)
        layout.addLayout(payment_layout)
        layout.addWidget(complete_button)
        return card

    def create_payment_row(self, title_text: str, value_widget: QWidget) -> QHBoxLayout:
        row = QHBoxLayout()
        title = QLabel(title_text)
        title.setObjectName("moneyLabel")
        row.addWidget(title)
        row.addStretch()
        row.addWidget(value_widget)
        return row

    def load_header_data(self) -> None:
        # Preview only. The final invoice is generated when Complete Sale is clicked.
        self.invoice_value.setText("Auto on completion")

        branch = get_branch_details(self.branch_id) if self.branch_id is not None else None
        if branch is None:
            self.branch_value.setText("No branch assigned")
        else:
            self.branch_value.setText(
                f"{branch.get('branch_code', '')} - {branch.get('branch_name', '')}"
            )

        self.cashier_value.setText(self.username)
        self.update_datetime_label()

    def update_datetime_label(self) -> None:
        self.datetime_value.setText(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))

    def load_medicines(self) -> None:
        if self.branch_id is None:
            self.medicine_table.setRowCount(0)
            return

        medicines = search_sale_medicines(
            branch_id=self.branch_id,
            search_text=self.search_input.text().strip(),
        )
        self.medicine_table.setRowCount(len(medicines))

        for row_index, medicine in enumerate(medicines):
            values = [
                medicine["medicine_code"],
                medicine["medicine_name"],
                medicine.get("unit") or "-",
                medicine["generic_name"],
                medicine["batch_number"],
                medicine["expiry_date"].strftime("%Y-%m-%d"),
                medicine["quantity_available"],
                f"{medicine['selling_price']:.2f}",
            ]

            for column_index, value in enumerate(values):
                item = QTableWidgetItem(str(value))
                item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
                self.medicine_table.setItem(row_index, column_index, item)

            add_button = QPushButton("Add")
            add_button.setObjectName("secondaryButton")
            add_button.clicked.connect(
                lambda checked=False, data=medicine: self.add_to_cart(data)
            )
            self.medicine_table.setCellWidget(row_index, 8, add_button)

    def add_to_cart(self, medicine: dict) -> None:
        medicine_id = int(medicine["medicine_id"])
        branch_stock_id = int(medicine["branch_stock_id"])
        cart_key = (medicine_id, branch_stock_id)
        available_stock = int(medicine["quantity_available"])

        if cart_key in self.cart:
            if self.cart[cart_key]["quantity"] >= available_stock:
                QMessageBox.warning(self, "Stock Limit", f"Only {available_stock} units are available.")
                return
            self.cart[cart_key]["quantity"] += 1
            self.cart[cart_key]["available_stock"] = available_stock
        else:
            self.cart[cart_key] = {
                "cart_key": cart_key,
                "medicine_id": medicine_id,
                "branch_stock_id": branch_stock_id,
                "medicine_name": medicine["medicine_name"],
                "unit": medicine.get("unit") or "-",
                "batch_number": str(medicine["batch_number"]),
                "expiry_date": medicine["expiry_date"],
                "quantity": 1,
                "available_stock": available_stock,
                "unit_price": float(medicine["selling_price"]),
            }

        self.refresh_cart_table()

    def increase_quantity(self, cart_key: tuple[int, int]) -> None:
        item = self.cart.get(cart_key)
        if item is None:
            return
        if item["quantity"] >= item["available_stock"]:
            QMessageBox.warning(
                self,
                "Stock Limit",
                f"Only {item['available_stock']} units of {item['medicine_name']} are available.",
            )
            return
        item["quantity"] += 1
        self.refresh_cart_table()

    def decrease_quantity(self, cart_key: tuple[int, int]) -> None:
        item = self.cart.get(cart_key)
        if item is None:
            return
        if item["quantity"] <= 1:
            self.remove_from_cart(cart_key)
            return
        item["quantity"] -= 1
        self.refresh_cart_table()

    def remove_from_cart(self, cart_key: tuple[int, int]) -> None:
        self.cart.pop(cart_key, None)
        self.refresh_cart_table()

    def clear_cart(self) -> None:
        if not self.cart:
            return
        reply = QMessageBox.question(
            self,
            "Clear Cart",
            "Remove all medicines from the cart?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self.cart.clear()
            self.discount_input.setText("0")
            self.payment_input.clear()
            self.refresh_cart_table()

    def refresh_cart_table(self) -> None:
        items = list(self.cart.values())
        self.cart_table.setRowCount(len(items))

        for row_index, item in enumerate(items):
            self.cart_table.setItem(
                row_index,
                0,
                QTableWidgetItem(
                    f"{item['medicine_name']}\nBatch: {item['batch_number']}"
                ),
            )
            self.cart_table.setItem(
                row_index,
                1,
                QTableWidgetItem(str(item.get("unit") or "-")),
            )

            quantity_widget = QWidget()
            quantity_layout = QHBoxLayout(quantity_widget)
            quantity_layout.setContentsMargins(2, 2, 2, 2)
            quantity_layout.setSpacing(5)

            minus_button = QPushButton("-")
            minus_button.setObjectName("quantityButton")
            minus_button.clicked.connect(
                lambda checked=False, cart_key=item["cart_key"]: self.decrease_quantity(cart_key)
            )

            quantity_label = QLabel(str(item["quantity"]))
            quantity_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            quantity_label.setMinimumWidth(24)

            plus_button = QPushButton("+")
            plus_button.setObjectName("quantityButton")
            plus_button.clicked.connect(
                lambda checked=False, cart_key=item["cart_key"]: self.increase_quantity(cart_key)
            )

            quantity_layout.addWidget(minus_button)
            quantity_layout.addWidget(quantity_label)
            quantity_layout.addWidget(plus_button)
            self.cart_table.setCellWidget(row_index, 2, quantity_widget)

            line_total = item["unit_price"] * item["quantity"]
            self.cart_table.setItem(row_index, 3, QTableWidgetItem(f"{item['unit_price']:.2f}"))
            self.cart_table.setItem(row_index, 4, QTableWidgetItem(f"{line_total:.2f}"))

            remove_button = QPushButton("Remove")
            remove_button.setObjectName("dangerButton")
            remove_button.clicked.connect(
                lambda checked=False, cart_key=item["cart_key"]: self.remove_from_cart(cart_key)
            )
            self.cart_table.setCellWidget(row_index, 5, remove_button)

        self.update_totals()

    def parse_money(self, value: str) -> Decimal:
        try:
            return Decimal(value.strip() or "0")
        except InvalidOperation:
            return Decimal("0")

    def calculate_subtotal(self) -> Decimal:
        return sum(
            (Decimal(str(item["unit_price"])) * item["quantity"] for item in self.cart.values()),
            Decimal("0"),
        )

    def update_totals(self) -> None:
        subtotal = self.calculate_subtotal()
        discount = max(self.parse_money(self.discount_input.text()), Decimal("0"))
        payment = max(self.parse_money(self.payment_input.text()), Decimal("0"))
        grand_total = max(subtotal - discount, Decimal("0"))
        change = max(payment - grand_total, Decimal("0"))

        self.subtotal_value.setText(f"MMK {subtotal:.2f}")
        self.grand_total_value.setText(f"MMK {grand_total:.2f}")
        self.change_value.setText(f"MMK {change:.2f}")

    def complete_current_sale(self) -> None:
        if self.branch_id is None:
            QMessageBox.warning(self, "Branch Required", "This account is not assigned to a branch.")
            return
        if not self.cart:
            QMessageBox.warning(self, "Empty Cart", "Please add at least one medicine.")
            return

        subtotal = self.calculate_subtotal()
        discount = self.parse_money(self.discount_input.text())
        payment = self.parse_money(self.payment_input.text())

        if discount < 0 or discount > subtotal:
            QMessageBox.warning(self, "Invalid Discount", "Discount must be between 0 and the subtotal.")
            return

        total_amount = subtotal - discount
        if payment < total_amount:
            QMessageBox.warning(self, "Insufficient Payment", "Payment amount is not enough.")
            return

        reply = QMessageBox.question(
            self,
            "Complete Sale",
            f"Complete this sale for MMK {total_amount:.2f}?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.Yes,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        success, message, sale_data = complete_sale(
            branch_id=self.branch_id,
            cashier_name=self.username,
            cart_items=[
                {
                    "medicine_id": item["medicine_id"],
                    "branch_stock_id": item["branch_stock_id"],
                    "batch_number": item["batch_number"],
                    "medicine_name": item["medicine_name"],
                    "unit": item.get("unit") or "-",
                    "quantity": item["quantity"],
                    "unit_price": item["unit_price"],
                }
                for item in self.cart.values()
            ],
            discount=discount,
            payment_amount=payment,
        )

        if not success:
            QMessageBox.critical(self, "Sale Failed", message)
            self.load_medicines()
            return

        QMessageBox.information(
            self,
            "Sale Completed",
            f"{message}\n\nTotal: MMK {sale_data['total_amount']:.2f}\nChange: MMK {sale_data['change_amount']:.2f}",
        )

        self.cart.clear()
        self.discount_input.setText("0")
        self.payment_input.clear()
        self.refresh_cart_table()
        self.load_medicines()

    def refresh_sales(self) -> None:
        self.load_header_data()
        self.load_medicines()